from apps.core.geo import Coordinate, cumulative_miles
from apps.routing.services.geocoding import ResolvedLocation
from apps.routing.services.providers import Route


class FakeResolver:
    """Resolves "lat,lon" strings without touching the gazetteer or network."""

    def resolve(self, query: str) -> ResolvedLocation:
        latitude, longitude = (float(part) for part in query.split(","))
        return ResolvedLocation(
            query=query, name=f"Place {query}", coordinate=Coordinate(latitude, longitude)
        )


class FakeRoutingProvider:
    """Returns a straight line between the two points and records every call."""

    def __init__(self, error: Exception | None = None):
        self.calls: list[tuple[Coordinate, Coordinate]] = []
        self.error = error

    def route(self, start: Coordinate, finish: Coordinate) -> Route:
        self.calls.append((start, finish))
        if self.error:
            raise self.error
        path = [start, finish]
        distance = cumulative_miles(path)[-1]
        return Route(distance_miles=distance, duration_seconds=distance * 60, path=path)
