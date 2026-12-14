"""In-memory spatial index over the fuel stations.

The whole data set is a few thousand rows, so it is held in memory in a fixed grid.
A radius query then only inspects the handful of grid cells around the query point,
which keeps "find stations near this route" independent of the table size.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator
from functools import lru_cache
from math import ceil, cos, floor, radians

from apps.core.geo import MILES_PER_DEGREE_LATITUDE, Coordinate, haversine_miles

from .models import FuelStation


class StationIndex:
    def __init__(self, stations: Iterable[FuelStation], cell_degrees: float = 0.25):
        self._cell_degrees = cell_degrees
        self._cells: dict[tuple[int, int], list[tuple[FuelStation, Coordinate]]] = defaultdict(list)
        self._count = 0
        for station in stations:
            coordinate = station.coordinate
            self._cells[self._cell_of(coordinate)].append((station, coordinate))
            self._count += 1

    def __len__(self) -> int:
        return self._count

    def _cell_of(self, point: Coordinate) -> tuple[int, int]:
        return floor(point[0] / self._cell_degrees), floor(point[1] / self._cell_degrees)

    def near(self, point: Coordinate, radius_miles: float) -> Iterator[tuple[FuelStation, float]]:
        """Yield ``(station, distance_miles)`` for stations within ``radius_miles``."""
        cell_miles = MILES_PER_DEGREE_LATITUDE * self._cell_degrees
        row_reach = ceil(radius_miles / cell_miles)
        # A degree of longitude shrinks with latitude; size the search for the
        # poleward edge of the circle so it is always fully covered.
        poleward_latitude = min(abs(point[0]) + radius_miles / MILES_PER_DEGREE_LATITUDE, 89.0)
        column_reach = ceil(radius_miles / (cell_miles * cos(radians(poleward_latitude))))

        row, column = self._cell_of(point)
        cells = self._cells
        for r in range(row - row_reach, row + row_reach + 1):
            for c in range(column - column_reach, column + column_reach + 1):
                for station, coordinate in cells.get((r, c), ()):
                    distance = haversine_miles(point, coordinate)
                    if distance <= radius_miles:
                        yield station, distance


@lru_cache(maxsize=1)
def get_station_index() -> StationIndex:
    """Process-wide index, built from the database on first use."""
    return StationIndex(FuelStation.objects.all())
