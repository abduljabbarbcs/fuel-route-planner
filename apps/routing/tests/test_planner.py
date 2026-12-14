from decimal import Decimal

import pytest

from apps.core.exceptions import InfeasibleTripError
from apps.core.geo import Coordinate
from apps.routing.services.planner import RoutePlanner, VehicleProfile
from apps.stations.index import StationIndex
from apps.stations.tests.factories import make_station

from .fakes import FakeResolver, FakeRoutingProvider

START = "40.0,-100.0"
FINISH = "40.0,-85.0"  # ~794 miles due east


def make_planner(stations, provider=None, **vehicle):
    profile = {"range_miles": 500, "mpg": 10, "initial_tank_fraction": 1.0, **vehicle}
    return RoutePlanner(
        resolver=FakeResolver(),
        routing_provider=provider or FakeRoutingProvider(),
        station_index=StationIndex(stations),
        vehicle=VehicleProfile(**profile),
        max_detour_miles=5,
    )


def test_plans_a_single_stop_at_the_cheapest_station_on_the_route():
    pricey = make_station(40.0, -96.0, "3.50")
    cheap = make_station(40.0, -92.0, "3.00")
    off_route = make_station(42.0, -92.0, "1.00")

    plan = make_planner([pricey, cheap, off_route]).plan(START, FINISH)

    assert plan.distance_miles == pytest.approx(794, abs=2)
    [stop] = plan.fuel_stops
    assert stop.station is cheap
    assert stop.mile_marker == pytest.approx(423.5, abs=1.5)
    expected_gallons = (plan.distance_miles - 500) / 10
    assert float(stop.gallons) == pytest.approx(expected_gallons, abs=0.01)
    assert stop.cost == (stop.gallons * Decimal("3.00")).quantize(Decimal("0.01"))
    assert plan.total_fuel_cost == stop.cost
    assert plan.total_gallons == stop.gallons


def test_money_values_are_rounded_to_cents():
    plan = make_planner([make_station(40.0, -92.0, "3.33333333")]).plan(START, FINISH)

    for value in (plan.total_fuel_cost, plan.total_gallons, plan.fuel_stops[0].cost):
        assert value == value.quantize(Decimal("0.01"))


def test_totals_are_the_sum_of_the_stops():
    stations = [
        make_station(40.0, -100.0 + step, f"{3 + step * 0.05:.2f}") for step in range(1, 15)
    ]

    plan = make_planner(stations, initial_tank_fraction=0.2).plan(START, FINISH)

    assert len(plan.fuel_stops) > 1
    assert plan.total_fuel_cost == sum(stop.cost for stop in plan.fuel_stops)
    assert plan.total_gallons == sum(stop.gallons for stop in plan.fuel_stops)
    markers = [stop.mile_marker for stop in plan.fuel_stops]
    assert markers == sorted(markers)


def test_each_stop_knows_where_it_meets_the_route():
    station = make_station(40.04, -92.0, "3.00")  # ~2.8 miles north of the road

    [stop] = make_planner([station]).plan(START, FINISH).fuel_stops

    assert stop.station.coordinate == Coordinate(40.04, -92.0)
    assert stop.route_point.latitude == pytest.approx(40.0)
    assert stop.route_point.longitude == pytest.approx(-92.0, abs=0.01)
    assert stop.detour_miles == pytest.approx(2.76, abs=0.1)


def test_short_trip_needs_no_fuel_stop():
    plan = make_planner([make_station(40.0, -99.0)]).plan(START, "40.0,-98.0")

    assert plan.fuel_stops == []
    assert plan.total_fuel_cost == Decimal("0.00")
    assert plan.total_gallons == Decimal("0.00")


def test_only_the_cheapest_station_at_one_location_is_considered():
    cheap = make_station(40.0, -92.0, "2.90")
    stations = [make_station(40.0, -92.0, "3.10"), cheap, make_station(40.0, -92.0, "3.40")]

    plan = make_planner(stations).plan(START, FINISH)

    assert [stop.station for stop in plan.fuel_stops] == [cheap]


def test_calls_the_routing_provider_exactly_once():
    provider = FakeRoutingProvider()

    make_planner([make_station(40.0, -92.0)], provider=provider).plan(START, FINISH)

    assert provider.calls == [(Coordinate(40.0, -100.0), Coordinate(40.0, -85.0))]


def test_exposes_resolved_endpoints_route_geometry_and_vehicle():
    plan = make_planner([make_station(40.0, -92.0)]).plan(START, FINISH)

    assert plan.start.name == f"Place {START}"
    assert plan.finish.coordinate == Coordinate(40.0, -85.0)
    assert plan.path[0] == Coordinate(40.0, -100.0)
    assert plan.path[-1] == Coordinate(40.0, -85.0)
    assert plan.duration_seconds == pytest.approx(plan.distance_miles * 60)
    assert plan.vehicle.tank_gallons == 50


def test_raises_when_no_station_is_within_range():
    with pytest.raises(InfeasibleTripError):
        make_planner([]).plan(START, FINISH)


def test_drops_stops_that_save_less_than_the_configured_minimum():
    # ~10 gal at A, a fill-up at B (2 cents dearer), a forced top-up at pricey C.
    stations = [
        make_station(40.0, -98.11, "3.00", name="A"),
        make_station(40.0, -91.5, "3.02", name="B"),
        make_station(40.0, -83.0, "4.00", name="C"),
    ]
    finish = "40.0,-81.1"  # ~1000 miles

    def stop_names(min_saving_per_stop):
        planner = RoutePlanner(
            resolver=FakeResolver(),
            routing_provider=FakeRoutingProvider(),
            station_index=StationIndex(stations),
            vehicle=VehicleProfile(range_miles=500, mpg=10, initial_tank_fraction=1.0),
            max_detour_miles=5,
            min_saving_per_stop=min_saving_per_stop,
        )
        return [stop.station.name for stop in planner.plan(START, finish).fuel_stops]

    assert stop_names(0.0) == ["A", "B", "C"]
    assert stop_names(1.0) == ["B", "C"]
