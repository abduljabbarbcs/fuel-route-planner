"""Offline US city -> coordinate lookup backed by ``data/us_places.csv``.

Used to geocode the fuel stations at import time and to resolve "City, ST" request
inputs without calling an external geocoding API.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from django.conf import settings

from .geo import Coordinate

_ABBREVIATIONS = (
    (re.compile(r"\bst\b"), "saint"),
    (re.compile(r"\bft\b"), "fort"),
    (re.compile(r"\bmt\b"), "mount"),
)
_NON_ALPHANUMERIC = re.compile(r"[^a-z0-9]+")


def normalize_place_name(name: str) -> str:
    """Canonical key for a place name: case, punctuation and spacing are ignored."""
    key = name.lower().replace(".", " ").replace("'", "")
    for pattern, replacement in _ABBREVIATIONS:
        key = pattern.sub(replacement, key)
    return _NON_ALPHANUMERIC.sub("", key)


@dataclass(frozen=True, slots=True)
class Place:
    name: str
    state: str
    coordinate: Coordinate


class Gazetteer:
    def __init__(self, places: list[Place]):
        self._count = len(places)
        self._states = {place.state for place in places}
        self._places: dict[tuple[str, str], Place] = {}
        for place in places:
            self._places.setdefault((normalize_place_name(place.name), place.state), place)

    @classmethod
    def from_csv(cls, path: Path) -> Gazetteer:
        with Path(path).open(newline="", encoding="utf-8") as handle:
            return cls(
                [
                    Place(
                        name=row["name"],
                        state=row["state"],
                        coordinate=Coordinate(float(row["latitude"]), float(row["longitude"])),
                    )
                    for row in csv.DictReader(handle)
                ]
            )

    def __len__(self) -> int:
        return self._count

    def has_state(self, state: str) -> bool:
        return state.strip().upper() in self._states

    def find(self, city: str, state: str) -> Place | None:
        return self._places.get((normalize_place_name(city), state.strip().upper()))

    def lookup(self, city: str, state: str) -> Coordinate | None:
        place = self.find(city, state)
        return place.coordinate if place else None


@lru_cache(maxsize=1)
def get_gazetteer() -> Gazetteer:
    """Process-wide gazetteer, loaded from disk on first use."""
    return Gazetteer.from_csv(settings.GAZETTEER_PATH)
