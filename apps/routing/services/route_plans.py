"""Application entry point used by the API: build the planner from settings and cache results."""

from __future__ import annotations

import hashlib
import logging
import time

import requests
from django.conf import settings
from django.core.cache import cache

from apps.core.gazetteer import get_gazetteer
from apps.stations.index import get_station_index

from .geocoding import LocationResolver, NominatimGeocoder
from .planner import RoutePlan, RoutePlanner, VehicleProfile
from .providers import OsrmRoutingProvider

logger = logging.getLogger(__name__)

# One pooled session so repeated calls reuse the TCP/TLS connection to the routing API.
_http = requests.Session()


def build_route_planner() -> RoutePlanner:
    timeout = settings.EXTERNAL_API_TIMEOUT_SECONDS
    fallback = None
    if settings.GEOCODER_FALLBACK_ENABLED:
        fallback = NominatimGeocoder(
            base_url=settings.NOMINATIM_BASE_URL,
            user_agent=settings.EXTERNAL_API_USER_AGENT,
            timeout=timeout,
            country_codes=settings.GEOCODER_COUNTRY_CODES,
            session=_http,
        )
    return RoutePlanner(
        resolver=LocationResolver(get_gazetteer(), fallback),
        routing_provider=OsrmRoutingProvider(
            settings.OSRM_BASE_URL,
            timeout,
            profile=settings.OSRM_PROFILE,
            user_agent=settings.EXTERNAL_API_USER_AGENT,
            session=_http,
        ),
        station_index=get_station_index(),
        vehicle=VehicleProfile(
            range_miles=settings.VEHICLE_RANGE_MILES,
            mpg=settings.VEHICLE_MPG,
            initial_tank_fraction=settings.INITIAL_TANK_FRACTION,
        ),
        max_detour_miles=settings.MAX_STATION_DETOUR_MILES,
        min_saving_per_stop=settings.MIN_SAVING_PER_STOP_USD,
        sample_spacing_miles=settings.ROUTE_SAMPLE_SPACING_MILES,
        geometry_spacing_miles=settings.ROUTE_GEOMETRY_SPACING_MILES,
    )


def _cache_key(start: str, finish: str) -> str:
    normalized = "|".join(" ".join(value.lower().split()) for value in (start, finish))
    return "route-plan:" + hashlib.sha256(normalized.encode()).hexdigest()


def get_route_plan(start: str, finish: str) -> RoutePlan:
    """Plan the trip, reusing a cached plan for a repeated start/finish pair."""
    key = _cache_key(start, finish)
    plan = cache.get(key)
    if plan is None:
        started = time.perf_counter()
        plan = build_route_planner().plan(start, finish)
        logger.info(
            "Planned %.0f mile route with %d fuel stops in %.0f ms",
            plan.distance_miles,
            len(plan.fuel_stops),
            (time.perf_counter() - started) * 1000,
        )
        cache.set(key, plan, settings.ROUTE_PLAN_CACHE_SECONDS)
    return plan
