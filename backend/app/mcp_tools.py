"""Local MCP transport for weather, air quality and pedestrian routing."""

import asyncio
import logging
import os
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

from . import settings as cfg
from .cities import DEFAULT_CITY, get_city

server = FastMCP("RunPilot environment", log_level="WARNING")
logging.getLogger("httpx").setLevel(logging.WARNING)
_forecasts = {}


@server.tool()
async def city_forecast(city: str = DEFAULT_CITY, replay: bool = False) -> dict[str, Any]:
    """Return the city's seven-day hourly weather and European AQI, or its historical heat replay."""
    location = get_city(city)
    if replay:
        return {
            **cfg.asset(location.replay_file),
            "city": city,
            "replay": True,
            "air_quality": "Unrecorded",
        }
    now = datetime.now(UTC)
    cached = _forecasts.get(city)
    if cached and now - cached[0] < timedelta(minutes=30):
        return cached[1]
    base = {
        "latitude": location.latitude,
        "longitude": location.longitude,
        "forecast_days": 7,
        "timezone": "GMT",
    }
    async with httpx.AsyncClient(timeout=10) as client:
        weather, air = await asyncio.gather(
            client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={**base, "hourly": "temperature_2m,precipitation,wind_speed_10m"},
            ),
            client.get(
                "https://air-quality-api.open-meteo.com/v1/air-quality",
                params={**base, "hourly": "european_aqi"},
            ),
            return_exceptions=True,
        )
    if isinstance(weather, Exception) or not weather.is_success:
        if cached and now - cached[0] < timedelta(hours=6):
            return {**cached[1], "stale": True}
        raise ValueError(
            f"The live {location.name} forecast is unavailable. Try again or select the recorded heat replay."
        )
    hours = weather.json()["hourly"]
    air_hours = air.json().get("hourly", {}) if isinstance(air, httpx.Response) and air.is_success else {}
    aqi = dict(zip(air_hours.get("time", []), air_hours.get("european_aqi", [])))
    windows = []
    for i, stamp in enumerate(hours["time"]):
        local = datetime.fromisoformat(stamp).replace(tzinfo=UTC).astimezone(cfg.ZONE)
        windows.append(
            {
                "time": local.isoformat(timespec="minutes"),
                "temperature_c": hours["temperature_2m"][i],
                "precipitation_mm": hours["precipitation"][i],
                "wind_kph": hours["wind_speed_10m"][i],
                "aqi": aqi.get(stamp),
            }
        )
    result = {
        "title": f"{location.name} hourly forecast",
        "city": city,
        "source_url": str(weather.request.url),
        "recorded_at": now.isoformat(),
        "attribution": "Weather by Open-Meteo. Air quality by CAMS, distributed by Open-Meteo (CC BY 4.0).",
        "timezone": cfg.ZONE.key,
        "replay": False,
        "air_quality": "European AQI" if aqi else "Unavailable",
        "air_url": str(air.request.url) if aqi else None,
        "windows": windows,
    }
    _forecasts[city] = (now, result)
    return result


@server.tool()
async def madrid_forecast(replay: bool = False) -> dict[str, Any]:
    """Return the Madrid forecast for clients that use the original tool name."""
    return await city_forecast(DEFAULT_CITY, replay)


@server.tool()
async def pedestrian_route(
    origin: str, destination: str, via: list[str] | None = None, city: str = DEFAULT_CITY
) -> dict[str, Any]:
    """Calculate a pedestrian route in the selected city between named places, with optional stops."""
    from urllib.parse import quote

    location = get_city(city)
    key = os.getenv("TOMTOM_API_KEY")
    if not key:
        raise ValueError("Custom routes require TOMTOM_API_KEY.")
    names = [origin, *(via or [])[:3], destination]
    async with httpx.AsyncClient(timeout=12) as client:

        async def geocode(name):
            res = await client.get(
                "https://api.tomtom.com/search/2/search/" + quote(name[:150], safe="") + ".json",
                params={
                    "key": key,
                    "countrySet": "ES",
                    "lat": location.latitude,
                    "lon": location.longitude,
                    "radius": 40000,
                    "limit": 1,
                },
            )
            if not res.is_success or not res.json().get("results"):
                raise ValueError("TomTom could not match one of the requested places.")
            point = res.json()["results"][0]["position"]
            return f"{point['lat']},{point['lon']}"

        locations = await asyncio.gather(*(geocode(name) for name in names))
        response = await client.get(
            "https://api.tomtom.com/routing/1/calculateRoute/" + ":".join(locations) + "/json",
            params={"key": key, "travelMode": "pedestrian", "routeType": "shortest", "traffic": "false"},
        )
    if not response.is_success or not response.json().get("routes"):
        raise ValueError("TomTom could not calculate a pedestrian route for these places.")
    route = response.json()["routes"][0]
    km = round(route["summary"]["lengthInMeters"] / 1000, 2)
    return {
        "id": f"tomtom-{city}",
        "city_name": location.name,
        "name": origin + " to " + destination,
        "description": "Pedestrian route via " + ", ".join(names),
        "distance_km": km,
        "total_km": km,
        "laps": 1,
        "attribution": "© TomTom",
        "source_url": "https://www.tomtom.com/maps/",
        "coordinates": [[p["longitude"], p["latitude"]] for leg in route["legs"] for p in leg["points"]],
    }


if __name__ == "__main__":
    server.run(transport="stdio")
