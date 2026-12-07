"""Running locations shared by the workspace, coaching tools and route catalog."""

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class City:
    name: str
    latitude: float
    longitude: float
    routes_file: str
    replay_file: str


DEFAULT_CITY = "madrid"
CITIES = {
    "madrid": City("Madrid", 40.415, -3.683, "routes.json", "weather_replay.json"),
    "valencia": City("Valencia", 39.4699, -0.3763, "routes-valencia.json", "weather_replay-valencia.json"),
    "barcelona": City(
        "Barcelona", 41.3874, 2.1686, "routes-barcelona.json", "weather_replay-barcelona.json"
    ),
}


def get_city(key):
    if key not in CITIES:
        raise ValueError("Choose a running city from the workspace.")
    return CITIES[key]


def city_in_question(text, default):
    words = unicodedata.normalize("NFKD", text.casefold())
    words = "".join(c for c in words if not unicodedata.combining(c))
    matches = [key for key in CITIES if re.search(rf"\b{re.escape(key)}\b", words)]
    return matches[0] if len(matches) == 1 else default
