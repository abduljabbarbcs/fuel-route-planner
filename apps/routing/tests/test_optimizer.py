import random

import pytest

from apps.core.exceptions import InfeasibleTripError
from apps.routing.services.optimizer import (
    FuelOption,
    FuelPurchase,
    consolidate_purchases,
    plan_fuel_purchases,
)

TANK = 50.0  # gallons -> 500 mile range at 10 mpg
MPG = 10.0


def plan(options, trip_miles, initial_gallons=TANK):
    return plan_fuel_purchases(
        options, trip_miles, tank_gallons=TANK, mpg=MPG, initial_gallons=initial_gallons
    )


def assert_purchases(actual, expected):
    assert [p.option_index for p in actual] == [index for index, _ in expected]
    assert [p.gallons for p in actual] == pytest.approx([gallons for _, gallons in expected])


def test_no_purchase_needed_when_the_trip_fits_in_the_starting_tank():
    assert plan([FuelOption(100, 3.0)], trip_miles=300) == []


def test_trip_exactly_at_full_range_needs_no_purchase():
    assert plan([], trip_miles=500) == []


def test_buys_only_the_shortfall_at_the_cheapest_reachable_station():
    options = [FuelOption(200, 3.0), FuelOption(400, 2.0)]

    assert_purchases(plan(options, trip_miles=800), [(1, 30.0)])


def test_buys_just_enough_at_an_expensive_station_to_reach_a_cheaper_one():
    options = [FuelOption(450, 4.0), FuelOption(600, 2.0)]

    assert_purchases(plan(options, trip_miles=1000), [(0, 10.0), (1, 40.0)])


def test_fills_up_at_a_cheap_station_before_an_expensive_stretch():
    options = [FuelOption(400, 2.0), FuelOption(800, 4.0)]

    assert_purchases(plan(options, trip_miles=1000), [(0, 40.0), (1, 10.0)])


def test_purchases_are_returned_in_route_order_regardless_of_input_order():
    options = [FuelOption(600, 2.0), FuelOption(450, 4.0)]

    assert_purchases(plan(options, trip_miles=1000), [(1, 10.0), (0, 40.0)])


def test_ignores_stations_beyond_the_destination():
    options = [FuelOption(400, 3.0), FuelOption(900, 0.5)]

    assert_purchases(plan(options, trip_miles=600), [(0, 10.0)])


def test_starting_empty_requires_buying_at_the_origin():
    assert_purchases(plan([FuelOption(0, 3.0)], trip_miles=300, initial_gallons=0), [(0, 30.0)])


def test_never_holds_more_than_a_full_tank():
    options = [FuelOption(0, 1.0), FuelOption(500, 5.0)]

    purchases = plan(options, trip_miles=900, initial_gallons=0)

    assert_purchases(purchases, [(0, 50.0), (1, 40.0)])


def test_initial_fuel_is_capped_at_tank_capacity():
    assert plan([], trip_miles=500, initial_gallons=80) == []
    with pytest.raises(InfeasibleTripError):
        plan([], trip_miles=501, initial_gallons=80)


def test_raises_when_the_gap_between_stations_exceeds_the_range():
    with pytest.raises(InfeasibleTripError, match="mile 600"):
        plan([FuelOption(100, 3.0)], trip_miles=1200)


def test_raises_when_the_first_station_is_out_of_reach():
    with pytest.raises(InfeasibleTripError):
        plan([FuelOption(200, 3.0)], trip_miles=400, initial_gallons=10)


def test_returns_fuel_purchase_value_objects():
    assert plan([FuelOption(400, 2.0)], trip_miles=600) == [FuelPurchase(0, pytest.approx(10.0))]


def _reference_cost(stations, trip_miles):
    """Textbook greedy for the gas-station problem, starting empty at a station at mile 0.

    At each station: if a cheaper one is within range, buy just enough to reach it;
    otherwise fill the tank and drive to the next station.
    """
    points = [*stations, (trip_miles, 0.0)]
    fuel = cost = 0.0
    current = 0
    while current < len(points) - 1:
        position, price = points[current]
        cheaper = next(
            (
                index
                for index in range(current + 1, len(points))
                if points[index][0] - position <= TANK * MPG + 1e-9 and points[index][1] < price
            ),
            None,
        )
        if cheaper is not None:
            needed = (points[cheaper][0] - position) / MPG
            bought = max(0.0, needed - fuel)
            cost += bought * price
            fuel += bought - needed
            current = cheaper
        else:
            cost += (TANK - fuel) * price
            fuel = TANK - (points[current + 1][0] - position) / MPG
            current += 1
    return cost


@pytest.mark.parametrize("seed", range(40))
def test_total_cost_matches_the_textbook_optimum_on_random_routes(seed):
    rng = random.Random(seed)
    stations = [(0.0, round(rng.uniform(2.5, 5.0), 3))]
    while stations[-1][0] < 3000:
        stations.append((stations[-1][0] + rng.uniform(5, 450), round(rng.uniform(2.5, 5.0), 3)))
    trip_miles = stations.pop()[0]
    options = [FuelOption(mile, price) for mile, price in stations]

    purchases = plan(options, trip_miles, initial_gallons=0)

    cost = sum(p.gallons * options[p.option_index].price for p in purchases)
    assert cost == pytest.approx(_reference_cost(stations, trip_miles))
    assert sum(p.gallons for p in purchases) == pytest.approx(trip_miles / MPG)


class TestConsolidatePurchases:
    """Dropping stops that save less than they are worth."""

    @staticmethod
    def consolidate(options, trip_miles, max_extra_cost_per_stop, initial_gallons=TANK):
        kwargs = {"tank_gallons": TANK, "mpg": MPG, "initial_gallons": initial_gallons}
        optimal = plan_fuel_purchases(options, trip_miles, **kwargs)
        merged = consolidate_purchases(
            optimal,
            options,
            trip_miles,
            max_extra_cost_per_stop=max_extra_cost_per_stop,
            **kwargs,
        )
        return optimal, merged

    def test_merges_a_small_purchase_into_the_previous_stop(self):
        # Optimal: 25 gal at mile 200, 2 gal at mile 500 just to reach the cheaper mile 520.
        options = [FuelOption(200, 3.10), FuelOption(500, 3.05), FuelOption(520, 3.00)]

        optimal, merged = self.consolidate(options, 1000, 1.00, initial_gallons=25)

        assert_purchases(optimal, [(0, 25.0), (1, 2.0), (2, 48.0)])
        assert_purchases(merged, [(0, 27.0), (2, 48.0)])

    def test_merges_a_purchase_into_the_next_stop_when_the_previous_one_cannot_take_it(self):
        options = [FuelOption(100, 3.00), FuelOption(450, 3.02), FuelOption(900, 4.00)]

        optimal, merged = self.consolidate(options, 1000, 1.00)

        assert_purchases(optimal, [(0, 10.0), (1, 35.0), (2, 5.0)])
        assert_purchases(merged, [(1, 45.0), (2, 5.0)])

    def test_keeps_a_stop_when_dropping_it_would_cost_more_than_the_threshold(self):
        options = [FuelOption(100, 3.00), FuelOption(450, 3.02), FuelOption(900, 4.00)]

        optimal, merged = self.consolidate(options, 1000, 0.10)

        assert merged == optimal

    def test_keeps_a_small_stop_that_is_needed_to_reach_the_next_station(self):
        options = [FuelOption(495, 3.00), FuelOption(520, 2.90)]

        optimal, merged = self.consolidate(options, 900, 1.00)

        assert_purchases(optimal, [(0, 2.0), (1, 38.0)])
        assert merged == optimal

    def test_zero_threshold_leaves_the_optimal_plan_untouched(self):
        options = [FuelOption(200, 3.10), FuelOption(500, 3.05), FuelOption(520, 3.00)]

        optimal, merged = self.consolidate(options, 1000, 0.0, initial_gallons=25)

        assert merged == optimal

    @pytest.mark.parametrize("seed", range(25))
    def test_consolidated_plans_stay_feasible_and_within_the_cost_budget(self, seed):
        rng = random.Random(seed)
        miles = sorted(rng.uniform(0, 3000) for _ in range(120))
        options = [FuelOption(mile, round(rng.uniform(2.8, 3.6), 3)) for mile in miles]

        optimal, merged = self.consolidate(options, 3000, 2.00)

        def cost(purchases):
            return sum(p.gallons * options[p.option_index].price for p in purchases)

        removed = len(optimal) - len(merged)
        assert removed >= 0
        assert cost(optimal) - 1e-6 <= cost(merged) <= cost(optimal) + 2.00 * removed + 1e-6
        assert sum(p.gallons for p in merged) == pytest.approx(sum(p.gallons for p in optimal))
        # Replay the trip: the tank must never run dry or overflow.
        fuel, position = TANK, 0.0
        for purchase in merged:
            mile = options[purchase.option_index].mile_marker
            fuel -= (mile - position) / MPG
            assert fuel >= -1e-6
            fuel += purchase.gallons
            assert fuel <= TANK + 1e-6
            position = mile
        assert fuel - (3000 - position) / MPG >= -1e-6
