
from rest_framework import serializers


class GeocodeRequestSerializer(serializers.Serializer):
    address = serializers.CharField(
        max_length=500,
        trim_whitespace=True,
        allow_blank=False,
    )


class RouteRequestSerializer(serializers.Serializer):
    start = serializers.CharField(
        max_length=500,
        trim_whitespace=True,
        allow_blank=False,
    )

    finish = serializers.CharField(
        max_length=500,
        trim_whitespace=True,
        allow_blank=False,
    )


class OptimizeRouteRequestSerializer(
    RouteRequestSerializer
):
    mpg = serializers.FloatField(
        default=10,
        min_value=10,
        max_value=10,
    )

    max_range_miles = serializers.FloatField(
        default=500,
        min_value=500,
        max_value=500,
    )

    initial_fuel_gallons = serializers.FloatField(
        default=50,
        min_value=0,
        max_value=50,
    )

    corridor_miles = serializers.FloatField(
        default=2,
        min_value=0.1,
        max_value=10,
    )
