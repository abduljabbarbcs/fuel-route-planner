"""Orchestrates a route plan: resolve the endpoints, fetch the route, pick fuel stops."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Protocol

from apps.core.geo import Coordinate, cumulative_miles, sample_path, thin_path
from apps.stations.index import StationIndex
from apps.stations.models import FuelStation

from .corridor import RouteStation, find_stations_along_route
from .geocoding import ResolvedLocation
from .optimizer import FuelOption, consolidate_purchases, plan_fuel_purchases
from .providers import Route, RoutingProvider
_CENT = Decimal("0.01")


class Resolver(Protocol):
    def resolve(self, query: str) -> ResolvedLocation: ...


@dataclass(frozen=True)
class VehicleProfile:
    range_miles: float
    mpg: float
    initial_tank_fraction: float  # 1.0 = sets off with a full tank

    @property
    def tank_gallons(self) -> float:
        return self.range_miles / self.mpg


@dataclass(frozen=True)
class FuelStop:
    station: FuelStation
    mile_marker: float
    route_point: Coordinate  # where the stop meets the route; the station is nearby
    detour_miles: float
    gallons: Decimal
    cost: Decimal


@dataclass(frozen=True)
class RoutePlan:
    start: ResolvedLocation
    finish: ResolvedLocation
    distance_miles: float
    duration_seconds: float
    path: list[Coordinate]
    fuel_stops: list[FuelStop]
    total_fuel_cost: Decimal
    total_gallons: Decimal
    vehicle: VehicleProfile


class RoutePlanner:
    def __init__(
        self,
        *,
        resolver: Resolver,
        routing_provider: RoutingProvider,
        station_index: StationIndex,
        vehicle: VehicleProfile,
        max_detour_miles: float,
        min_saving_per_stop: float = 0.0,
        sample_spacing_miles: float = 1.0,
        geometry_spacing_miles: float = 0.25,
    ):
        self._resolver = resolver
        self._routing_provider = routing_provider
        self._station_index = station_index
        self._vehicle = vehicle
        self._max_detour_miles = max_detour_miles
        self._min_saving_per_stop = min_saving_per_stop
        self._sample_spacing_miles = sample_spacing_miles
        self._geometry_spacing_miles = geometry_spacing_miles

    def plan(self, start_query: str, finish_query: str) -> RoutePlan:
        start = self._resolver.resolve(start_query)
        finish = self._resolver.resolve(finish_query)
        route = self._routing_provider.route(start.coordinate, finish.coordinate)

        mile_markers = _mile_markers(route)
        samples = sample_path(route.path, mile_markers, self._sample_spacing_miles)
        candidates = _cheapest_per_location(
            find_stations_along_route(samples, self._station_index, self._max_detour_miles)
        )
        options = [FuelOption(c.mile_marker, float(c.station.retail_price)) for c in candidates]
        tank = {
            "tank_gallons": self._vehicle.tank_gallons,
            "mpg": self._vehicle.mpg,
            "initial_gallons": self._vehicle.tank_gallons * self._vehicle.initial_tank_fraction,
        }
        purchases = consolidate_purchases(
            plan_fuel_purchases(options, route.distance_miles, **tank),
            options,
            route.distance_miles,
            max_extra_cost_per_stop=self._min_saving_per_stop,
            **tank,
        )

        fuel_stops = [
            stop
            for purchase in purchases
            if (stop := _fuel_stop(candidates[purchase.option_index], purchase.gallons)) is not None
        ]
        return RoutePlan(
            start=start,
            finish=finish,
            distance_miles=route.distance_miles,
            duration_seconds=route.duration_seconds,
            path=thin_path(route.path, mile_markers, self._geometry_spacing_miles),
            fuel_stops=fuel_stops,
            total_fuel_cost=sum((stop.cost for stop in fuel_stops), Decimal("0.00")),
            total_gallons=sum((stop.gallons for stop in fuel_stops), Decimal("0.00")),
            vehicle=self._vehicle,
        )


def _mile_markers(route: Route) -> list[float]:
    """Distance along the route at each geometry point, scaled to the official road distance."""
    markers = cumulative_miles(route.path)
    if markers and markers[-1] > 0:
        scale = route.distance_miles / markers[-1]
        markers = [marker * scale for marker in markers]
    return markers


def _cheapest_per_location(candidates: list[RouteStation]) -> list[RouteStation]:
    """Stations are geocoded by city, so several can share a point; only the cheapest matters."""
    cheapest: dict[Coordinate, RouteStation] = {}
    for candidate in candidates:
        key = candidate.station.coordinate
        current = cheapest.get(key)
        if current is None or candidate.station.retail_price < current.station.retail_price:
            cheapest[key] = candidate
    return sorted(cheapest.values(), key=lambda item: item.mile_marker)


def _fuel_stop(candidate: RouteStation, gallons: float) -> FuelStop | None:
    rounded_gallons = Decimal(str(gallons)).quantize(_CENT, rounding=ROUND_HALF_UP)
    if rounded_gallons <= 0:
        return None
    cost = (rounded_gallons * candidate.station.retail_price).quantize(
        _CENT, rounding=ROUND_HALF_UP
    )
    return FuelStop(
        station=candidate.station,
        mile_marker=candidate.mile_marker,
        route_point=candidate.route_point,
        detour_miles=candidate.detour_miles,
        gallons=rounded_gallons,
        cost=cost,
    )
