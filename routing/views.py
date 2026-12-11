import logging
from uuid import uuid4

from django.core.cache import cache
from django.db import connection
from django.views.generic import TemplateView

from drf_spectacular.utils import (
    extend_schema,
    OpenApiExample,
    OpenApiResponse,
)

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from routing.exceptions import RoutingError
from routing.serializer import (
    GeocodeRequestSerializer,
    RouteRequestSerializer,
    OptimizeRouteRequestSerializer,
    GeocodeResponseSerializer,
    RouteResponseSerializer,
    OptimizeRouteResponseSerializer,
    HealthResponseSerializer,
    ErrorResponseSerializer,
)
from routing.services.client import ORSClient
from routing.services.geocoder import GeocodingService
from routing.services.planner import RoutePlanner


logger = logging.getLogger(__name__)


class BaseRoutingView(APIView):
    """Handle routing errors consistently across API endpoints."""

    def handle_exception(self, exc):
        if not isinstance(exc, RoutingError):
            return super().handle_exception(exc)

        logger.log(
            logging.ERROR if exc.status_code >= 500 else logging.WARNING,
            "Routing error: code=%s, status=%s",
            exc.code,
            exc.status_code,
        )

        return Response(
            {
                "error": {
                    "code": exc.code,
                    "message": str(exc),
                }
            },
            status=exc.status_code,
        )


@extend_schema(
    tags=["System"],
    summary="Check application health",
    description="Verify database connectivity and cache availability.",
    responses={
        200: HealthResponseSerializer,
        503: HealthResponseSerializer,
    },
)
class HealthView(APIView):
    """Check database and cache availability."""

    def get(self, request):
        checks = {
            "database": self._check_database(),
            "cache": self._check_cache(),
        }

        healthy = all(value == "healthy" for value in checks.values())

        return Response(
            {
                "status": "healthy" if healthy else "unhealthy",
                "services": checks,
            },
            status=(
                status.HTTP_200_OK
                if healthy
                else status.HTTP_503_SERVICE_UNAVAILABLE
            ),
        )

    @staticmethod
    def _check_database() -> str:
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                result = cursor.fetchone()

            return "healthy" if result == (1,) else "unavailable"

        except Exception:
            logger.exception("Database health check failed.")
            return "unavailable"

    @staticmethod
    def _check_cache() -> str:
        # A unique key prevents concurrent health checks from interfering.
        key = f"health_check:{uuid4().hex}"

        try:
            cache.set(key, "ok", timeout=10)
            healthy = cache.get(key) == "ok"
            cache.delete(key)

            return "healthy" if healthy else "unavailable"

        except Exception:
            logger.exception("Cache health check failed.")
            return "unavailable"


@extend_schema(
    tags=["Geocoding"],
    summary="Resolve a US address",
    description="Convert a US address into geographic coordinates.",
    parameters=[GeocodeRequestSerializer],
    responses={
        200: GeocodeResponseSerializer,
        400: OpenApiResponse(description="Invalid request"),
        404: ErrorResponseSerializer,
        502: ErrorResponseSerializer,
        503: ErrorResponseSerializer,
        504: ErrorResponseSerializer,
    },
)
class GeocodeView(BaseRoutingView):
    """Resolve an address into geographic coordinates."""

    def get(self, request):
        serializer = GeocodeRequestSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)

        with ORSClient() as client:
            location = GeocodingService(client).geocode(
                serializer.validated_data["address"]
            )

        return Response({
            "label": location.label,
            "coordinates": location.coordinates,
            "longitude": location.longitude,
            "latitude": location.latitude,
            "country": location.country,
        })


@extend_schema(
    tags=["Routing"],
    summary="Calculate a driving route",
    description="Return driving distance, duration and GeoJSON geometry.",
    request=RouteRequestSerializer,
    responses={
        200: RouteResponseSerializer,
        400: OpenApiResponse(description="Invalid request"),
        404: ErrorResponseSerializer,
        502: ErrorResponseSerializer,
        503: ErrorResponseSerializer,
        504: ErrorResponseSerializer,
    },
    examples=[
        OpenApiExample(
            "Chicago to Dallas",
            value={
                "start": "Chicago, IL",
                "finish": "Dallas, TX",
            },
            request_only=True,
        ),
    ],
)
class RouteView(BaseRoutingView):
    """Calculate a driving route between two locations."""

    def post(self, request):
        serializer = RouteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        result = RoutePlanner().plan(**serializer.validated_data)

        return Response(result, status=status.HTTP_200_OK)


@extend_schema(
    tags=["Optimization"],
    summary="Optimize route fuel costs",
    description=(
        "Calculate cost-effective fuel stops along a driving route. "
        "The vehicle has a maximum range of 500 miles "
        "and consumes one gallon per 10 miles. "
        "Actual station driving detours are not included."
    ),
    request=OptimizeRouteRequestSerializer,
    responses={
        200: OptimizeRouteResponseSerializer,
        400: OpenApiResponse(description="Invalid vehicle or route input"),
        404: ErrorResponseSerializer,
        422: ErrorResponseSerializer,
        502: ErrorResponseSerializer,
        503: ErrorResponseSerializer,
        504: ErrorResponseSerializer,
    },
    examples=[
        OpenApiExample(
            "Fuel optimization request",
            value={
                "start": "Chicago, IL",
                "finish": "Dallas, TX",
                "mpg": 10,
                "max_range_miles": 500,
                "initial_fuel_gallons": 50,
                "corridor_miles": 2,
            },
            request_only=True,
        ),
    ],
)
class OptimizeRouteView(BaseRoutingView):
    """Calculate a driving route with cost-effective fuel stops."""

    def post(self, request):
        serializer = OptimizeRouteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        result = RoutePlanner().plan(
            optimize=True,
            **serializer.validated_data,
        )

        return Response(result, status=status.HTTP_200_OK)


class HomeView(TemplateView):
    template_name = "index.html"