import html
import re
from datetime import timedelta

from . import outdoor, remote_mcp
from . import settings as cfg


def literature_query(text, suggested=None):
    if re.search(r"\btaper(?:ing|s)?\b", text, re.I):
        return "marathon[Title] AND (taper[Title] OR tapers[Title] OR tapering[Title]) AND runners[Title/Abstract]"
    if suggested and re.fullmatch(r"[a-zA-Z0-9 \[\]()/,'\"-]{3,220}", str(suggested)):
        return suggested
    for pattern, term in (
        (r"fuel|carbohydrat|nutrition", "carbohydrate"),
        (r"hydrat|fluid", "hydration"),
        (r"strength|resistance", "strength training"),
        (r"interval|hiit", "interval training"),
        (r"heat|temperature", "heat"),
        (r"injur", "injury"),
        (r"recover|sleep", "recovery"),
        (r"cadence|stride", "cadence"),
        (r"pac(?:e|ing)", "pacing"),
    ):
        if re.search(pattern, text, re.I):
            return f"(running[Title] OR marathon[Title]) AND {term}[Title/Abstract]"
    return "marathon[Title] AND (training[Title] OR pacing[Title]) AND recreational[Title/Abstract]"


def article_source(pmid, article):
    def clean(value):
        return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", str(value or ""))).split())

    abstract = clean(article.get("abstract"))
    if abstract.casefold() == "[abstract not available]":
        abstract = ""
    journal = (article.get("journal") or {}).get("title")
    year = (article.get("publication_date") or {}).get("year")
    authors = article.get("authors") or []
    names = [
        a.get("collective_name") or " ".join(filter(None, (a.get("fore_name"), a.get("last_name"))))
        for a in authors[:3]
    ]
    return {
        "id": f"pubmed-{pmid}",
        "kind": "PubMed",
        "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        "title": clean(article.get("title")) or f"PubMed record {pmid}",
        "section": " · ".join(str(s) for s in (journal, year, f"PMID {pmid}") if s),
        "excerpt": abstract if len(abstract) <= 5000 else abstract[:2200] + " […] " + abstract[-2200:],
        "attribution": ", ".join(filter(None, names)) + (" et al." if len(authors) > 3 else ""),
        "context": "Excerpt from the indexed abstract."
        if abstract
        else "Open the PubMed record for publication details. No abstract was retrieved.",
    }


class LiveTools:
    def __init__(self, tool, source, notice):
        self.tool = tool
        self.source = source
        self.notice = notice

    async def invoke(self, key, method, args, summarize, normalize, describe, inputs=None):
        server = remote_mcp.SERVERS[key]

        async def run():
            return normalize(await remote_mcp.call(key, method, args))

        return await self.tool(
            server.name,
            summarize,
            run,
            describe,
            optional=True,
            mcp={
                "scope": "remote",
                "transport": "Streamable HTTP",
                "server": server.name,
                "endpoint": server.url,
                "method": method,
                "inputs": inputs if inputs is not None else args,
            },
        )

    async def daylight(self, location, day, start=None, duration=None):
        args = {
            "lat": location.latitude,
            "lng": location.longitude,
            "date": day.isoformat(),
            "tz": cfg.ZONE.key,
        }
        result = await self.invoke(
            "daylight",
            "get_sun_times",
            args,
            f"{location.name} · {day.isoformat()}",
            lambda row: outdoor.daylight_card(row, location.name, day, start, duration),
            lambda c: f"Sunrise {c['sunrise'][11:16]} · sunset {c['sunset'][11:16]} · {c['timezone']}",
        )
        if result is None:
            self.notice(f"Daylight times are unavailable for {location.name} on {day.isoformat()}.")
            return None
        self.source(
            {
                "id": f"daylight-{location.name}-{day}",
                "kind": "Daylight",
                "title": f"Daylight in {location.name}",
                "url": "https://sunrise-sunset.org/",
                "section": f"{day} · {cfg.ZONE.key}",
                "excerpt": f"Sunrise {result['sunrise'][11:19]} · sunset {result['sunset'][11:19]}. "
                + result["verdict"],
                "attribution": "Sunrise-Sunset.org",
            }
        )
        return result

    async def daylight_week(self, location):
        start = cfg.today()
        days = [start + timedelta(days=i) for i in range(7)]
        args = {
            "lat": location.latitude,
            "lng": location.longitude,
            "date_start": str(start),
            "date_end": str(days[-1]),
            "tz": cfg.ZONE.key,
        }

        def windows(data):
            records = {row["date"]: row for row in data["days"]}
            return {str(d): outdoor.daylight_window(records[str(d)], d) for d in days}

        result = await self.invoke(
            "daylight",
            "get_sun_times_range",
            args,
            f"Training windows in {location.name}",
            windows,
            lambda v: f"{len(v)} local sunrise and sunset pairs",
        )
        if result is None:
            self.notice("Could not verify daylight for the training week.")
            return {}
        self.source(
            {
                "id": f"daylight-week-{location.name}-{start}",
                "kind": "Daylight",
                "title": f"Daylight for the training week in {location.name}",
                "url": "https://sunrise-sunset.org/",
                "section": f"{days[0]} – {days[-1]} · {cfg.ZONE.key}",
                "excerpt": "\n".join(
                    f"{d} · {rise:%H:%M} – {sunset:%H:%M}" for d, (rise, sunset) in result.items()
                ),
                "attribution": "Sunrise-Sunset.org",
            }
        )
        return result

    async def terrain(self, routes, text):
        for route in routes:
            path = outdoor.route_path(route)
            args = {"path": path, "samples": 45, "include_samples": False, "source": "opentopodata"}
            result = await self.invoke(
                "elevation",
                "elevation_get_profile",
                args,
                route["name"],
                lambda raw: outdoor.elevation_summary(raw, route),
                lambda t: (
                    f"Estimated ascent {t['ascent_m']} m across {route['total_km']:g} km · {t['samples']} terrain samples"
                ),
                inputs={
                    "route": route["name"],
                    "city": route["city_name"],
                    "vertices": len(path),
                    "samples": args["samples"],
                    "include_samples": args["include_samples"],
                    "source": args["source"],
                },
            )
            if result is None:
                self.notice(f"Elevation data was unavailable for {route['name']}.")
                continue
            route["terrain"] = result
            self.source(
                {
                    "id": f"elevation-{route['id']}",
                    "kind": "Elevation",
                    "title": f"Terrain on {route['name']}",
                    "section": f"{route['total_km']:g} km · {route['laps']} {'lap' if route['laps'] == 1 else 'laps'}",
                    "url": "https://www.opentopodata.org/datasets/srtm/",
                    "excerpt": f"Estimated ascent {result['ascent_m']} m ({result['ascent_per_km']} m/km). "
                    f"{result['samples']} samples with data, {result['missing']} missing.",
                    "attribution": result["attribution"],
                }
            )
        if all(r.get("terrain") and not r["terrain"]["missing"] for r in routes):
            if re.search(
                r"\bflat(?:ter|test)?\b|\b(less|least|lower) (climb|ascent|elevation gain)", text, re.I
            ):
                routes.sort(key=lambda r: r["terrain"]["ascent_per_km"])
            elif re.search(
                r"\bhill(?:y|ier|iest)\b|\b(more|most|higher) (climb|ascent|elevation gain)", text, re.I
            ):
                routes.sort(key=lambda r: -r["terrain"]["ascent_per_km"])

    async def papers(self, query):
        def identifiers(data):
            return list(
                dict.fromkeys(str(p) for p in data["pmids"] if re.fullmatch(r"[1-9]\d{0,8}", str(p)))
            )[:3]

        pmids = await self.invoke(
            "pubmed",
            "search_articles",
            {"query": query, "max_results": 3, "sort": "relevance"},
            "Search running literature",
            identifiers,
            lambda ids: "PMIDs " + ", ".join(ids) if ids else "No matching records",
        )
        if not pmids:
            self.notice(
                "PubMed search is unavailable."
                if pmids is None
                else "PubMed found no articles for this query."
            )
            return []

        def articles(data):
            return {str(a["identifiers"]["pmid"]): a for a in data["articles"]}

        records = await self.invoke(
            "pubmed",
            "get_article_metadata",
            {"pmids": pmids},
            "Read publication records and abstracts",
            articles,
            lambda records: f"Retrieved {len(records)} publication records",
        )
        if records is None:
            self.notice("PubMed found article IDs, but publication details are unavailable.")
        return [self.source(article_source(pmid, (records or {}).get(pmid, {}))) for pmid in pmids]
