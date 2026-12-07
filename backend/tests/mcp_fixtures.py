"""Deterministic responses matching the public MCP contracts, for offline tests only."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


async def public_call(key, method, args):
    def solar(day):
        zone = ZoneInfo(args["tz"])
        return {
            "date": str(day),
            "sunrise": datetime.combine(day, time(8, 7, 59), zone).isoformat(),
            "sunset": datetime.combine(day, time(17, 21, 58), zone).isoformat(),
        }

    if method == "get_sun_times":
        return solar(date.fromisoformat(args["date"]))
    if method == "get_sun_times_range":
        start, end = date.fromisoformat(args["date_start"]), date.fromisoformat(args["date_end"])
        return {"days": [solar(start + timedelta(days=n)) for n in range((end - start).days + 1)]}
    if method == "elevation_get_profile":
        return {
            "summary": {"ascent_m": len(args["path"]) // 4, "total_distance_m": 5000},
            "samples_with_data": args["samples"],
            "missing_samples": 0,
            "attribution": "Test terrain dataset.",
        }
    if method == "search_articles":
        return {"pmids": ["34651125"], "returned_count": 1, "total_count": 1}
    if method == "get_article_metadata":
        return {
            "articles": [
                {
                    "identifiers": {"pmid": "34651125"},
                    "title": "Longer Disciplined Tapers Improve Marathon Performance for Recreational Runners.",
                    "abstract": "Fixture abstract about tapering.",
                    "publication_date": {"year": "2021"},
                    "journal": {"title": "Frontiers in Sports and Active Living"},
                    "authors": [{"fore_name": "Barry", "last_name": "Smyth"}],
                }
            ]
        }
    raise AssertionError((key, method))
