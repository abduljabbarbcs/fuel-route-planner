import pytest

from apps.core.geo import Coordinate, cumulative_miles, sample_path
from apps.routing.services.corridor import find_stations_along_route
from apps.stations.index import StationIndex
from apps.stations.tests.factories import make_station

# A ~265 mile drive due east along the 40th parallel.
PATH = [Coordinate(40.0, -100.0), Coordinate(40.0, -95.0)]
SAMPLES = sample_path(PATH, cumulative_miles(PATH), spacing_miles=1.0)


def test_returns_stations_near_the_route_with_mile_marker_and_detour():
    station = make_station(40.03, -98.0)  # ~2 miles north of the road, 2 degrees along
    index = StationIndex([station])

    [found] = find_stations_along_route(SAMPLES, index, max_detour_miles=5)

    assert found.station is station
    assert found.mile_marker == pytest.approx(105.9, abs=1.0)
    assert found.detour_miles == pytest.approx(2.07, abs=0.1)


def test_reports_the_point_on_the_route_closest_to_the_station():
    index = StationIndex([make_station(40.03, -98.0)])

    [found] = find_stations_along_route(SAMPLES, index, max_detour_miles=5)

    assert found.route_point.latitude == pytest.approx(40.0)
    assert found.route_point.longitude == pytest.approx(-98.0, abs=0.01)


def test_excludes_stations_further_than_the_allowed_detour():
    index = StationIndex([make_station(40.2, -98.0)])  # ~14 miles off the road

    assert find_stations_along_route(SAMPLES, index, max_detour_miles=5) == []


def test_results_are_ordered_by_mile_marker():
    later = make_station(40.0, -96.0)
    earlier = make_station(40.0, -99.0)
    index = StationIndex([later, earlier])

    found = find_stations_along_route(SAMPLES, index, max_detour_miles=5)

    assert [item.station for item in found] == [earlier, later]
    assert found[0].mile_marker < found[1].mile_marker


def test_each_station_appears_once_even_when_near_many_samples():
    index = StationIndex([make_station(40.0, -98.0)])

    assert len(find_stations_along_route(SAMPLES, index, max_detour_miles=5)) == 1
