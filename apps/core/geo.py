"""Small, dependency-free geographic helpers."""

from __future__ import annotations

from collections.abc import Sequence
from math import asin, cos, radians, sin, sqrt
from typing import NamedTuple

EARTH_RADIUS_MILES = 3958.7613
MILES_PER_DEGREE_LATITUDE = 69.0934
METERS_PER_MILE = 1609.344


class Coordinate(NamedTuple):
    latitude: float
    longitude: float


# Generous bounding boxes: (min_lat, max_lat, min_lon, max_lon).
_USA_BOUNDING_BOXES = (
    (24.4, 49.4, -125.0, -66.9),  # contiguous states
    (51.0, 71.6, -180.0, -129.9),  # Alaska
    (18.8, 22.4, -160.6, -154.5),  # Hawaii
)


def haversine_miles(a: Coordinate, b: Coordinate) -> float:
    """Great-circle distance between two points, in miles."""
    lat_a, lat_b = radians(a[0]), radians(b[0])
    half_dlat = (lat_b - lat_a) / 2
    half_dlon = radians(b[1] - a[1]) / 2
    h = sin(half_dlat) ** 2 + cos(lat_a) * cos(lat_b) * sin(half_dlon) ** 2
    return 2 * EARTH_RADIUS_MILES * asin(sqrt(h))


def is_within_usa(point: Coordinate) -> bool:
    """Cheap sanity check that a point lies in (a bounding box around) the USA."""
    return any(
        min_lat <= point.latitude <= max_lat and min_lon <= point.longitude <= max_lon
        for min_lat, max_lat, min_lon, max_lon in _USA_BOUNDING_BOXES
    )


def decode_polyline(encoded: str, precision: int = 5) -> list[Coordinate]:
    """Decode a Google "encoded polyline" string into coordinates."""
    factor = 10**precision
    path: list[Coordinate] = []
    latitude = longitude = 0
    index, length = 0, len(encoded)
    while index < length:
        deltas = []
        for _ in range(2):
            shift = result = 0
            while True:
                chunk = ord(encoded[index]) - 63
                index += 1
                result |= (chunk & 0x1F) << shift
                shift += 5
                if chunk < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        latitude += deltas[0]
        longitude += deltas[1]
        path.append(Coordinate(latitude / factor, longitude / factor))
    return path


def cumulative_miles(path: Sequence[Coordinate]) -> list[float]:
    """Distance travelled from the first point to each point of ``path``."""
    if not path:
        return []
    cumulative = [0.0]
    total = 0.0
    for previous, current in zip(path, path[1:]):
        total += haversine_miles(previous, current)
        cumulative.append(total)
    return cumulative


def sample_path(
    path: Sequence[Coordinate], cumulative: Sequence[float], spacing_miles: float
) -> list[tuple[float, Coordinate]]:
    """Walk ``path`` and emit a ``(mile_marker, point)`` every ``spacing_miles``.

    Points are interpolated inside long segments, and the final point is always included,
    so no stretch of the path is further than ``spacing_miles`` from a sample.
    """
    if not path:
        return []
    samples = [(0.0, path[0])]
    next_mark = spacing_miles
    for i in range(1, len(path)):
        segment_start, segment_end = cumulative[i - 1], cumulative[i]
        if next_mark >= segment_end:
            continue
        (lat_a, lon_a), (lat_b, lon_b) = path[i - 1], path[i]
        segment_length = segment_end - segment_start
        while next_mark < segment_end:
            t = (next_mark - segment_start) / segment_length
            point = Coordinate(lat_a + (lat_b - lat_a) * t, lon_a + (lon_b - lon_a) * t)
            samples.append((next_mark, point))
            next_mark += spacing_miles
    if cumulative[-1] > samples[-1][0]:
        samples.append((cumulative[-1], path[-1]))
    return samples


def thin_path(
    path: Sequence[Coordinate], cumulative: Sequence[float], min_spacing_miles: float
) -> list[Coordinate]:
    """Drop points closer than ``min_spacing_miles`` to the previously kept one."""
    if len(path) <= 2:
        return list(path)
    kept = [path[0]]
    last_kept_mile = 0.0
    for i in range(1, len(path) - 1):
        if cumulative[i] - last_kept_mile >= min_spacing_miles:
            kept.append(path[i])
            last_kept_mile = cumulative[i]
    kept.append(path[-1])
    return kept
