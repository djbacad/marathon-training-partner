import csv
import hashlib
import io
import math
from datetime import date, datetime, timedelta
from pathlib import Path

import gpxpy
from sqlalchemy import select

from . import db
from . import settings as cfg


def pace(seconds):
    if not seconds:
        return "—"
    minutes, remainder = divmod(round(seconds), 60)
    return f"{minutes}:{remainder:02d}"


def history(conn, profile_id):
    return db.rows(
        conn,
        select(db.activities)
        .where(db.activities.c.profile_id == profile_id)
        .order_by(db.activities.c.date.desc(), db.activities.c.id),
    )


def metrics(runs, end=None):
    end = end or cfg.today()
    start = end - timedelta(days=55)
    recent = [r for r in runs if start.isoformat() <= r["date"] <= end.isoformat()]
    weeks = [0.0] * 8
    for run in recent:
        weeks[(date.fromisoformat(run["date"]) - start).days // 7] += run["distance_km"]
    distance = sum(r["distance_km"] for r in recent)
    duration = sum(r["duration_min"] for r in recent)
    return {
        "runs": len(recent),
        "distance_km": round(distance, 1),
        "duration_min": round(duration),
        "avg_pace": pace(duration * 60 / distance if distance else 0),
        "pace_seconds": round(duration * 60 / distance, 2) if distance else None,
        "longest_km": round(max((r["distance_km"] for r in recent), default=0), 1),
        "weekly_km": [round(x, 1) for x in weeks],
        "weekly_average": round(distance / 8, 1),
        "start": start.isoformat(),
        "end": end.isoformat(),
    }


def validated(day, km, minutes):
    if not day or not all(math.isfinite(x) and x > 0 for x in (km, minutes)):
        raise ValueError("Each activity needs a date, positive distance and positive moving time.")
    return {"date": day.isoformat(), "distance_km": round(km, 6), "duration_min": round(minutes, 4)}


def parse_file(name, content):
    ext = Path(name).suffix.lower()
    if ext == ".gpx":
        try:
            if b"<!DOCTYPE" in content.upper():
                raise ValueError("Choose a GPX track without a document type declaration.")
            track = gpxpy.parse(content, version=None)
            result = []
            for item in track.tracks:
                segments = [s for s in item.segments if len(s.points) >= 2]
                if not segments or any(
                    p.time is None for s in segments for p in (s.points[0], s.points[-1])
                ):
                    raise ValueError("GPX tracks need timestamped start and end points.")
                first = segments[0].points[0].time
                day = first.astimezone(cfg.ZONE).date() if first.tzinfo else first.date()
                km = sum(s.length_2d() for s in segments) / 1000
                minutes = sum((s.points[-1].time - s.points[0].time).total_seconds() for s in segments) / 60
                result.append(validated(day, km, minutes))
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("Could not read the GPX track.") from exc
    elif ext == ".csv":
        reader = csv.reader(io.StringIO(content.decode("utf-8-sig")))
        headers = [field.strip().lower() for field in next(reader, [])]
        result = []
        for number, row in enumerate(reader, 2):
            if not any(value.strip() for value in row):
                continue
            # In metric Strava exports the first Distance is displayed in km;
            # a later field with the same header contains metres.
            fields = {}
            for key, value in zip(headers, row):
                fields.setdefault(key, value.strip())
            try:
                kind = fields.get("activity type", "run").lower()
                if kind not in {"run", "trail run", "virtual run", "trailrun", "virtualrun"}:
                    continue
                raw_date = fields.get("date") or fields.get("activity date", "")
                try:
                    day = date.fromisoformat(raw_date[:10])
                except ValueError:
                    day = datetime.strptime(raw_date, "%b %d, %Y, %I:%M:%S %p").date()
                km = float(fields.get("distance_km") or fields["distance"])
                mins = (
                    float(fields["duration_min"])
                    if fields.get("duration_min")
                    else float(fields.get("moving time") or fields["elapsed time"]) / 60
                )
                result.append(validated(day, km, mins))
            except (TypeError, KeyError, ValueError) as exc:
                raise ValueError(
                    f"CSV row {number} needs date, distance_km and duration_min. Metric Strava exports are also supported."
                ) from exc
    else:
        raise ValueError("Choose a CSV or timestamped GPX file.")
    if not result:
        raise ValueError("The file contains no running activities.")
    return result


def import_runs(conn, name, parsed):
    added = 0
    for run in parsed:
        identity = f"{run['date']}|{run['distance_km']:.5f}|{run['duration_min']:.3f}"
        added += db.insert_once(
            conn,
            db.activities,
            **run,
            id=db.uid(),
            profile_id="personal",
            original_date=run["date"],
            source=name,
            fingerprint=hashlib.sha256(identity.encode()).hexdigest(),
        )
    return added
