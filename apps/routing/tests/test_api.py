import re
from decimal import Decimal
from unittest import mock

import pytest
import responses
from rest_framework.test import APIClient

from apps.core import exceptions
from apps.core.geo import Coordinate
from apps.routing.services.geocoding import ResolvedLocation
from apps.routing.services.planner import FuelStop, RoutePlan, VehicleProfile
from apps.stations.tests.factories import make_station

PLAN_URL = "/api/v1/route-plan/"
MAP_URL = "/api/v1/route-plan/map/"
PARAMS = {"start": "Chicago, IL", "finish": "Denver, CO"}


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def plan():
    station = make_station(
        41.0, -96.0, "3.19900000", opis_id=42, name="BIG RIG STOP", city="Omaha", state="NE"
    )
    return RoutePlan(
        start=ResolvedLocation("Chicago, IL", "Chicago, IL", Coordinate(41.83755, -87.6818)),
        finish=ResolvedLocation("Denver, CO", "Denver, CO", Coordinate(39.7392, -104.9903)),
        distance_miles=1003.456,
        duration_seconds=54000.0,
        path=[
            Coordinate(41.83755, -87.6818),
            Coordinate(41.0, -96.0),
            Coordinate(39.7392, -104.9903),
        ],
        fuel_stops=[
            FuelStop(
                station=station,
                mile_marker=470.26,
                route_point=Coordinate(40.98765432, -96.01),
                detour_miles=1.234,
                gallons=Decimal("50.35"),
                cost=Decimal("161.07"),
            )
        ],
        total_fuel_cost=Decimal("161.07"),
        total_gallons=Decimal("50.35"),
        vehicle=VehicleProfile(range_miles=500, mpg=10, initial_tank_fraction=1.0),
    )


@pytest.fixture
def get_route_plan(plan):
    with mock.patch("apps.routing.api.views.get_route_plan", return_value=plan) as patched:
        yield patched


class TestRoutePlanEndpoint:
    def test_returns_the_plan_summary(self, client, get_route_plan):
        response = client.get(PLAN_URL, PARAMS)

        assert response.status_code == 200
        body = response.json()
        assert body["start"] == {
            "query": "Chicago, IL",
            "name": "Chicago, IL",
            "latitude": 41.83755,
            "longitude": -87.6818,
        }
        assert body["finish"]["name"] == "Denver, CO"
        assert body["distance_miles"] == 1003.5
        assert body["duration_hours"] == 15.0
        assert body["total_fuel_cost"] == "161.07"
        assert body["total_gallons_purchased"] == "50.35"
        assert body["vehicle"] == {
            "range_miles": 500,
            "miles_per_gallon": 10,
            "tank_gallons": 50.0,
            "initial_tank_fraction": 1.0,
        }
        get_route_plan.assert_called_once_with("Chicago, IL", "Denver, CO")

    def test_returns_each_fuel_stop(self, client, get_route_plan):
        body = client.get(PLAN_URL, PARAMS).json()

        assert body["fuel_stops"] == [
            {
                "order": 1,
                "opis_id": 42,
                "name": "BIG RIG STOP",
                "address": "I-80, EXIT 1",
                "city": "Omaha",
                "state": "NE",
                "latitude": 41.0,
                "longitude": -96.0,
                "route_latitude": 40.98765,
                "route_longitude": -96.01,
                "price_per_gallon": "3.199",
                "mile_marker": 470.3,
                "detour_miles": 1.2,
                "gallons": "50.35",
                "cost": "161.07",
            }
        ]

    def test_returns_the_route_as_geojson(self, client, get_route_plan):
        route = client.get(PLAN_URL, PARAMS).json()["route"]

        assert route["type"] == "FeatureCollection"
        line, *points = [f for f in route["features"] if f["properties"]["kind"] != "station_link"]
        assert line["geometry"] == {
            "type": "LineString",
            "coordinates": [[-87.6818, 41.83755], [-96.0, 41.0], [-104.9903, 39.7392]],
        }
        assert line["properties"] == {"kind": "route"}
        assert [point["properties"]["kind"] for point in points] == ["start", "fuel_stop", "finish"]
        # Fuel stops are drawn where they meet the route, not at the city centre.
        assert points[1]["geometry"] == {"type": "Point", "coordinates": [-96.01, 40.98765]}
        assert points[1]["properties"]["name"] == "BIG RIG STOP"

    def test_route_geojson_links_each_stop_to_its_station(self, client, get_route_plan):
        features = client.get(PLAN_URL, PARAMS).json()["route"]["features"]

        [link] = [f for f in features if f["properties"]["kind"] == "station_link"]
        assert link["geometry"] == {
            "type": "LineString",
            "coordinates": [[-96.01, 40.98765], [-96.0, 41.0]],  # route point -> station
        }
        assert link["properties"] == {
            "kind": "station_link",
            "order": 1,
            "name": "BIG RIG STOP",
            "detour_miles": 1.2,
            "approximate": True,
        }
        assert features[-1] is link  # links come last so markers keep their positions

    def test_links_to_the_interactive_map(self, client, get_route_plan):
        body = client.get(PLAN_URL, PARAMS).json()

        assert body["map_url"] == (
            "http://testserver/api/v1/route-plan/map/?start=Chicago%2C+IL&finish=Denver%2C+CO"
        )

    @pytest.mark.parametrize(
        "params", [{}, {"start": "Chicago, IL"}, {"start": " ", "finish": "x"}]
    )
    def test_missing_parameters_return_400(self, client, get_route_plan, params):
        response = client.get(PLAN_URL, params)

        assert response.status_code == 400
        error = response.json()["error"]
        assert error["code"] == "invalid_request"
        assert error["details"]
        get_route_plan.assert_not_called()

    @pytest.mark.parametrize(
        ("error", "status"),
        [
            (exceptions.InvalidLocationError("bad"), 400),
            (exceptions.LocationNotFoundError("unknown"), 404),
            (exceptions.LocationOutsideUSAError("abroad"), 422),
            (exceptions.RouteNotFoundError("no road"), 422),
            (exceptions.InfeasibleTripError("no fuel"), 422),
            (exceptions.UpstreamServiceError("down"), 502),
        ],
    )
    def test_domain_errors_map_to_http_statuses(self, client, get_route_plan, error, status):
        get_route_plan.side_effect = error

        response = client.get(PLAN_URL, PARAMS)

        assert response.status_code == status
        assert response.json() == {"error": {"code": error.code, "message": error.message}}

    def test_only_get_is_allowed(self, client, get_route_plan):
        response = client.post(PLAN_URL, PARAMS, format="json")

        assert response.status_code == 405
        assert response.json()["error"]["code"] == "method_not_allowed"


class TestRouteMapEndpoint:
    def test_renders_an_interactive_map(self, client, get_route_plan):
        response = client.get(MAP_URL, PARAMS)

        assert response.status_code == 200
        assert response["Content-Type"].startswith("text/html")
        html = response.content.decode()
        assert "leaflet" in html.lower()
        assert "BIG RIG STOP" in html
        assert "$161.07" in html
        assert "station_link" in html

    def test_map_tiles_and_leaflet_come_from_settings(self, client, get_route_plan, settings):
        settings.MAP_TILE_URL = "https://tiles.internal/{z}/{x}/{y}.png"
        settings.MAP_TILE_ATTRIBUTION = "Acme Maps"
        settings.MAP_STATION_MARKER_MIN_ZOOM = 9
        settings.LEAFLET_BASE_URL = "https://cdn.internal/leaflet"
        settings.LEAFLET_JS_INTEGRITY = "sha384-custom-js"

        html = client.get(MAP_URL, PARAMS).content.decode()

        assert "https://tiles.internal/{z}/{x}/{y}.png" in html
        assert "Acme Maps" in html
        assert '"station_marker_min_zoom": 9' in html
        assert 'src="https://cdn.internal/leaflet/leaflet.js"' in html
        assert 'href="https://cdn.internal/leaflet/leaflet.css"' in html
        assert 'integrity="sha384-custom-js"' in html
        assert "openstreetmap.org" not in html
        assert "unpkg.com" not in html

    def test_shows_a_readable_error_page(self, client, get_route_plan):
        get_route_plan.side_effect = exceptions.LocationNotFoundError("Could not find 'Gotham'.")

        response = client.get(MAP_URL, {"start": "Gotham", "finish": "Denver, CO"})

        assert response.status_code == 404
        assert "Could not find" in response.content.decode()

    def test_missing_parameters_return_400(self, client, get_route_plan):
        assert client.get(MAP_URL).status_code == 400


@pytest.mark.django_db
class TestEndToEnd:
    """Real stack with only the outbound HTTP call to the routing API stubbed."""

    osrm_url = "https://osrm.test/route/v1/driving/-100.0,40.0;-85.0,40.0"

    @pytest.fixture(autouse=True)
    def _configure(self, settings):
        # Pin everything the expected numbers depend on, whatever the local .env says.
        settings.OSRM_BASE_URL = "https://osrm.test"
        settings.OSRM_PROFILE = "driving"
        settings.VEHICLE_RANGE_MILES = 500.0
        settings.VEHICLE_MPG = 10.0
        settings.INITIAL_TANK_FRACTION = 1.0
        settings.MAX_STATION_DETOUR_MILES = 5.0
        settings.MIN_SAVING_PER_STOP_USD = 0.0
        settings.ROUTE_SAMPLE_SPACING_MILES = 1.0
        settings.ROUTE_GEOMETRY_SPACING_MILES = 0.25
        make_station(40.0, -96.0, "3.50", name="PRICEY").save()
        make_station(40.0, -92.0, "3.00", name="CHEAP").save()

    def _stub_osrm(self):
        # Encoded polyline for (40,-100) -> (40,-85); 1,277,500 m = 793.8 miles.
        responses.get(
            self.osrm_url,
            json={
                "code": "Ok",
                "routes": [
                    {"distance": 1277500.0, "duration": 43200.0, "geometry": "_ocsF~fjaR?_upzA"}
                ],
            },
        )

    @responses.activate
    def test_plans_a_trip_with_one_call_to_the_routing_api(self, client):
        self._stub_osrm()

        response = client.get(PLAN_URL, {"start": "40.0,-100.0", "finish": "40.0,-85.0"})

        assert response.status_code == 200, response.content
        body = response.json()
        assert body["distance_miles"] == 793.8
        assert [stop["name"] for stop in body["fuel_stops"]] == ["CHEAP"]
        assert body["fuel_stops"][0]["gallons"] == "29.38"
        assert body["total_fuel_cost"] == "88.14"
        assert len(responses.calls) == 1

    @responses.activate
    def test_vehicle_and_routing_settings_drive_the_plan(self, client, settings):
        settings.VEHICLE_RANGE_MILES = 400.0
        settings.VEHICLE_MPG = 8.0
        settings.OSRM_PROFILE = "truck"
        responses.get(
            self.osrm_url.replace("/driving/", "/truck/"),
            json={
                "code": "Ok",
                "routes": [
                    {"distance": 1277500.0, "duration": 43200.0, "geometry": "_ocsF~fjaR?_upzA"}
                ],
            },
        )

        body = client.get(PLAN_URL, {"start": "40.0,-100.0", "finish": "40.0,-85.0"}).json()

        assert body["vehicle"]["range_miles"] == 400.0
        assert body["vehicle"]["miles_per_gallon"] == 8.0
        assert body["vehicle"]["tank_gallons"] == 50.0
        # 400 mile range: the pricey station at mile ~212 is now needed to reach the cheap one.
        assert [stop["name"] for stop in body["fuel_stops"]] == ["PRICEY", "CHEAP"]

    @responses.activate
    def test_repeated_requests_are_served_from_cache(self, client):
        self._stub_osrm()
        params = {"start": "40.0,-100.0", "finish": "40.0,-85.0"}

        first = client.get(PLAN_URL, params)
        second = client.get(PLAN_URL, {"start": " 40.0,-100.0 ", "finish": "40.0,-85.0"})

        assert first.json()["fuel_stops"] == second.json()["fuel_stops"]
        assert len(responses.calls) == 1

    @responses.activate
    def test_upstream_failure_is_reported_as_bad_gateway(self, client):
        responses.get(self.osrm_url, status=503)

        response = client.get(PLAN_URL, {"start": "40.0,-100.0", "finish": "40.0,-85.0"})

        assert response.status_code == 502
        assert response.json()["error"]["code"] == "upstream_unavailable"


class TestSecurityHeaders:
    def test_map_page_is_served_with_a_nonce_based_content_security_policy(
        self, client, get_route_plan
    ):
        response = client.get(MAP_URL, PARAMS)

        policy = response["Content-Security-Policy"]
        nonce = re.search(r"script-src 'nonce-([\w-]+)'", policy)
        assert nonce, policy
        html = response.content.decode()
        assert f'<script nonce="{nonce[1]}">' in html
        assert f'<style nonce="{nonce[1]}">' in html
        assert "default-src 'none'" in policy
        assert "'unsafe-inline'" not in policy

    def test_map_page_nonce_changes_on_every_response(self, client, get_route_plan):
        first = client.get(MAP_URL, PARAMS)["Content-Security-Policy"]
        second = client.get(MAP_URL, PARAMS)["Content-Security-Policy"]

        assert first != second

    def test_third_party_assets_are_pinned_with_subresource_integrity(self, client, get_route_plan):
        html = client.get(MAP_URL, PARAMS).content.decode()

        assert html.count('integrity="sha384-') == 2
        assert html.count('crossorigin="anonymous"') == 2

    def test_map_page_sends_its_origin_as_referrer_to_the_tile_server(self, client, get_route_plan):
        # OpenStreetMap's tile servers refuse requests that carry no Referer header.
        response = client.get(MAP_URL, PARAMS)

        assert response["Referrer-Policy"] == "strict-origin-when-cross-origin"

    def test_api_responses_carry_hardening_headers(self, client, get_route_plan):
        response = client.get(PLAN_URL, PARAMS)

        assert response["X-Content-Type-Options"] == "nosniff"
        assert response["X-Frame-Options"] == "DENY"
        assert "default-src 'none'" in response["Content-Security-Policy"]
