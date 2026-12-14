"""Domain errors. They carry no HTTP knowledge; the API layer maps them to statuses."""


class DomainError(Exception):
    code = "error"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class InvalidLocationError(DomainError):
    code = "invalid_location"


class LocationNotFoundError(DomainError):
    code = "location_not_found"


class LocationOutsideUSAError(DomainError):
    code = "location_outside_usa"


class RouteNotFoundError(DomainError):
    code = "route_not_found"


class InfeasibleTripError(DomainError):
    code = "no_feasible_fuel_plan"


class UpstreamServiceError(DomainError):
    code = "upstream_unavailable"
