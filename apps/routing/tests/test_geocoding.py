import pytest
import requests
import responses

from apps.core.exceptions import (
    InvalidLocationError,
    LocationNotFoundError,
    LocationOutsideUSAError,
    UpstreamServiceError,
)
from apps.core.gazetteer import Gazetteer
from apps.core.geo import Coordinate
from apps.routing.services.geocoding import LocationResolver, NominatimGeocoder

CHICAGO = Coordinate(41.83755, -87.6818)


class StubGeocoder:
    def __init__(self, result=None):
        self.result = result
        self.queries = []

    def geocode(self, query):
        self.queries.append(query)
        return self.result


@pytest.fixture
def gazetteer(tmp_path):
    path = tmp_path / "places.csv"
    path.write_text(
        "name,state,latitude,longitude\nChicago,IL,41.83755,-87.68180\n", encoding="utf-8"
    )
    return Gazetteer.from_csv(path)


class TestLocationResolver:
    @pytest.mark.parametrize(
        "query",
        ["Chicago, IL", "chicago,il", "  Chicago ,  IL  ", "Chicago, Illinois", "Chicago, IL, USA"],
    )
    def test_resolves_city_and_state_offline(self, gazetteer, query):
        fallback = StubGeocoder()

        location = LocationResolver(gazetteer, fallback).resolve(query)

        assert location.coordinate == CHICAGO
        assert location.name == "Chicago, IL"
        assert location.query == query
        assert fallback.queries == []

    @pytest.mark.parametrize("query", ["41.5,-87.5", " 41.5 , -87.5 ", "41.5, -87.5"])
    def test_resolves_raw_coordinates_offline(self, gazetteer, query):
        location = LocationResolver(gazetteer).resolve(query)

        assert location.coordinate == Coordinate(41.5, -87.5)
        assert location.name == "41.50000, -87.50000"

    def test_rejects_coordinates_outside_the_usa(self, gazetteer):
        with pytest.raises(LocationOutsideUSAError):
            LocationResolver(gazetteer).resolve("51.5074,-0.1278")

    def test_rejects_impossible_coordinates(self, gazetteer):
        with pytest.raises(InvalidLocationError):
            LocationResolver(gazetteer).resolve("141.5,-87.5")

    @pytest.mark.parametrize("query", ["", "   "])
    def test_rejects_blank_input(self, gazetteer, query):
        with pytest.raises(InvalidLocationError):
            LocationResolver(gazetteer).resolve(query)

    def test_uses_the_fallback_geocoder_for_free_form_addresses(self, gazetteer):
        fallback = StubGeocoder((Coordinate(38.8977, -77.0365), "White House, Washington, DC"))

        location = LocationResolver(gazetteer, fallback).resolve("1600 Pennsylvania Ave")

        assert location.coordinate == Coordinate(38.8977, -77.0365)
        assert location.name == "White House, Washington, DC"
        assert fallback.queries == ["1600 Pennsylvania Ave"]

    def test_uses_the_fallback_for_cities_missing_from_the_gazetteer(self, gazetteer):
        fallback = StubGeocoder((Coordinate(30.2672, -97.7431), "Austin, Texas"))

        assert LocationResolver(gazetteer, fallback).resolve("Austin, TX").name == "Austin, Texas"

    def test_rejects_fallback_results_outside_the_usa(self, gazetteer):
        fallback = StubGeocoder((Coordinate(48.8566, 2.3522), "Paris, France"))

        with pytest.raises(LocationOutsideUSAError):
            LocationResolver(gazetteer, fallback).resolve("Paris")

    def test_raises_not_found_when_nothing_matches(self, gazetteer):
        with pytest.raises(LocationNotFoundError, match="Gotham"):
            LocationResolver(gazetteer, StubGeocoder(None)).resolve("Gotham")

    def test_raises_not_found_without_a_fallback(self, gazetteer):
        with pytest.raises(LocationNotFoundError):
            LocationResolver(gazetteer).resolve("Austin, TX")


class TestNominatimGeocoder:
    url = "https://nominatim.test/search"

    @pytest.fixture
    def geocoder(self):
        return NominatimGeocoder(
            base_url="https://nominatim.test", user_agent="test-agent", timeout=3
        )

    @responses.activate
    def test_returns_first_match(self, geocoder):
        responses.get(
            self.url, json=[{"lat": "38.8977", "lon": "-77.0365", "display_name": "White House"}]
        )

        assert geocoder.geocode("White House") == (Coordinate(38.8977, -77.0365), "White House")
        request = responses.calls[0].request
        assert request.params == {
            "q": "White House",
            "format": "jsonv2",
            "limit": "1",
            "countrycodes": "us",
        }
        assert request.headers["User-Agent"] == "test-agent"

    @responses.activate
    def test_returns_none_when_there_is_no_match(self, geocoder):
        responses.get(self.url, json=[])

        assert geocoder.geocode("Gotham") is None

    @responses.activate
    def test_http_errors_raise_upstream_error(self, geocoder):
        responses.get(self.url, status=503)

        with pytest.raises(UpstreamServiceError):
            geocoder.geocode("anything")

    @responses.activate
    def test_network_failures_raise_upstream_error(self, geocoder):
        responses.get(self.url, body=requests.Timeout())

        with pytest.raises(UpstreamServiceError):
            geocoder.geocode("anything")

    @responses.activate
    def test_country_filter_is_configurable(self):
        responses.get(self.url, json=[])
        geocoder = NominatimGeocoder(
            base_url="https://nominatim.test", user_agent="t", timeout=3, country_codes="us,pr"
        )

        geocoder.geocode("San Juan")

        assert responses.calls[0].request.params["countrycodes"] == "us,pr"
