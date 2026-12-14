"""Turn the user's start/finish text into coordinates.

Resolution is offline whenever possible so a request normally costs a single external
call (the route itself):

1. ``"lat,lon"``   -> used as-is.
2. ``"City, ST"``  -> looked up in the bundled gazetteer.
3. anything else   -> optional fallback geocoder (Nominatim), one call per location.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Protocol

import requests

from apps.core.exceptions import (
    InvalidLocationError,
    LocationNotFoundError,
    LocationOutsideUSAError,
    UpstreamServiceError,
)
from apps.core.gazetteer import Gazetteer
from apps.core.geo import Coordinate, is_within_usa

logger = logging.getLogger(__name__)

_COORDINATES = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
_COUNTRY_SUFFIXES = {"us", "usa", "u.s.", "u.s.a.", "united states", "united states of america"}

US_STATE_CODES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "district of columbia": "DC",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID", "illinois": "IL",
    "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
    "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI", "minnesota": "MN",
    "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR",
    "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC", "south dakota": "SD",
    "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA",
    "washington": "WA", "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
}  # fmt: skip


@dataclass(frozen=True)
class ResolvedLocation:
    query: str  # what the caller typed
    name: str  # human-readable name of what it resolved to
    coordinate: Coordinate


class Geocoder(Protocol):
    def geocode(self, query: str) -> tuple[Coordinate, str] | None: ...


class LocationResolver:
    def __init__(self, gazetteer: Gazetteer, fallback: Geocoder | None = None):
        self._gazetteer = gazetteer
        self._fallback = fallback

    def resolve(self, query: str) -> ResolvedLocation:
        text = query.strip()
        if not text:
            raise InvalidLocationError("A location must not be blank.")

        location = self._from_coordinates(query, text) or self._from_gazetteer(query, text)
        if location is None and self._fallback is not None:
            match = self._fallback.geocode(text)
            if match is not None:
                location = ResolvedLocation(query=query, name=match[1], coordinate=match[0])
        if location is None:
            raise LocationNotFoundError(
                f"Could not find the location '{text}'. Use 'City, ST' or 'latitude,longitude'."
            )
        if not is_within_usa(location.coordinate):
            raise LocationOutsideUSAError(f"'{text}' is not within the USA.")
        return location

    @staticmethod
    def _from_coordinates(query: str, text: str) -> ResolvedLocation | None:
        match = _COORDINATES.match(text)
        if match is None:
            return None
        latitude, longitude = float(match[1]), float(match[2])
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise InvalidLocationError(f"'{text}' is not a valid latitude,longitude pair.")
        return ResolvedLocation(
            query=query,
            name=f"{latitude:.5f}, {longitude:.5f}",
            coordinate=Coordinate(latitude, longitude),
        )

    def _from_gazetteer(self, query: str, text: str) -> ResolvedLocation | None:
        parts = [part.strip() for part in text.split(",")]
        if len(parts) == 3 and parts[2].lower() in _COUNTRY_SUFFIXES:
            parts.pop()
        if len(parts) != 2 or not all(parts):
            return None
        city, state = parts
        state_code = US_STATE_CODES.get(state.lower(), state.upper())
        place = self._gazetteer.find(city, state_code)
        if place is None:
            return None
        return ResolvedLocation(
            query=query, name=f"{place.name}, {place.state}", coordinate=place.coordinate
        )


class NominatimGeocoder:
    """Free-form address search via OpenStreetMap Nominatim -- free, no API key."""

    def __init__(
        self,
        base_url: str,
        user_agent: str,
        timeout: float,
        country_codes: str = "us",
        session: requests.Session | None = None,
    ):
        self._country_codes = country_codes
        self._url = f"{base_url.rstrip('/')}/search"
        self._headers = {"User-Agent": user_agent}
        self._timeout = timeout
        self._session = session or requests.Session()

    def geocode(self, query: str) -> tuple[Coordinate, str] | None:
        params = {
            "q": query,
            "format": "jsonv2",
            "limit": "1",
            "countrycodes": self._country_codes,
        }
        try:
            response = self._session.get(
                self._url, params=params, headers=self._headers, timeout=self._timeout
            )
            response.raise_for_status()
            results = response.json()
        except (requests.RequestException, ValueError) as error:
            logger.warning("Geocoding request failed: %s", error)
            raise UpstreamServiceError("The geocoding service is unavailable.") from error

        if not results:
            return None
        try:
            best = results[0]
            coordinate = Coordinate(float(best["lat"]), float(best["lon"]))
            return coordinate, str(best.get("display_name") or query)
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise UpstreamServiceError(
                "The geocoding service returned an unexpected response."
            ) from error
