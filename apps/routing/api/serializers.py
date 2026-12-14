from rest_framework import serializers


class RoutePlanQuerySerializer(serializers.Serializer):
    """Query parameters accepted by the route plan endpoints."""

    start = serializers.CharField(max_length=200)
    finish = serializers.CharField(max_length=200)
