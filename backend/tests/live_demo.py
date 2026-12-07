"""Opt-in real service check on a temporary runner and database."""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["RUNPILOT_DATA_DIR"] = directory.name
os.environ["DATABASE_URL"] = "sqlite:///" + (Path(directory.name) / "live.db").as_posix()
os.environ["VECTOR_DB_PROVIDER"] = "chroma"
os.environ["STORAGE_PROVIDER"] = "local"

from fastapi.testclient import TestClient

from app.main import app


def ask(client, payload):
    resp = client.post("/api/chat", json=payload)
    resp.raise_for_status()
    events = [json.loads(line) for line in resp.text.splitlines()]
    assert events[-1]["status"] == "done", events[-1]
    saved = client.get("/api/threads/" + events[0]["thread"]["id"]).json()
    msg = saved["messages"][-1]
    for t in msg["detail"]["tools"]:
        print(t["name"], t["state"], ascii(t["result"]))
    print("Model characters:", len(msg["text"]), "Notices:", ascii(msg["detail"]["notices"]))
    assert len(msg["text"]) > 50 and not any(
        "Chat model" in x or "Showing results from the tools" in x for x in msg["detail"]["notices"]
    )
    return saved["thread"], msg


def check_public_mcp(c):
    _, answer = ask(
        c,
        {
            "text": "Find a flat 5 km route in Barcelona for a 60-minute run on 2026-12-12 at 16:30. Will I finish before sunset? Find PubMed research on marathon tapering.",
            "effort": "Low",
        },
    )
    detail = answer["detail"]
    calls = [t for t in detail["tools"] if t.get("mcp", {}).get("scope") == "remote"]
    assert {t["mcp"]["method"] for t in calls} >= {
        "get_sun_times",
        "elevation_get_profile",
        "search_articles",
        "get_article_metadata",
    }
    assert all(t["state"] == "done" for t in calls), calls
    daylight = detail["cards"]["daylight"]
    assert daylight["fits"] is False and daylight["city"] == "Barcelona"
    assert daylight["start"] == "16:30" and daylight["duration_min"] == 60
    assert all(r["terrain"]["samples"] > 0 for r in detail["cards"]["routes"])
    assert any(s["kind"] == "PubMed" and s["excerpt"] for s in detail["sources"])
    print(ascii(daylight["verdict"]))
    print("All three public MCP integrations passed through chat and saved history.")


if "--mcp" in sys.argv:
    with TestClient(app) as c:
        check_public_mcp(c)
    sys.exit(0)

with TestClient(app) as c:
    thread, answer = ask(
        c,
        {
            "text": "I want to run a sub-four-hour marathon. Analyze my recent performance, create a training plan, find suitable running routes and adjust my sessions according to the weather.",
            "effort": "Low",
        },
    )
    assert set(answer["detail"]["cards"]) >= {"stats", "plan", "routes", "weather"}
    assert any("chroma vector search" in t["result"] for t in answer["detail"]["tools"])
    _, change = ask(
        c,
        {
            "thread_id": thread["id"],
            "text": "Use the recorded heat replay to compare the next session.",
            "action": "replay",
            "effort": "Low",
        },
    )
    p = change["detail"]["cards"]["proposal"]
    url = "/api/proposals/" + p["id"] + "/apply"
    assert c.post(url).json() == c.post(url).json() == {"status": "applied"}
    assert p["before"]["id"].encode() in c.get("/api/calendar.ics").content
    print("Live marathon plan, vector search, MCP forecast, replay approval and calendar export passed.")
