import pytest
import requests
import responses

from apps.core.exceptions import RouteNotFoundError, UpstreamServiceError
from apps.core.geo import Coordinate
from apps.routing.services.providers import OsrmRoutingProvider

BASE_URL = "https://osrm.test"
START = Coordinate(38.5, -120.2)
FINISH = Coordinate(43.252, -126.453)
ROUTE_URL = f"{BASE_URL}/route/v1/driving/-120.2,38.5;-126.453,43.252"


@pytest.fixture
def provider():
    return OsrmRoutingProvider(base_url=BASE_URL + "/", timeout=3)


@responses.activate
def test_route_parses_distance_duration_and_geometry(provider):
    responses.get(
        ROUTE_URL,
        json={
            "code": "Ok",
            "routes": [
                {
                    "distance": 160934.4,
                    "duration": 7200.0,
                    "geometry": "_p~iF~ps|U_ulLnnqC_mqNvxq`@",
                }
            ],
        },
    )

    route = provider.route(START, FINISH)

    assert route.distance_miles == pytest.approx(100.0)
    assert route.duration_seconds == 7200.0
    assert route.path == [START, Coordinate(40.7, -120.95), FINISH]


@responses.activate
def test_route_requests_full_geometry_without_turn_by_turn_steps(provider):
    responses.get(
        ROUTE_URL, json={"code": "Ok", "routes": [{"distance": 1, "duration": 1, "geometry": ""}]}
    )

    provider.route(START, FINISH)

    params = responses.calls[0].request.params
    assert params == {
        "overview": "full",
        "geometries": "polyline",
        "steps": "false",
        "alternatives": "false",
    }


@responses.activate
def test_no_route_response_raises_route_not_found(provider):
    responses.get(ROUTE_URL, json={"code": "NoRoute", "message": "Impossible route"}, status=400)

    with pytest.raises(RouteNotFoundError):
        provider.route(START, FINISH)


@responses.activate
@pytest.mark.parametrize("status", [429, 500, 503])
def test_http_errors_raise_upstream_error(provider, status):
    responses.get(ROUTE_URL, body="nope", status=status)

    with pytest.raises(UpstreamServiceError):
        provider.route(START, FINISH)


@responses.activate
def test_network_failures_raise_upstream_error(provider):
    responses.get(ROUTE_URL, body=requests.ConnectionError("boom"))

    with pytest.raises(UpstreamServiceError):
        provider.route(START, FINISH)


@responses.activate
def test_malformed_payload_raises_upstream_error(provider):
    responses.get(ROUTE_URL, json={"code": "Ok", "routes": [{"distance": "far"}]})

    with pytest.raises(UpstreamServiceError):
        provider.route(START, FINISH)


@responses.activate
def test_upstream_failures_are_logged(provider, caplog):
    responses.get(ROUTE_URL, body="nope", status=503)

    with caplog.at_level("WARNING", logger="apps.routing"), pytest.raises(UpstreamServiceError):
        provider.route(START, FINISH)

    assert "503" in caplog.text


@responses.activate
def test_routing_profile_is_configurable():
    url = f"{BASE_URL}/route/v1/truck/-120.2,38.5;-126.453,43.252"
    responses.get(
        url, json={"code": "Ok", "routes": [{"distance": 1, "duration": 1, "geometry": ""}]}
    )

    OsrmRoutingProvider(base_url=BASE_URL, timeout=3, profile="truck").route(START, FINISH)

    assert len(responses.calls) == 1
