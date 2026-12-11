
from math import isfinite
from rest_framework import serializers


VEHICLE_MPG = 10
VEHICLE_MAX_RANGE = 500
VEHICLE_TANK_CAPACITY = VEHICLE_MAX_RANGE / VEHICLE_MPG

class AddressField(serializers.CharField):
    """Normalize addresses before geocoding."""

    def __init__(self, **kwargs):
        kwargs.setdefault("max_length", 500)
        kwargs.setdefault("trim_whitespace", True)
        kwargs.setdefault("allow_blank", False)

        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if not isinstance(data, str):
            raise serializers.ValidationError(
                "Address must be a string."
            )

        address = super().to_internal_value(data)
        return " ".join(address.split())

class FiniteFloatField(serializers.FloatField):
    """Reject non-finite numerical values."""

    def to_internal_value(self, data):
        if isinstance(data, bool):
            raise serializers.ValidationError(
                "A numeric value is required."
            )

        value = super().to_internal_value(data)

        if not isfinite(value):
            raise serializers.ValidationError(
                "Value must be a finite number."
            )

        return value
    

class GeocodeRequestSerializer(serializers.Serializer):
    address = AddressField()


class RouteRequestSerializer(serializers.Serializer):
    start = AddressField()

    finish = AddressField()


class OptimizeRouteRequestSerializer(RouteRequestSerializer):
    mpg = FiniteFloatField(
        default=10,
        min_value=10,
        max_value=10,
    )

    max_range_miles = FiniteFloatField(
        default=500,
        min_value=500,
        max_value=500,
    )

    initial_fuel_gallons = FiniteFloatField(
        default=50,
        min_value=0,
        max_value=50,
    )

    corridor_miles = FiniteFloatField(
        default=2,
        min_value=0.1,
        max_value=10,
    )


class LocationResponseSerializer(serializers.Serializer):
    label = serializers.CharField()
    coordinates = serializers.ListField(
        child=serializers.FloatField(),
        min_length=2,
        max_length=2,
    )


class GeocodeResponseSerializer(LocationResponseSerializer):
    longitude = serializers.FloatField()
    latitude = serializers.FloatField()
    country = serializers.CharField()


class MetadataSerializer(serializers.Serializer):
    external_api_calls = serializers.IntegerField()
    execution_time_ms = serializers.FloatField()


class RouteResponseSerializer(serializers.Serializer):
    start = LocationResponseSerializer()
    finish = LocationResponseSerializer()

    distance_miles = serializers.FloatField()
    duration_hours = serializers.FloatField()
    distance_meters = serializers.FloatField()
    duration_seconds = serializers.FloatField()

    route_geometry = serializers.JSONField()
    metadata = MetadataSerializer()


class FuelStopSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()
    address = serializers.CharField()
    city = serializers.CharField()
    state = serializers.CharField()

    coordinates = serializers.ListField(
        child=serializers.FloatField(),
        min_length=2,
        max_length=2,
    )

    price_per_gallon = serializers.FloatField()
    distance_miles = serializers.FloatField()
    distance_from_route_miles = serializers.FloatField()
    
    arrival_fuel_gallons = serializers.FloatField()
    departure_fuel_gallons = serializers.FloatField()
    gallons_purchased = serializers.FloatField()
    cost = serializers.FloatField()


class FuelPlanSerializer(serializers.Serializer):
    fuel_stops = FuelStopSerializer(many=True)
    total_stops = serializers.IntegerField()
    total_fuel_consumed_gallons = serializers.FloatField()
    total_gallons_purchased = serializers.FloatField()
    total_fuel_cost = serializers.FloatField()
    remaining_fuel_gallons = serializers.FloatField()
    currency = serializers.CharField()


class VehicleSerializer(serializers.Serializer):
    mpg = serializers.FloatField()
    max_range_miles = serializers.FloatField()
    tank_capacity_gallons = serializers.FloatField()
    initial_fuel_gallons = serializers.FloatField()


class OptimizationSerializer(serializers.Serializer):
    candidate_stations = serializers.IntegerField()
    strategy = serializers.CharField()
    corridor_miles = serializers.FloatField()
    includes_driving_detours = serializers.BooleanField()


class OptimizeRouteResponseSerializer(RouteResponseSerializer):
    vehicle = VehicleSerializer()
    fuel_plan = FuelPlanSerializer()
    optimization = OptimizationSerializer()


class HealthResponseSerializer(serializers.Serializer):
    status = serializers.CharField()
    services = serializers.DictField(
        child=serializers.CharField()
    )


class ErrorDetailSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()


class ErrorResponseSerializer(serializers.Serializer):
    error = ErrorDetailSerializer()
