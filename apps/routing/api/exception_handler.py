"""One error shape for the whole API: ``{"error": {"code", "message", "details"?}}``."""

from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from apps.core import exceptions

_DOMAIN_ERROR_STATUS = {
    exceptions.InvalidLocationError: status.HTTP_400_BAD_REQUEST,
    exceptions.LocationNotFoundError: status.HTTP_404_NOT_FOUND,
    exceptions.LocationOutsideUSAError: status.HTTP_422_UNPROCESSABLE_ENTITY,
    exceptions.RouteNotFoundError: status.HTTP_422_UNPROCESSABLE_ENTITY,
    exceptions.InfeasibleTripError: status.HTTP_422_UNPROCESSABLE_ENTITY,
    exceptions.UpstreamServiceError: status.HTTP_502_BAD_GATEWAY,
}


def status_for(error: exceptions.DomainError) -> int:
    return _DOMAIN_ERROR_STATUS.get(type(error), status.HTTP_500_INTERNAL_SERVER_ERROR)


def api_exception_handler(exc: Exception, context: dict) -> Response | None:
    if isinstance(exc, exceptions.DomainError):
        return Response(
            {"error": {"code": exc.code, "message": exc.message}}, status=status_for(exc)
        )

    response = drf_exception_handler(exc, context)
    if response is None:
        return None  # unexpected error: let Django produce the 500

    if isinstance(exc, ValidationError):
        error = {
            "code": "invalid_request",
            "message": "The request parameters are invalid.",
            "details": response.data,
        }
    elif isinstance(exc, APIException):
        error = {"code": exc.default_code, "message": str(exc.detail)}
    else:  # Http404 / PermissionDenied converted by DRF
        error = {"code": "error", "message": str(response.data.get("detail", ""))}
    response.data = {"error": error}
    return response
