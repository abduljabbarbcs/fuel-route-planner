"""Convert a ``RoutePlan`` into the JSON structure returned by the API."""

from __future__ import annotations

from typing import Any

from apps.core.geo import Coordinate
from apps.routing.services.geocoding import ResolvedLocation
from apps.routing.services.planner import FuelStop, RoutePlan


def present_route_plan(plan: RoutePlan, *, map_url: str) -> dict[str, Any]:
    fuel_stops = [_fuel_stop(order, stop) for order, stop in enumerate(plan.fuel_stops, start=1)]
    return {
        "start": _location(plan.start),
        "finish": _location(plan.finish),
        "distance_miles": round(plan.distance_miles, 1),
        "duration_hours": round(plan.duration_seconds / 3600, 2),
        "total_fuel_cost": str(plan.total_fuel_cost),
        "total_gallons_purchased": str(plan.total_gallons),
        "vehicle": {
            "range_miles": plan.vehicle.range_miles,
            "miles_per_gallon": plan.vehicle.mpg,
            "tank_gallons": plan.vehicle.tank_gallons,
            "initial_tank_fraction": plan.vehicle.initial_tank_fraction,
        },
        "fuel_stops": fuel_stops,
        "map_url": map_url,
        "route": _geojson(plan, fuel_stops),
    }


def _location(location: ResolvedLocation) -> dict[str, Any]:
    return {
        "query": location.query,
        "name": location.name,
        "latitude": location.coordinate.latitude,
        "longitude": location.coordinate.longitude,
    }


def _fuel_stop(order: int, stop: FuelStop) -> dict[str, Any]:
    station = stop.station
    return {
        "order": order,
        "opis_id": station.opis_id,
        "name": station.name,
        "address": station.address,
        "city": station.city,
        "state": station.state,
        "latitude": station.latitude,
        "longitude": station.longitude,
        "route_latitude": round(stop.route_point.latitude, 5),
        "route_longitude": round(stop.route_point.longitude, 5),
        "price_per_gallon": f"{station.retail_price:.3f}",
        "mile_marker": round(stop.mile_marker, 1),
        "detour_miles": round(stop.detour_miles, 1),
        "gallons": str(stop.gallons),
        "cost": str(stop.cost),
    }


def _position(coordinate: Coordinate) -> list[float]:
    # GeoJSON positions are [longitude, latitude].
    return [round(coordinate[1], 5), round(coordinate[0], 5)]


def _point(coordinate: Coordinate, properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": _position(coordinate)},
        "properties": properties,
    }


def _geojson(plan: RoutePlan, fuel_stops: list[dict[str, Any]]) -> dict[str, Any]:
    """The route line plus start, fuel stop and finish markers -- drop it on any map.

    Stations are only known to city level, so each stop is drawn where the route passes
    closest to it (truck stops sit at highway exits). A "station_link" line then joins
    that point to the station's approximate position, showing where to leave the route.
    """
    stop_points = [
        _point(stop.route_point, {"kind": "fuel_stop", **presented})
        for stop, presented in zip(plan.fuel_stops, fuel_stops)
    ]
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {
                    "type": "LineString",
                    "coordinates": [_position(point) for point in plan.path],
                },
                "properties": {"kind": "route"},
            },
            _point(plan.start.coordinate, {"kind": "start", "name": plan.start.name}),
            *stop_points,
            _point(plan.finish.coordinate, {"kind": "finish", "name": plan.finish.name}),
            *(
                _station_link(stop, presented)
                for stop, presented in zip(plan.fuel_stops, fuel_stops)
            ),
        ],
    }


def _station_link(stop: FuelStop, presented: dict[str, Any]) -> dict[str, Any]:
    """Straight connector from the route to the station; not a road route."""
    return {
        "type": "Feature",
        "geometry": {
            "type": "LineString",
            "coordinates": [_position(stop.route_point), _position(stop.station.coordinate)],
        },
        "properties": {
            "kind": "station_link",
            "order": presented["order"],
            "name": presented["name"],
            "detour_miles": presented["detour_miles"],
            "approximate": True,
        },
    }
