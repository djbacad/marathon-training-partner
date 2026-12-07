import asyncio
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

# Test fixtures own their complete state, including the indexes.
scratch = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["RUNPILOT_DATA_DIR"] = scratch.name
os.environ["DATABASE_URL"] = "sqlite:///" + (Path(scratch.name) / "test.db").as_posix()
os.environ["VECTOR_DB_PROVIDER"] = "chroma"
os.environ["STORAGE_PROVIDER"] = "local"
os.environ["LLM_PROVIDER"] = os.environ["EMBEDDING_PROVIDER"] = "openai"

from fastapi.testclient import TestClient
from icalendar import Calendar
from mcp_fixtures import public_call
from sqlalchemy import create_engine, select

from app import activities, agent, db, environment, outdoor, providers, remote_mcp, retrieval
from app import settings as cfg
from app.cities import CITIES
from app.main import Turn, app


async def text_stream(*args):
    yield "Your target is 5:41/km. "
    yield "See your running log [1]."


async def vector_fixture(texts):
    return [[1.0, float("taper" in text.lower()), float("pace" in text.lower()), 0.2] for text in texts]


class Demo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        now = datetime.now(cfg.ZONE).date()
        cls.monday = now + timedelta(days=(7 - now.weekday()) % 7 + 7)
        cls.date_patch = patch.object(cfg, "today", return_value=cls.monday)
        cls.date_patch.start()
        cls.forecast_patch = patch("app.main.updated_forecast", new=AsyncMock(return_value=None))
        cls.forecast_patch.start()
        cls.public_patch = patch.object(remote_mcp, "call", public_call)
        cls.public_patch.start()
        cls.client = TestClient(app).__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.date_patch.stop()
        cls.forecast_patch.stop()
        cls.public_patch.stop()
        db.engine.dispose()

    def test_metrics_and_route_distance(self):
        data = self.client.get("/api/workspace").json()
        self.assertEqual(data["plan"]["stats"]["runs"], 40)
        self.assertEqual(data["plan"]["target_pace"], "5:41")
        self.assertEqual(len(data["plan"]["overview"]), 16)
        self.assertEqual({s["id"] for s in data["remote_mcp"]}, {"daylight", "elevation", "pubmed"})
        self.assertEqual(data["routes"][0]["total_km"], 8.2)
        self.assertTrue(all(len(r["coordinates"]) > 20 for r in data["routes"]))
        self.assertEqual(
            activities.metrics(
                [
                    {"date": self.monday.isoformat(), "distance_km": 1, "duration_min": 4},
                    {"date": self.monday.isoformat(), "distance_km": 4, "duration_min": 24},
                ]
            )["avg_pace"],
            "5:36",
        )

    def test_replay_review_apply_and_restore(self):
        c = self.client
        self.assertTrue(c.get("/api/health").json()["mcp"])
        with (
            patch.object(providers, "embed", vector_fixture),
            patch.object(providers, "stream_text", text_stream),
        ):
            events = [
                json.loads(line)
                for line in c.post(
                    "/api/chat", json={"text": "Try recorded heat", "action": "replay"}
                ).text.splitlines()
            ]
        self.assertEqual(events[-1]["status"], "done")
        proposal = next(
            e["cards"]["proposal"] for e in events if e["type"] == "cards" and "proposal" in e["cards"]
        )
        self.assertTrue(proposal["replay"])
        self.assertLess(
            proposal["after_weather"]["temperature_c"], proposal["before_weather"]["temperature_c"]
        )
        before = next(
            w for w in c.get("/api/plan").json()["workouts"] if w["id"] == proposal["before"]["id"]
        )
        self.assertEqual(before["start"], proposal["before"]["start"])
        for _ in range(2):
            self.assertEqual(
                c.post("/api/proposals/" + proposal["id"] + "/apply").json(), {"status": "applied"}
            )
        cal = Calendar.from_ical(c.get("/api/calendar.ics").content)
        entries = [e for e in cal.walk("VEVENT") if str(e["UID"]).startswith(before["id"])]
        self.assertEqual(len(entries), 1)
        self.assertEqual(
            entries[0].decoded("DTSTART").astimezone(cfg.ZONE).strftime("%Y-%m-%d %H:%M"),
            proposal["after"]["date"] + " " + proposal["after"]["start"],
        )
        thread = c.get("/api/threads/" + events[0]["thread"]["id"]).json()["messages"][-1]
        self.assertEqual(thread["detail"]["cards"]["proposal"]["status"], "applied")
        self.assertTrue(any("chroma vector search" in item["result"] for item in thread["detail"]["tools"]))
        self.assertTrue(any(s["kind"] == "Research" for s in thread["detail"]["sources"]))
        with TestClient(app) as reopened:
            restored = reopened.get("/api/threads/" + events[0]["thread"]["id"]).json()["messages"][-1]
            self.assertEqual(restored["detail"], thread["detail"])

    def ask(self, text, action):
        with (
            patch.object(providers, "embed", vector_fixture),
            patch.object(providers, "stream_text", text_stream),
        ):
            reply = self.client.post("/api/chat", json={"text": text, "action": action})
        events = [json.loads(e) for e in reply.text.splitlines()]
        self.assertEqual(events[-1], {"type": "end", "status": "done"}, events[-5:])
        return self.client.get("/api/threads/" + events[0]["thread"]["id"]).json()["messages"][-1]["detail"]

    def test_public_mcp_combined_turn(self):
        recorded = AsyncMock(side_effect=public_call)
        with patch.object(remote_mcp, "call", recorded):
            detail = self.ask(
                "Find a flat 5 km route in Barcelona on 2026-12-12 at 16:30 for a 60-minute run before sunset. Find PubMed research on marathon tapering.",
                "route",
            )
        self.assertEqual(self.client.get("/api/workspace").json()["profile"]["city"], "madrid")
        trace = [t for t in detail["tools"] if t.get("mcp")]
        self.assertTrue(all(t["state"] == "done" and t["mcp"]["scope"] == "remote" for t in trace))
        self.assertCountEqual(
            [t["mcp"]["method"] for t in trace],
            [
                "get_sun_times",
                "elevation_get_profile",
                "elevation_get_profile",
                "search_articles",
                "get_article_metadata",
            ],
        )
        self.assertTrue(all(t["mcp"]["endpoint"].startswith("https://") and t["result"] for t in trace))
        solar = detail["cards"]["daylight"]
        self.assertEqual(
            (solar["city"], solar["date"], solar["fits"], solar["start"], solar["duration_min"]),
            ("Barcelona", "2026-12-12", False, "16:30", 60),
        )
        self.assertIn("8 min after sunset", solar["verdict"])
        routes = detail["cards"]["routes"]
        self.assertEqual(len(routes), 2)
        self.assertLessEqual(routes[0]["terrain"]["ascent_per_km"], routes[1]["terrain"]["ascent_per_km"])
        for r in routes:
            path = next(
                c.args[2]["path"]
                for c in recorded.await_args_list
                if c.args[1] == "elevation_get_profile" and len(c.args[2]["path"]) == len(r["coordinates"])
            )
            self.assertEqual(path[0], {"lat": r["coordinates"][0][1], "lon": r["coordinates"][0][0]})
            self.assertEqual(len(path) // 4 * r["laps"], r["terrain"]["ascent_m"])
        paper = next(s for s in detail["sources"] if s["kind"] == "PubMed")
        self.assertEqual(paper["url"], "https://pubmed.ncbi.nlm.nih.gov/34651125/")
        self.assertIn("2021", paper["section"])
        self.assertIn("tapering", paper["excerpt"])

    def test_remote_failure_empty_research_and_partial_terrain(self):
        async def partial(key, method, args):
            if key == "daylight":
                raise ValueError("Sunrise-Sunset.org timed out.")
            if method == "search_articles":
                return {"pmids": []}
            result = await public_call(key, method, args)
            result["samples_with_data"], result["missing_samples"] = 30, 15
            return result

        with patch.object(remote_mcp, "call", side_effect=partial):
            d = self.ask("Compare flat 6 km routes in Valencia, sunset and PubMed research", "route")
        self.assertNotIn("daylight", d["cards"])
        self.assertTrue(all(r["terrain"]["missing"] == 15 for r in d["cards"]["routes"]))
        self.assertNotIn("get_article_metadata", [t["mcp"]["method"] for t in d["tools"] if t.get("mcp")])
        self.assertTrue(any(t["state"] == "error" and "timed out" in t["result"] for t in d["tools"]))
        self.assertFalse(any(s["kind"] in {"Daylight", "PubMed"} for s in d["sources"]))
        self.assertIn("PubMed found no articles for this query.", d["notices"])

    def test_pubmed_metadata_failure_keeps_verified_links_and_local_evidence(self):
        async def missing_metadata(key, method, args):
            if method == "get_article_metadata":
                raise ValueError("PubMed timed out.")
            return await public_call(key, method, args)

        with patch.object(remote_mcp, "call", side_effect=missing_metadata):
            detail = self.ask("Find PubMed papers on tapering", "research")
        paper = next(s for s in detail["sources"] if s["kind"] == "PubMed")
        self.assertEqual(paper["excerpt"], "")
        self.assertEqual(paper["url"], "https://pubmed.ncbi.nlm.nih.gov/34651125/")
        self.assertTrue(any(s["kind"] == "Research" and s["excerpt"] for s in detail["sources"]))
        self.assertTrue(any("publication details are unavailable" in n for n in detail["notices"]))

    def test_stopping_remote_mcp_call_is_saved(self):
        async def stop_turn():
            started = asyncio.Event()

            async def waiting(*args):
                started.set()
                await asyncio.Event().wait()

            req = Turn(text="Check sunset in Valencia tomorrow", action="daylight")
            state = agent.begin_turn(req)
            with patch.object(remote_mcp, "call", waiting):
                task = asyncio.create_task(agent.coach(req, state, None, lambda e: None))
                await asyncio.wait_for(started.wait(), timeout=3)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
            return state[0]["id"]

        key = asyncio.run(stop_turn())
        detail = self.client.get("/api/threads/" + key).json()["messages"][-1]["detail"]
        self.assertEqual(detail["status"], "stopped")
        self.assertEqual(detail["tools"][-1]["state"], "stopped")
        self.assertFalse(detail["cards"])

    def test_daylight_intervals_and_local_offsets(self):
        day, start, duration = outdoor.daylight_request(
            "On October 25, 2026 I will run for 1 hour and 10 minutes at 4:30 pm, about 15 minutes before sunset.",
            {},
            [],
        )
        self.assertEqual((day.isoformat(), start, duration), ("2026-10-25", "16:30", 70))
        solar = {
            "date": str(day),
            "sunrise": "2026-10-25T07:36:24+01:00",
            "sunset": "2026-10-25T18:20:35+01:00",
        }
        self.assertTrue(outdoor.daylight_card(solar, "Madrid", day, start, duration)["fits"])
        self.assertFalse(outdoor.daylight_card(solar, "Madrid", day, "07:30", 30)["fits"])
        self.assertFalse(outdoor.daylight_card(solar, "Madrid", day, "23:00", 120)["fits"])
        windows = {str(day): outdoor.daylight_window(solar, day)}
        self.assertTrue(
            outdoor.fits_sun_window(
                day, "19:00", 40, windows, outdoor.requested_sun_window("Start after sunset")
            )
        )
        self.assertFalse(
            outdoor.fits_sun_window(
                day, "07:00", 40, windows, outdoor.requested_sun_window("Finish before sunrise")
            )
        )

    def test_explicit_daylight_reschedule_checks_the_whole_workout(self):
        forecast = AsyncMock(return_value=None)
        with patch.object(environment, "call", forecast):
            detail = self.ask("Move my Tuesday workout to a time entirely within daylight", "replan")
        self.assertTrue(
            any(
                t.get("mcp", {}).get("method") == "get_sun_times_range" and t["state"] == "done"
                for t in detail["tools"]
            )
        )
        prop = detail["cards"].get("proposal")
        if prop:
            w, day = prop["after"], prop["daylight"]
            stamp = datetime.fromisoformat(day["sunrise"]).date()
            begin, end = outdoor.run_interval(stamp, w["start"], w["duration_min"])
            self.assertLessEqual(datetime.fromisoformat(day["sunrise"]), begin)
            self.assertLessEqual(end, datetime.fromisoformat(day["sunset"]))
            self.assertEqual(prop["status"], "pending")
        else:
            self.assertIn("No available window fits", detail["tools"][-1]["result"])
        with (
            patch.object(remote_mcp, "call", side_effect=ValueError("No solar data.")),
            patch.object(environment, "call", forecast),
        ):
            failed = self.ask("Move my Tuesday run into daylight", "replan")
        self.assertNotIn("proposal", failed["cards"])
        self.assertIn("could not confirm", failed["tools"][-1]["result"])

    def test_strava_duplicate_distance_columns(self):
        csv = b'Activity Date,Activity Type,Distance,Moving Time,Distance\n"Dec 1, 2026, 8:00:00 AM",Run,8.2,2460,8200\n'
        run = activities.parse_file("activities.csv", csv)[0]
        self.assertEqual((run["distance_km"], run["duration_min"]), (8.2, 41))

    def test_activity_import_is_atomic_and_deduplicated(self):
        body = f"date,distance_km,duration_min\n{self.monday.isoformat()},7.2,43.2\n"

        def upload(text):
            return self.client.post(
                "/api/activities/import", files=[("files", ("run.csv", text, "text/csv"))]
            )

        self.assertEqual(upload(body + "broken,x,y\n").status_code, 422)
        self.assertEqual(upload(body).json()["added"], 1)
        self.assertEqual(upload(body).json()["duplicates"], 1)
        self.assertEqual(self.client.get("/api/activities?profile=personal").json()["metrics"]["runs"], 1)
        self.assertEqual(self.client.get("/api/activities?profile=demo").json()["metrics"]["runs"], 40)

    def test_gpx_timestamps_and_attachment_storage(self):
        gpx = b'<gpx version="1.1"><trk><trkseg><trkpt lat="40.41" lon="-3.68"><time>2026-10-12T08:00:00Z</time></trkpt><trkpt lat="40.42" lon="-3.68"><time>2026-10-12T08:07:00Z</time></trkpt></trkseg></trk></gpx>'
        parsed = activities.parse_file("run.gpx", gpx)
        self.assertGreater(parsed[0]["distance_km"], 1)
        self.assertEqual(parsed[0]["duration_min"], 7)
        uploaded = self.client.post(
            "/api/attachments", files={"file": ("notes.txt", b"Tuesday evening", "text/plain")}
        ).json()
        self.assertEqual(self.client.get("/api/attachments/" + uploaded["id"]).content, b"Tuesday evening")
        self.assertEqual(
            self.client.get("/api/attachments/" + uploaded["id"] + "?profile=personal").status_code, 404
        )

    def test_real_mcp_tools_and_provider_failure(self):
        async def inspect():
            from app.environment import call, connection

            async with connection() as s:
                self.assertEqual(
                    {t.name for t in (await s.list_tools()).tools},
                    {"city_forecast", "madrid_forecast", "pedestrian_route"},
                )
                recorded = await call(s, "madrid_forecast", {"replay": True})
                self.assertEqual(len(recorded["windows"]), 168)

        asyncio.run(inspect())
        with patch.object(providers, "embed", AsyncMock(side_effect=RuntimeError("test outage"))):
            passages, mode = asyncio.run(retrieval.search("marathon taper"))
        self.assertIn("Local text search", mode)
        self.assertTrue(all(p["excerpt"] and p["url"] for p in passages))

    def test_city_selection_updates_the_runner_tools_and_expires_previous_weather(self):
        c = self.client
        location_url = "/api/profile/demo/city"
        self.addCleanup(c.put, location_url, json={"city": "madrid"})
        original = c.get("/api/workspace").json()
        self.assertEqual(original["profile"]["city"], "madrid")
        self.assertEqual({row["id"] for row in original["cities"]}, set(CITIES))
        self.assertEqual(c.put(location_url, json={"city": "unlisted"}).status_code, 422)
        with (
            patch.object(providers, "embed", vector_fixture),
            patch.object(providers, "stream_text", text_stream),
        ):
            previous = None
            for key in ("valencia", "barcelona"):
                location = CITIES[key]
                result = c.put(location_url, json={"city": key}).json()
                self.assertEqual(c.get("/api/workspace").json()["profile"]["city"], key)
                self.assertEqual(result["plan"]["workouts"], original["plan"]["workouts"])
                self.assertEqual(
                    c.get("/api/workspace?profile=personal").json()["profile"]["city"], "madrid"
                )
                self.assertGreaterEqual(len(result["routes"]), 2)
                for route in result["routes"]:
                    self.assertEqual(route["city_name"], location.name)
                    for lon, lat in route["coordinates"]:
                        self.assertLess(abs(lat - location.latitude), 0.3)
                        self.assertLess(abs(lon - location.longitude), 0.3)
                if previous:
                    old_thread, old_proposal = previous
                    old = c.get("/api/threads/" + old_thread).json()["messages"][-1]
                    self.assertEqual(old["detail"]["cards"]["proposal"]["status"], "expired")
                    self.assertEqual(old["detail"]["cards"]["proposal"]["city"], "valencia")
                    self.assertEqual(c.post("/api/proposals/" + old_proposal + "/apply").status_code, 409)
                turn = c.post("/api/chat", json={"text": "Compare the heat replay", "action": "replay"})
                thread_id = json.loads(turn.text.splitlines()[0])["thread"]["id"]
                msg = c.get("/api/threads/" + thread_id).json()["messages"][-1]
                proposal = msg["detail"]["cards"]["proposal"]
                previous = (thread_id, proposal["id"])
                self.assertEqual(proposal["city"], key)
                self.assertIn(f"latitude={location.latitude}", proposal["source_url"])
                self.assertLess(
                    proposal["after_weather"]["temperature_c"], proposal["before_weather"]["temperature_c"]
                )
                same = c.put(location_url, json={"city": key}).json()
                self.assertIn(proposal["id"], [p["id"] for p in same["pending"]])
            turn = c.post("/api/chat", json={"text": "Find an 8 km run in València", "action": "route"})
            cards = [
                json.loads(e)["cards"] for e in turn.text.splitlines() if json.loads(e)["type"] == "cards"
            ]
            self.assertTrue(all(r["city_name"] == "Valencia" for r in cards[-1]["routes"]))
            self.assertEqual(c.get("/api/workspace").json()["profile"]["city"], "barcelona")

    def test_existing_database_gains_city_without_losing_data(self):
        old_engine = create_engine("sqlite://")
        self.addCleanup(old_engine.dispose)
        with old_engine.begin() as conn:
            conn.exec_driver_sql(
                "CREATE TABLE profiles (id VARCHAR PRIMARY KEY, name VARCHAR NOT NULL, race_date VARCHAR NOT NULL, "
                "goal_minutes INTEGER NOT NULL, availability JSON NOT NULL, seed_date VARCHAR NOT NULL)"
            )
            conn.exec_driver_sql(
                "INSERT INTO profiles VALUES ('personal', 'Original runner', '2027-04-04', 215, '[]', '2026-03-20')"
            )
        with patch.object(db, "engine", old_engine):
            db.init_db()
            db.init_db()
            with old_engine.connect() as conn:
                runner = db.profile(conn, "personal")
                self.assertEqual(
                    (runner["city"], runner["name"], runner["goal_minutes"]),
                    ("madrid", "Original runner", 215),
                )
                self.assertEqual(len(db.rows(conn, select(db.activities))), 40)

    def test_availability_proposes_before_calendar_mutation(self):
        # A dedicated personal profile schedule avoids changing the heat replay fixture.
        with db.engine.begin() as conn:
            p = db.profile(conn, "personal")
            day = self.monday + timedelta(days=1)
            db.insert_once(
                conn,
                db.workouts,
                id="availability-check",
                profile_id="personal",
                origin_day=day.isoformat(),
                date=day.isoformat(),
                start="19:00",
                kind="Easy run",
                purpose="Recovery",
                distance_km=5,
                duration_min=30,
                completed=False,
                revision=0,
            )
        payload = {
            "race_date": p["race_date"],
            "goal_minutes": 240,
            "availability": [{"day": 2, "start": "08:00", "end": "10:00"}],
        }
        result = self.client.patch("/api/profile/personal", json=payload).json()
        prop = result["proposal"]
        self.assertIsNotNone(prop, result)
        self.assertNotEqual(prop["before"]["date"], prop["after"]["date"])
        self.assertEqual(
            self.client.post("/api/proposals/" + prop["id"] + "/dismiss?profile=personal").json()["status"],
            "dismissed",
        )


if __name__ == "__main__":
    unittest.main()
