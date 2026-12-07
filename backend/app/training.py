import math
from datetime import UTC, date, datetime, time, timedelta
from statistics import median

from icalendar import Calendar, Event
from sqlalchemy import select

from . import activities as runs
from . import db
from . import settings as cfg
from .cities import DEFAULT_CITY, get_city
from .outdoor import DAYTIME, fits_sun_window

PHASES = ["Base"] * 4 + ["Build"] * 5 + ["Race specific"] * 4 + ["Taper"] * 3
VOLUME = [0.90, 0.96, 1.00, 0.84, 1.01, 1.05, 1.09, 0.90, 1.10, 1.13, 1.16, 0.98, 1.16, 0.93, 0.72, 0.44]


def minutes(clock):
    hour, minute = map(int, clock.split(":"))
    return 60 * hour + minute


def clock(number):
    return f"{number // 60:02d}:{number % 60:02d}"


def slots(availability, day, duration):
    result = set()
    for window in availability:
        if window["day"] != day.weekday():
            continue
        start, end = minutes(window["start"]), minutes(window["end"])
        for value in range(start, end - duration + 1, 30):
            result.add(clock(value))
    return sorted(result)


def fits(availability, day, start, duration):
    value = minutes(start)
    return any(
        w["day"] == day.weekday() and minutes(w["start"]) <= value and value + duration <= minutes(w["end"])
        for w in availability
    )


def targets(profile, stats):
    race = date.fromisoformat(profile["race_date"])
    nonempty = [x for x in stats["weekly_km"][-4:] if x]
    base = min(115, median(nonempty)) if nonempty else 0
    monday = race - timedelta(weeks=15, days=race.weekday())
    return [
        {
            "week": i + 1,
            "start": (monday + timedelta(weeks=i)).isoformat(),
            "phase": phase,
            "km": round(base * VOLUME[i], 1),
        }
        for i, phase in enumerate(PHASES)
    ]


def week(conn, profile):
    start = cfg.today()
    end = start + timedelta(days=6)
    stats = runs.metrics(runs.history(conn, profile["id"]), start)
    overview = targets(profile, stats)
    active = [w for w in overview if w["start"] <= start.isoformat()]
    current = active[-1] if active else overview[0]
    days = sorted({slot["day"] for slot in profile["availability"]})
    long_day = days[-1] if days else None
    if days:
        max_sessions = min(len(days), max(1, min(5, math.ceil(stats["runs"] / 8))))
        # Spread the week's sessions while retaining the last available day for the long run.
        chosen = (
            [long_day]
            if max_sessions == 1
            else [days[round(i * (len(days) - 1) / (max_sessions - 1))] for i in range(max_sessions)]
        )
    else:
        chosen = []
    goal_pace = profile["goal_minutes"] * 60 / 42.195
    easy_pace = max(goal_pace * 1.10, stats["pace_seconds"] or goal_pace * 1.15)
    existing = db.rows(
        conn,
        select(db.workouts).where(
            db.workouts.c.profile_id == profile["id"],
            db.workouts.c.date.between(start.isoformat(), end.isoformat()),
        ),
    )
    displaced = any(
        not w["completed"]
        and not fits(profile["availability"], date.fromisoformat(w["date"]), w["start"], w["duration_min"])
        for w in existing
    )
    for offset in range(7):
        day = start + timedelta(days=offset)
        distance = next(
            (w["km"] for w in reversed(overview) if w["start"] <= day.isoformat()), overview[0]["km"]
        )
        if (
            displaced
            or not distance
            or day.weekday() not in chosen
            or day.isoformat() > profile["race_date"]
        ):
            continue
        long_run = day.weekday() == long_day and len(chosen) > 1
        quality = len(chosen) >= 3 and day.weekday() == chosen[1] and day.weekday() != (long_day - 1) % 7
        kind = "Long run" if long_run else "Steady run" if quality else "Easy run"
        share = (0.34 if long_run else 0.66 / (len(chosen) - 1)) if len(chosen) > 1 else 0.35
        km = max(
            1,
            round(min(distance * share, max(3, stats["longest_km"] * (1.07 if long_run else 0.95))) * 2)
            / 2,
        )
        pace = max(goal_pace, easy_pace * 0.95) if quality else easy_pace
        available = [w for w in profile["availability"] if w["day"] == day.weekday()]
        longest_window = max(minutes(w["end"]) - minutes(w["start"]) for w in available)
        km = min(km, math.floor(longest_window * 60 / pace * 2) / 2)
        if km < 1:
            continue
        duration = max(1, math.ceil(km * pace / 60))
        choices = slots(profile["availability"], day, duration)
        if day == start:
            now = datetime.now(cfg.ZONE).strftime("%H:%M")
            choices = [value for value in choices if value >= now]
        if not choices:
            continue
        preferred = "19:00" if day.weekday() == 1 else "08:00" if long_run else "07:00"
        when = min(choices, key=lambda value: abs(minutes(value) - minutes(preferred)))
        if db.one(
            conn,
            select(db.workouts.c.id).where(
                db.workouts.c.profile_id == profile["id"],
                (db.workouts.c.date == day.isoformat()) | (db.workouts.c.origin_day == day.isoformat()),
            ),
        ):
            continue
        purpose = {
            "Long run": "Build time on feet at a conversational effort.",
            "Easy run": "Keep the effort relaxed and support recovery between sessions.",
            "Steady run": "Settle into a controlled rhythm after an easy warm-up.",
        }[kind]
        db.insert_once(
            conn,
            db.workouts,
            id=db.uid(),
            profile_id=profile["id"],
            origin_day=day.isoformat(),
            date=day.isoformat(),
            start=when,
            kind=kind,
            purpose=purpose,
            distance_km=km,
            duration_min=duration,
            completed=False,
            revision=0,
        )
    items = db.rows(
        conn,
        select(db.workouts)
        .where(
            db.workouts.c.profile_id == profile["id"],
            db.workouts.c.date.between(start.isoformat(), end.isoformat()),
        )
        .order_by(db.workouts.c.date, db.workouts.c.start),
    )
    return {
        "overview": overview,
        "week": current["week"],
        "workouts": items,
        "stats": stats,
        "target_pace": runs.pace(goal_pace),
        "race_date": profile["race_date"],
        "goal_minutes": profile["goal_minutes"],
    }


def route_options(distance, city=DEFAULT_CITY):
    location = get_city(city)
    routes = cfg.asset(location.routes_file)
    result = []
    for route in routes:
        laps = max(1, min(25, round(distance / route["distance_km"])))
        result.append(
            {
                **route,
                "city_name": location.name,
                "laps": laps,
                "total_km": round(laps * route["distance_km"], 2),
            }
        )
    return sorted(result, key=lambda route: abs(route["total_km"] - distance))


def conditions(forecast, day, start):
    if not forecast:
        return None
    hour = f"{start[:2]}:00"
    if forecast.get("replay"):
        return next(
            (
                r
                for r in forecast["windows"]
                if datetime.fromisoformat(r["time"]).weekday() == day.weekday() and r["time"][11:16] == hour
            ),
            None,
        )
    prefix = f"{day.isoformat()}T{hour}"
    return next((r for r in forecast["windows"] if r["time"].startswith(prefix)), None)


def weather_cost(row):
    if not row:
        return 0
    temp = row.get("temperature_c")
    return (
        max((temp if temp is not None else 16) - 22, 0) * 2
        + max(3 - (temp if temp is not None else 16), 0)
        + min(12, row.get("precipitation_mm") or 0) * 4
        + max((row.get("wind_kph") or 0) - 20, 0) * 0.35
        + max((row.get("aqi") or 0) - 40, 0) * 0.35
    )


def make_proposal(
    conn,
    profile,
    plan,
    forecast,
    *,
    trigger="weather",
    target_day=None,
    target_time=None,
    desired_day=None,
    session_id=None,
    force=False,
    daylight=None,
    sun_period=DAYTIME,
):
    active = [w for w in plan["workouts"] if not w["completed"]]
    if not active:
        return None, "There are no upcoming sessions to move."

    def available(w):
        return fits(profile["availability"], date.fromisoformat(w["date"]), w["start"], w["duration_min"])

    def solar_fits(day, start, duration):
        return daylight is None or fits_sun_window(day, start, duration, daylight, sun_period)

    if session_id:
        chosen = next((w for w in active if w["id"] == session_id), None)
        if chosen is None:
            return None, "That workout is no longer available to move."
    else:

        def priority(w):
            day = date.fromisoformat(w["date"])
            return (
                int(not available(w)),
                int(target_day == day.weekday()),
                int(not solar_fits(day, w["start"], w["duration_min"])),
                weather_cost(conditions(forecast, day, w["start"])),
            )

        chosen = max(active, key=priority)
    original_day = date.fromisoformat(chosen["date"])
    original = conditions(forecast, original_day, chosen["start"])
    valid = available(chosen)
    original_sun_fits = solar_fits(original_day, chosen["start"], chosen["duration_min"])
    if (
        target_time == chosen["start"]
        and desired_day == original_day.weekday()
        and valid
        and original_sun_fits
    ):
        return None, f"The workout is already scheduled for {original_day:%A} at {chosen['start']}."
    other_days = {w["date"] for w in plan["workouts"] if w["id"] != chosen["id"]}
    candidates = []
    for i in range(7):
        day = cfg.today() + timedelta(days=i)
        if day.isoformat() in other_days or day.isoformat() > profile["race_date"]:
            continue
        if desired_day is not None and day.weekday() != desired_day:
            continue
        for start in slots(profile["availability"], day, chosen["duration_min"]):
            if not solar_fits(day, start, chosen["duration_min"]):
                continue
            if datetime.combine(day, time.fromisoformat(start), cfg.ZONE) < datetime.now(cfg.ZONE):
                continue
            if (day, start) == (original_day, chosen["start"]):
                continue
            reading = conditions(forecast, day, start)
            if (
                trigger == "weather"
                and (not reading or (not original and valid))
                and not force
                and original_sun_fits
            ):
                continue
            score = weather_cost(reading) + abs((day - original_day).days) * 2
            score += abs(minutes(start) - minutes(target_time or chosen["start"])) / (
                30 if target_time else 720
            )
            if target_time and (start < "12:00") != (target_time < "12:00"):
                score += 100
            candidates.append((score, day, start, reading))
    options = sorted(candidates, key=lambda row: row[0])
    next_km, duration = chosen["distance_km"], chosen["duration_min"]
    if trigger == "activity" and valid and plan["stats"]["runs"]:
        # Use the runner's recent distance trend only when both periods have activity.
        volumes = plan["stats"]["weekly_km"]
        previous = sum(volumes[-4:-2])
        latest = sum(volumes[-2:])
        if previous and latest and latest < 0.80 * previous and chosen["distance_km"] >= 3:
            next_km = max(2, round(chosen["distance_km"] * 0.85 * 2) / 2)
            duration = max(10, round(chosen["duration_min"] * next_km / chosen["distance_km"]))
            options = [(0, original_day, chosen["start"], original)]
    if not options:
        if daylight is not None:
            return None, f"No available window fits the entire workout {sun_period} this week."
        return (
            None,
            "No alternative fits the current availability and remaining workouts. Add another window to compare.",
        )
    _, day, start, reading = options[0]
    if trigger == "activity" and next_km != chosen["distance_km"]:
        reason = "The last two weeks have lower recorded distance than the previous two. A shorter session eases the change in load."
    elif not original_sun_fits:
        reason = f"The original session falls outside your requested timing. The full proposed workout fits {sun_period}."
    elif not valid:
        reason = "The scheduled workout falls outside your updated availability. This window fits the full session."
    elif original and reading and weather_cost(reading) > weather_cost(original) + 3 and not force:
        return (
            None,
            "The requested alternative has less favorable outdoor conditions. Keep the current window or compare a different time.",
        )
    elif target_time or desired_day is not None or force:
        reason = "This available window fits the requested timing and the other sessions in your week."
        if original and reading and weather_cost(reading) > weather_cost(original) + 3:
            reason += " The forecast is less favorable at the requested time."
    elif original and reading and weather_cost(original) - weather_cost(reading) >= 3:
        reason = "The alternative window has more favorable outdoor conditions and fits the full workout."
    else:
        return (
            None,
            "Your current workout fits the available windows. The evidence does not justify moving it.",
        )
    if daylight is not None and original_sun_fits:
        reason += f" The entire session fits {sun_period}."
    after = {
        **chosen,
        "date": day.isoformat(),
        "start": start,
        "distance_km": next_km,
        "duration_min": duration,
    }
    detail = {
        "city": profile["city"],
        "city_name": get_city(profile["city"]).name,
        "before": chosen,
        "after": after,
        "before_weather": original,
        "after_weather": reading,
        "reason": reason,
        "replay": bool(forecast and forecast.get("replay")),
        "recorded_at": forecast["recorded_at"] if forecast and forecast.get("replay") else None,
        "source_url": (forecast or {}).get("source_url"),
    }
    if daylight is not None:
        rise, sunset = daylight[day.isoformat()]
        detail["daylight"] = {"sunrise": rise.isoformat(), "sunset": sunset.isoformat()}
    for prior in db.rows(
        conn,
        select(db.proposals).where(
            db.proposals.c.workout_id == chosen["id"],
            db.proposals.c.base_revision == chosen["revision"],
            db.proposals.c.status == "pending",
        ),
    ):
        if prior["detail"] == detail:
            return {"id": prior["id"], "status": "pending", **detail}, reason
    key = db.uid()
    conn.execute(
        db.proposals.insert().values(
            id=key,
            profile_id=profile["id"],
            workout_id=chosen["id"],
            base_revision=chosen["revision"],
            status="pending",
            detail=detail,
        )
    )
    return {"id": key, "status": "pending", **detail}, reason


def apply_proposal(conn, key, profile_id):
    q = db.proposals
    runner = db.profile(conn, profile_id, for_update=True)
    p = db.one(conn, select(q).where(q.c.id == key, q.c.profile_id == profile_id).with_for_update())
    if not p:
        raise LookupError("This proposal could not be found.")
    if p["status"] == "applied":
        return "applied"
    if p["status"] != "pending":
        raise ValueError("This proposal is no longer pending.")
    if p["detail"].get("city", DEFAULT_CITY) != runner["city"]:
        raise ValueError("The running city changed. Ask for a comparison in your current city.")
    after = p["detail"]["after"]
    day = date.fromisoformat(after["date"])
    occupied = db.one(
        conn,
        select(db.workouts.c.id).where(
            db.workouts.c.profile_id == profile_id,
            db.workouts.c.date == after["date"],
            db.workouts.c.id != p["workout_id"],
        ),
    )
    if (
        occupied
        or day.isoformat() > runner["race_date"]
        or datetime.combine(day, time.fromisoformat(after["start"]), cfg.ZONE) < datetime.now(cfg.ZONE)
        or not fits(runner["availability"], day, after["start"], after["duration_min"])
    ):
        raise ValueError("Availability has changed. Ask for a fresh comparison.")
    updated = conn.execute(
        db.workouts.update()
        .where(
            db.workouts.c.id == p["workout_id"],
            db.workouts.c.revision == p["base_revision"],
            db.workouts.c.completed.is_(False),
        )
        .values(
            date=after["date"],
            start=after["start"],
            distance_km=after["distance_km"],
            duration_min=after["duration_min"],
            revision=p["base_revision"] + 1,
        )
    )
    if not updated.rowcount:
        if conn.scalar(select(q.c.status).where(q.c.id == key)) == "applied":
            return "applied"
        raise ValueError("The workout has changed. Ask for a fresh comparison.")
    conn.execute(q.update().where(q.c.id == key).values(status="applied"))
    conn.execute(
        q.update()
        .where(q.c.workout_id == p["workout_id"], q.c.status == "pending")
        .values(status="expired")
    )
    return "applied"


def calendar_file(items):
    cal = Calendar()
    cal.add("prodid", "-//RunPilot//Training Calendar//EN")
    cal.add("version", "2.0")
    cal.add("x-wr-calname", "RunPilot training")
    for w in items:
        event = Event()
        start = (
            datetime.fromisoformat(w["date"] + "T" + w["start"]).replace(tzinfo=cfg.ZONE).astimezone(UTC)
        )
        for key, value in {
            "uid": w["id"] + "@runpilot.local",
            "dtstamp": datetime.now(UTC),
            "dtstart": start,
            "dtend": start + timedelta(minutes=w["duration_min"]),
            "sequence": w["revision"],
            "summary": f"{w['kind']} · {w['distance_km']:g} km",
            "description": w["purpose"],
        }.items():
            event.add(key, value)
        cal.add_component(event)
    return cal.to_ical()
