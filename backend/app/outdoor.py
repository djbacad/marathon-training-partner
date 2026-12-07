import calendar
import math
import re
from datetime import UTC, date, datetime, time, timedelta

from . import settings as cfg

DAYLIGHT_TERMS = re.compile(r"\b(daylight|sunrise|sunset|dawn|dusk|before dark|still light)\b", re.I)
TERRAIN_TERMS = re.compile(
    r"\b(flat(?:ter|test)?|hill(?:s|y|ier|iest)?|climb(?:s|ing)?|elevation|terrain|ascent|gradient)\b", re.I
)
PAPER_TERMS = re.compile(
    r"\b(pubmed|stud(?:y|ies)|research|papers?|scientific evidence|meta-analysis)\b", re.I
)


def requested_day(text, model_date=None):
    today = cfg.today()
    iso = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
    if iso:
        return date.fromisoformat(iso[1])
    lower = text.lower()
    if "day after tomorrow" in lower:
        return today + timedelta(days=2)
    if "tomorrow" in lower:
        return today + timedelta(days=1)
    if re.search(r"\b(today|tonight)\b", lower):
        return today
    for month in range(1, 13):
        name = f"(?:{calendar.month_name[month]}|{calendar.month_abbr[month]})"
        match = re.search(rf"\b{name}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?", text, re.I)
        if not match:
            match = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{name}\b(?:,?\s+(\d{{4}}))?", text, re.I)
        if match:
            year = int(match[2]) if match[2] else today.year
            if not match[2] and (month, int(match[1])) < (today.month, today.day):
                year += 1
            return date(year, month, int(match[1]))
    if model_date:
        try:
            return date.fromisoformat(str(model_date))
        except ValueError:
            pass
    for weekday, name in enumerate(calendar.day_name):
        if re.search(rf"\b{name}\b", text, re.I):
            return today + timedelta(days=(weekday - today.weekday()) % 7)
    return None


def daylight_request(text, selection, workouts):
    day = requested_day(text, selection.get("local_date"))
    start = selection.get("start_time")
    clock = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)(?!\d)(?:\s*(am|pm)\b)?(?!\s*/)", text, re.I)
    short = re.search(r"\b(1[0-2]|0?[1-9])\s*(am|pm)\b", text, re.I)
    if clock or short:
        h, m, suffix = (int(clock[1]), int(clock[2]), clock[3]) if clock else (int(short[1]), 0, short[2])
        if suffix and 1 <= h <= 12:
            h = h % 12 + (12 if suffix.lower() == "pm" else 0)
        start = f"{h:02d}:{m:02d}"
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", str(start)):
        start = None
    length = selection.get("duration_minutes")
    span = re.search(
        r"\b(\d+(?:\.\d+)?)\s*[-–]?\s*(hours?|hrs?|minutes?|mins?)\b"
        r"(?!\s+(?:before|after)\b)(?:\s+(?:and\s+)?(\d+)\s*(?:minutes?|mins?)\b(?!\s+(?:before|after)\b))?",
        text,
        re.I,
    )
    if span:
        hours = span[2].lower().startswith("h")
        length = float(span[1]) * (60 if hours else 1) + (int(span[3]) if hours and span[3] else 0)
    if not isinstance(length, (int, float)) or not math.isfinite(length) or not 1 <= length <= 1440:
        length = None
    scheduled = next(
        (w for w in workouts if not w["completed"] and (not day or w["date"] == day.isoformat())), None
    )
    if scheduled and re.search(
        r"\b(next|scheduled|planned)\s+(?:\w+\s+)?(?:run|session|workout)\b", text, re.I
    ):
        day = day or date.fromisoformat(scheduled["date"])
        start = start or scheduled["start"]
        length = length or scheduled["duration_min"]
    return day or cfg.today(), start, round(length) if length else None


def local_stamp(value):
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("The daylight server returned a time without its time zone.")
    return stamp.astimezone(cfg.ZONE)


def daylight_window(row, day):
    if row.get("date") != day.isoformat():
        raise ValueError("The daylight server returned a different date.")
    try:
        sunrise, sunset = local_stamp(row["sunrise"]), local_stamp(row["sunset"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Sunrise and sunset were unavailable for this day.") from exc
    if sunrise.date() != day or sunset.date() != day or sunset <= sunrise:
        raise ValueError("The daylight window did not match the requested local day.")
    return sunrise, sunset


def run_interval(day, start, minutes):
    begin = datetime.combine(day, time.fromisoformat(start), cfg.ZONE)
    end = (begin.astimezone(UTC) + timedelta(minutes=minutes)).astimezone(cfg.ZONE)
    return begin, end


DAYTIME = "between sunrise and sunset"


def requested_sun_window(text):
    for window in ("after sunset", "before sunrise"):
        if re.search(r"\b" + window + r"\b", text, re.I) and not re.search(
            r"\b(?:not|never|avoid|instead of)\s+(?:running\s+)?" + window + r"\b", text, re.I
        ):
            return window
    return DAYTIME


def fits_sun_window(day, start, duration, windows, period):
    window = windows.get(day.isoformat())
    if not window:
        return False
    begin, end = run_interval(day, start, duration)
    if period == "after sunset":
        return begin >= window[1]
    if period == "before sunrise":
        return end <= window[0]
    return window[0] <= begin and end <= window[1]


def daylight_card(row, city_name, day, start, duration):
    rise, sunset = daylight_window(row, day)
    card = {
        "city": city_name,
        "date": day.isoformat(),
        "timezone": cfg.ZONE.key,
        "sunrise": rise.isoformat(),
        "sunset": sunset.isoformat(),
        "start": start,
        "duration_min": duration,
        "finish": None,
        "fits": None,
        "verdict": f"Sunrise is at {rise:%H:%M} and sunset is at {sunset:%H:%M} local time.",
    }
    if start and duration:
        begin, end = run_interval(day, start, duration)
        fits = rise <= begin and end <= sunset
        card.update(finish=end.isoformat(), fits=fits)
        if fits:
            card["verdict"] = f"The {start} run finishes at {end:%H:%M}, within daylight."
        else:
            issues = []
            if begin < rise:
                issues.append(
                    f"starts about {max(1, round((rise - begin).total_seconds() / 60))} min before sunrise"
                )
            if end > sunset:
                issues.append(
                    f"finishes about {max(1, round((end - sunset).total_seconds() / 60))} min after sunset"
                )
            card["verdict"] = f"The {start} run " + " and ".join(issues) + "."
    return card


def route_path(route):
    points = route["coordinates"]
    if len(points) > 1000:
        points = [points[round(i * (len(points) - 1) / 999)] for i in range(1000)]
    return [{"lat": lat, "lon": lon} for lon, lat in points]


def elevation_summary(data, route):
    summary = data.get("summary") or {}
    ascent = summary.get("ascent_m")
    samples = data.get("samples_with_data", 0)
    if not isinstance(ascent, (float, int)) or not math.isfinite(ascent) or ascent < 0 or not samples:
        raise ValueError("The elevation server returned insufficient terrain samples.")
    distance = summary.get("total_distance_m")
    if not isinstance(distance, (int, float)) or not math.isfinite(distance) or distance <= 0:
        raise ValueError("The elevation server could not measure this path.")
    return {
        "ascent_m": round(ascent * route["laps"]),
        "ascent_per_km": round(ascent / (distance / 1000), 1),
        "samples": samples,
        "missing": data.get("missing_samples", 0),
        "attribution": data.get("attribution") or "Elevation MCP via Open Topo Data.",
    }
