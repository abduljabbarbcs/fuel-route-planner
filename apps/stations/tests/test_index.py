import pytest

from apps.core.geo import Coordinate, haversine_miles
from apps.stations.index import StationIndex

from .factories import make_station


def test_near_returns_stations_within_radius_with_their_distance():
    close = make_station(40.0, -100.0)
    far = make_station(41.0, -100.0)
    index = StationIndex([close, far])
    origin = Coordinate(40.02, -100.0)

    results = list(index.near(origin, radius_miles=5))

    assert [station for station, _ in results] == [close]
    assert results[0][1] == pytest.approx(haversine_miles(origin, close.coordinate))


def test_near_finds_stations_across_grid_cell_boundaries():
    # The two points sit on either side of a whole-degree line.
    station = make_station(39.999, -100.001)
    index = StationIndex([station])

    results = list(index.near(Coordinate(40.001, -99.999), radius_miles=1))

    assert [found for found, _ in results] == [station]


def test_near_covers_the_whole_radius_at_high_latitudes():
    # Longitude degrees shrink towards the poles; the search must widen to match.
    origin = Coordinate(64.8, -147.7)
    station = make_station(64.8, -148.3)  # ~17.7 miles west
    index = StationIndex([station])

    assert list(index.near(origin, radius_miles=17)) == []
    assert [found for found, _ in index.near(origin, radius_miles=19)] == [station]


def test_near_supports_large_radii():
    station = make_station(40.0, -98.0)  # ~106 miles east
    index = StationIndex([station])

    assert [found for found, _ in index.near(Coordinate(40.0, -100.0), radius_miles=110)] == [
        station
    ]


def test_len_counts_indexed_stations():
    assert len(StationIndex([make_station(40, -100), make_station(41, -101)])) == 2
