"""Clients for the external routing API."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

import requests

from apps.core.exceptions import RouteNotFoundError, UpstreamServiceError
from apps.core.geo import METERS_PER_MILE, Coordinate, decode_polyline

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Route:
    distance_miles: float
    duration_seconds: float
    path: list[Coordinate]


class RoutingProvider(Protocol):
    def route(self, start: Coordinate, finish: Coordinate) -> Route: ...


class OsrmRoutingProvider:
    """Driving routes from an OSRM server (https://project-osrm.org) -- free, no API key.

    A single request returns the distance, duration and full geometry of the route,
    which is everything the planner needs.
    """

    _UNROUTABLE_CODES = {"NoRoute", "NoSegment"}

    def __init__(
        self,
        base_url: str,
        timeout: float,
        profile: str = "driving",
        user_agent: str = "fuel-route-planner",
        session: requests.Session | None = None,
    ):
        self._base_url = base_url.rstrip("/")
        self._profile = profile
        self._headers = {"User-Agent": user_agent}
        self._timeout = timeout
        self._session = session or requests.Session()

    def route(self, start: Coordinate, finish: Coordinate) -> Route:
        url = (
            f"{self._base_url}/route/v1/{self._profile}/"
            f"{start.longitude},{start.latitude};{finish.longitude},{finish.latitude}"
        )
        params = {
            "overview": "full",
            "geometries": "polyline",
            "steps": "false",
            "alternatives": "false",
        }
        try:
            response = self._session.get(
                url, params=params, headers=self._headers, timeout=self._timeout
            )
        except requests.RequestException as error:
            logger.warning("Routing request failed: %s", error)
            raise UpstreamServiceError("The routing service could not be reached.") from error

        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}

        if payload.get("code") in self._UNROUTABLE_CODES:
            raise RouteNotFoundError("No drivable route was found between the two locations.")
        if not response.ok or payload.get("code") != "Ok":
            logger.warning(
                "Routing service error: HTTP %s, code %r", response.status_code, payload.get("code")
            )
            raise UpstreamServiceError(
                f"The routing service returned an error (HTTP {response.status_code})."
            )

        try:
            route = payload["routes"][0]
            return Route(
                distance_miles=float(route["distance"]) / METERS_PER_MILE,
                duration_seconds=float(route["duration"]),
                path=decode_polyline(route["geometry"]),
            )
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise UpstreamServiceError(
                "The routing service returned an unexpected response."
            ) from error
