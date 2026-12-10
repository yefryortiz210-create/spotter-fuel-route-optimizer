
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


class LocationResponseSerializer(serializers.Serializer):
    label = serializers.CharField()
    coordinates = serializers.ListField(
        child=serializers.FloatField()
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
        child=serializers.FloatField()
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
