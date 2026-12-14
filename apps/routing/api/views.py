from urllib.parse import urlencode

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import DomainError
from apps.routing.services.route_plans import get_route_plan

from .exception_handler import status_for
from .presenters import present_route_plan
from .serializers import RoutePlanQuerySerializer

MAP_TEMPLATE = "routing/map.html"


def _map_context() -> dict:
    """Everything the map page needs that comes from settings rather than the plan."""
    return {
        "leaflet": {
            "css_url": f"{settings.LEAFLET_BASE_URL}/leaflet.css",
            "css_integrity": settings.LEAFLET_CSS_INTEGRITY,
            "js_url": f"{settings.LEAFLET_BASE_URL}/leaflet.js",
            "js_integrity": settings.LEAFLET_JS_INTEGRITY,
        },
        "map_config": {
            "tile_url": settings.MAP_TILE_URL,
            "tile_attribution": settings.MAP_TILE_ATTRIBUTION,
            "tile_max_zoom": settings.MAP_TILE_MAX_ZOOM,
            "station_marker_min_zoom": settings.MAP_STATION_MARKER_MIN_ZOOM,
        },
    }


class RoutePlanView(APIView):
    """``GET /api/v1/route-plan/?start=<location>&finish=<location>``

    Locations may be ``City, ST``, ``latitude,longitude`` or a free-form US address.
    Returns the route, the cheapest fuel stops along it and the total fuel cost.
    """

    def get(self, request: Request) -> Response:
        query = RoutePlanQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        plan = get_route_plan(query.validated_data["start"], query.validated_data["finish"])
        map_path = f"{reverse('routing:route-plan-map')}?{urlencode(query.validated_data)}"
        return Response(present_route_plan(plan, map_url=request.build_absolute_uri(map_path)))


@require_GET
def route_plan_map(request: HttpRequest) -> HttpResponse:
    """The same plan as ``RoutePlanView``, drawn on an interactive map."""
    query = RoutePlanQuerySerializer(data=request.GET)
    if not query.is_valid():
        message = "Provide both 'start' and 'finish' query parameters."
        return render(request, MAP_TEMPLATE, {"error": message}, status=400)
    try:
        plan = get_route_plan(query.validated_data["start"], query.validated_data["finish"])
    except DomainError as error:
        return render(request, MAP_TEMPLATE, {"error": error.message}, status=status_for(error))
    plan_data = present_route_plan(plan, map_url=request.build_absolute_uri())
    return render(request, MAP_TEMPLATE, {"plan": plan_data, **_map_context()})
