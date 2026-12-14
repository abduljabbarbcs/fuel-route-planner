"""Cheapest-refuelling optimiser (the classic "gas station problem").

Pure Python with no Django or I/O, so it can be reasoned about and tested in isolation.

The tank is modelled as a queue of fuel "lots" kept in ascending price order. Arriving
at a station we (1) hand back any fuel in the tank that cost more than this station's
price -- it would have been cheaper to buy it here -- and (2) top the tank up at this
station's price. Driving always burns the cheapest lot first, and a gallon only counts
as purchased once it is actually burned. Fuel still in the tank at the destination was
therefore never bought. The result is the minimum-cost plan, in O(n) after sorting.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Sequence
from dataclasses import dataclass

from apps.core.exceptions import InfeasibleTripError

_EPSILON = 1e-9


@dataclass(frozen=True, slots=True)
class FuelOption:
    """A place where fuel can be bought: its position on the route and its price."""

    mile_marker: float
    price: float


@dataclass(frozen=True, slots=True)
class FuelPurchase:
    option_index: int  # position of the station in the ``options`` argument
    gallons: float


def plan_fuel_purchases(
    options: Sequence[FuelOption],
    trip_miles: float,
    *,
    tank_gallons: float,
    mpg: float,
    initial_gallons: float,
) -> list[FuelPurchase]:
    """Return the cheapest set of purchases that completes the trip, in route order.

    Raises ``InfeasibleTripError`` if some stretch cannot be covered on one tank.
    """
    stops = sorted(
        (option.mile_marker, index, option.price)
        for index, option in enumerate(options)
        if 0 <= option.mile_marker <= trip_miles
    )

    # Each lot is [price, gallons, option_index]; the starting fuel is free and unowned.
    lots: deque[list] = deque()
    in_tank = min(max(initial_gallons, 0.0), tank_gallons)
    if in_tank > _EPSILON:
        lots.append([0.0, in_tank, None])
    burned: defaultdict[int, float] = defaultdict(float)
    position = 0.0

    def drive_to(target: float) -> None:
        nonlocal in_tank, position
        needed = (target - position) / mpg
        while needed > _EPSILON:
            if not lots:
                dry_at = target - needed * mpg
                raise InfeasibleTripError(
                    f"No fuel station within range: the tank would run dry at mile {dry_at:.0f} "
                    f"of {trip_miles:.0f}."
                )
            lot = lots[0]
            used = min(lot[1], needed)
            lot[1] -= used
            needed -= used
            in_tank -= used
            if lot[2] is not None:
                burned[lot[2]] += used
            if lot[1] <= _EPSILON:
                lots.popleft()
        position = target

    for mile_marker, index, price in stops:
        drive_to(mile_marker)
        while lots and lots[-1][0] > price:
            in_tank -= lots.pop()[1]
        room = tank_gallons - in_tank
        if room > _EPSILON:
            lots.append([price, room, index])
            in_tank = tank_gallons
    drive_to(trip_miles)

    return [
        FuelPurchase(option_index=index, gallons=burned[index])
        for _, index, _ in stops
        if burned.get(index, 0.0) > _EPSILON
    ]


def consolidate_purchases(
    purchases: Sequence[FuelPurchase],
    options: Sequence[FuelOption],
    trip_miles: float,
    *,
    tank_gallons: float,
    mpg: float,
    initial_gallons: float,
    max_extra_cost_per_stop: float,
) -> list[FuelPurchase]:
    """Trade a little cost for fewer stops.

    The strict optimum happily stops to buy one gallon if that saves a few cents. No
    driver would. This repeatedly removes the stop that is cheapest to remove -- by
    buying its gallons at the previous or the next stop instead -- for as long as that
    costs at most ``max_extra_cost_per_stop`` and the tank neither runs dry nor overflows.
    """
    if max_extra_cost_per_stop <= 0:
        return list(purchases)

    # Each stop is (mile_marker, price, gallons, option_index).
    stops = [
        (
            options[p.option_index].mile_marker,
            options[p.option_index].price,
            p.gallons,
            p.option_index,
        )
        for p in purchases
    ]
    starting_fuel = min(max(initial_gallons, 0.0), tank_gallons)

    def is_feasible(candidate: list[tuple[float, float, float, int]]) -> bool:
        fuel, position = starting_fuel, 0.0
        for mile_marker, _, gallons, _ in candidate:
            fuel -= (mile_marker - position) / mpg
            if fuel < -_EPSILON:
                return False
            fuel += gallons
            if fuel > tank_gallons + _EPSILON:
                return False
            position = mile_marker
        return fuel - (trip_miles - position) / mpg >= -_EPSILON

    while len(stops) > 1:
        best_extra_cost = max_extra_cost_per_stop
        best_plan = None
        for removed, (_, price, gallons, _) in enumerate(stops):
            for receiver in (removed - 1, removed + 1):
                if not 0 <= receiver < len(stops):
                    continue
                extra_cost = gallons * (stops[receiver][1] - price)
                if extra_cost > best_extra_cost or (best_plan and extra_cost == best_extra_cost):
                    continue
                candidate = list(stops)
                mile_marker, receiver_price, receiver_gallons, index = stops[receiver]
                candidate[receiver] = (
                    mile_marker,
                    receiver_price,
                    receiver_gallons + gallons,
                    index,
                )
                del candidate[removed]
                if is_feasible(candidate):
                    best_extra_cost, best_plan = extra_cost, candidate
        if best_plan is None:
            break
        stops = best_plan

    return [FuelPurchase(option_index=index, gallons=gallons) for _, _, gallons, index in stops]
