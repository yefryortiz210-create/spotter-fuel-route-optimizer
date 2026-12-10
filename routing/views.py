
import logging

from django.core.cache import cache
from django.db import connection
from django.views.generic import TemplateView

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from routing.exceptions import RoutingError

from routing.serializer import (
    GeocodeRequestSerializer,
    RouteRequestSerializer,
    OptimizeRouteRequestSerializer,
)

from routing.services.client import ORSClient
from routing.services.geocoder import GeocodingService
from routing.services.planner import RoutePlanner


logger = logging.getLogger(__name__)


class BaseRoutingView(APIView):
    """Provide centralized error handling for routing endpoints."""
    def handle_exception(self, exc):
        # Convert domain-specific exceptions into consistent API responses.
        if isinstance(exc, RoutingError):
            logger.warning(
                "Routing error: %s",
                exc.code,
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

        return super().handle_exception(exc)


class HealthView(APIView):
    """Monitor the availability of database and cache services."""
    def get(self, request):
        checks = {
            "database": "unavailable",
            "cache": "unavailable",
        }

        # Verify database connectivity using a lightweight query.
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()

            checks["database"] = "healthy"

        except Exception:
            logger.exception("Database health check failed")

        # Verify that the cache supports both read and write operations.
        try:
            cache.set("health_check", "ok", timeout=10)

            if cache.get("health_check") == "ok":
                checks["cache"] = "healthy"

        except Exception:
            logger.exception("Cache health check failed")

        # Consider the application healthy only if all checks pass.
        healthy = all(
            value == "healthy"
            for value in checks.values()
        )

        return Response(
            {
                "status": (
                    "healthy" if healthy else "unhealthy"
                ),
                "services": checks,
            },
            status=(
                status.HTTP_200_OK
                if healthy
                else status.HTTP_503_SERVICE_UNAVAILABLE
            ),
        )


class GeocodeView(BaseRoutingView):
    """Resolve a US address into geographic coordinates."""
    def get(self, request):
        # Validate the incoming address parameter.
        serializer = GeocodeRequestSerializer(
            data=request.query_params,
        )

        serializer.is_valid(raise_exception=True)

        # Resolve the address and automatically close the HTTP client.
        with ORSClient() as client:
            geocoder = GeocodingService(client)

            location = geocoder.geocode(
                serializer.validated_data["address"]
            )

        return Response({
            "label": location.label,
            "coordinates": location.coordinates,
            "longitude": location.longitude,
            "latitude": location.latitude,
            "country": location.country,
        })


class RouteView(BaseRoutingView):
    """Calculate a driving route between two locations."""
    def post(self, request):
        # Validate the starting location and destination.
        serializer = RouteRequestSerializer(
            data=request.data,
        )

        serializer.is_valid(raise_exception=True)

        # Delegate route planning to the business logic layer.
        planner = RoutePlanner()

        result = planner.plan(
            **serializer.validated_data
        )

        return Response(
            result,
            status=status.HTTP_200_OK,
        )


class OptimizeRouteView(BaseRoutingView):
    """Calculate a driving route with cost-effective fuel stops."""
    def post(self, request):
        # Validate route inputs and vehicle configuration.
        serializer = OptimizeRouteRequestSerializer(
            data=request.data,
        )

        serializer.is_valid(raise_exception=True)

        # Enable fuel optimization during route planning.
        planner = RoutePlanner()

        result = planner.plan(
            optimize=True,
            **serializer.validated_data,
        )

        return Response(
            result,
            status=status.HTTP_200_OK,
        )

class HomeView(TemplateView):
    """Render the route planning interface."""
    template_name = "index.html"