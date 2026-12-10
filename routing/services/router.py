import hashlib
import json
import logging
import math

from dataclasses import asdict, dataclass

from django.core.cache import cache

from routing.exceptions import (
    RouteNotFoundError,
    RoutingProviderError,
)
from routing.services.client import ORSClient


logger = logging.getLogger(__name__)

METERS_PER_MILE = 1609.344
SECONDS_PER_HOUR = 3600


@dataclass(frozen=True)
class DrivingRoute:
    """Represent a calculated driving route."""

    distance_meters: float
    duration_seconds: float
    geometry: dict

    @property
    def distance_miles(self) -> float:
        return self.distance_meters / METERS_PER_MILE

    @property
    def duration_hours(self) -> float:
        return self.duration_seconds / SECONDS_PER_HOUR

    @property
    def coordinates(self) -> list[list[float]]:
        return self.geometry["coordinates"]


class RoutingService:
    """Retrieve and cache driving routes from openrouteservice."""

    CACHE_TTL = 60 * 60 * 24
    PROFILE = "driving-car"

    def __init__(self, client: ORSClient) -> None:
        self.client = client

    def get_cache_key(self, start: list, finish: list) -> str:
        payload = {
            "profile": self.PROFILE,
            "start": start,
            "finish": finish,
        }

        serialized = json.dumps(payload, sort_keys=True)
        digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()

        return f"route:v1:{digest}"

    def get_route(
        self,
        start: list[float],
        finish: list[float],
    ) -> DrivingRoute:

        self._validate_coordinates(start)
        self._validate_coordinates(finish)

        # Identical locations do not require an external request.
        if start == finish:
            return DrivingRoute(
                distance_meters=0,
                duration_seconds=0,
                geometry={
                    "type": "LineString",
                    "coordinates": [start, finish],
                },
            )

        cache_key = self.get_cache_key(start, finish)
        cached = cache.get(cache_key)

        if cached is not None:
            try:
                route = DrivingRoute(**cached)
                self._validate_route(route)
                return route

            except (TypeError, ValueError, RoutingProviderError):
                logger.warning("Invalid cached route. Removing cache entry.")
                cache.delete(cache_key)

        data = self.client.post(
            f"/openrouteservice/v2/directions/{self.PROFILE}/geojson",
            json={
                "coordinates": [start, finish],
                "instructions": False,
                "units": "m",
            },
        )

        route = self._parse_route(data)

        cache.set(
            cache_key,
            asdict(route),
            timeout=self.CACHE_TTL,
        )

        return route

    def _parse_route(self, data: dict) -> DrivingRoute:
        try:
            features = data["features"]

            if not isinstance(features, list):
                raise RoutingProviderError("Invalid route features.")

            if not features:
                raise RouteNotFoundError("No driving route was found.")

            feature = features[0]
            summary = feature["properties"]["summary"]

            route = DrivingRoute(
                distance_meters=float(summary["distance"]),
                duration_seconds=float(summary["duration"]),
                geometry=feature["geometry"],
            )

        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise RoutingProviderError(
                "Invalid directions response."
            ) from exc

        self._validate_route(route)

        return route

    def _validate_route(self, route: DrivingRoute) -> None:
        if (
            not isinstance(route.distance_meters, (int, float))
            or not math.isfinite(route.distance_meters)
            or route.distance_meters < 0
        ):
            raise RoutingProviderError("Invalid route distance.")

        if (
            not isinstance(route.duration_seconds, (int, float))
            or not math.isfinite(route.duration_seconds)
            or route.duration_seconds < 0
        ):
            raise RoutingProviderError("Invalid route duration.")

        geometry = route.geometry

        if not isinstance(geometry, dict):
            raise RoutingProviderError("Invalid route geometry.")

        if geometry.get("type") != "LineString":
            raise RoutingProviderError("Unexpected route geometry type.")

        coordinates = geometry.get("coordinates")

        if not isinstance(coordinates, list) or len(coordinates) < 2:
            raise RoutingProviderError("Route geometry is incomplete.")

        for coordinate in coordinates:
            self._validate_coordinates(coordinate)

    @staticmethod
    def _validate_coordinates(coordinates: list) -> None:
        if (
            not isinstance(coordinates, (list, tuple))
            or len(coordinates) != 2
        ):
            raise RoutingProviderError("Invalid coordinate format.")

        longitude, latitude = coordinates

        if not all(
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
            for value in (longitude, latitude)
        ):
            raise RoutingProviderError("Invalid coordinate values.")

        if not -180 <= longitude <= 180:
            raise RoutingProviderError("Longitude is out of range.")

        if not -90 <= latitude <= 90:
            raise RoutingProviderError("Latitude is out of range.")