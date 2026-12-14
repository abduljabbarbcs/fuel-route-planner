"""Find the fuel stations that lie along a route."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from apps.core.geo import Coordinate
from apps.stations.index import StationIndex
from apps.stations.models import FuelStation


@dataclass(frozen=True, slots=True)
class RouteStation:
    station: FuelStation
    mile_marker: float  # how far along the route the station is
    detour_miles: float  # straight-line distance from the route to the station
    route_point: Coordinate  # the point on the route closest to the station


def find_stations_along_route(
    samples: Iterable[tuple[float, Coordinate]], index: StationIndex, max_detour_miles: float
) -> list[RouteStation]:
    """Return stations within ``max_detour_miles`` of the sampled route, in route order.

    Each station is placed at the route sample closest to it.
    """
    closest: dict[int, tuple[float, float, Coordinate, FuelStation]] = {}
    for mile_marker, point in samples:
        for station, distance in index.near(point, max_detour_miles):
            key = id(station)
            best = closest.get(key)
            if best is None or distance < best[0]:
                closest[key] = (distance, mile_marker, point, station)

    found = [
        RouteStation(
            station=station, mile_marker=mile_marker, detour_miles=distance, route_point=point
        )
        for distance, mile_marker, point, station in closest.values()
    ]
    found.sort(key=lambda item: item.mile_marker)
    return found
