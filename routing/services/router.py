import hashlib
import json

from dataclasses import asdict, dataclass

from django.core.cache import cache

from routing.exceptions import (
    RouteNotFoundError,
    RoutingProviderError,
)

# Unit conversion constants.
METERS_PER_MILE = 1609.344
SECONDS_PER_HOUR = 3600


@dataclass(frozen=True)


class DrivingRoute:
    """Represent a calculated driving route."""
    distance_meters: float
    duration_seconds: float
    geometry: dict

    @property
    def distance_miles(self):
        return self.distance_meters / METERS_PER_MILE

    @property
    def duration_hours(self):
        return self.duration_seconds / SECONDS_PER_HOUR

    @property
    def coordinates(self):
        return self.geometry["coordinates"]


class RoutingService:
    """Retrieve and cache driving routes from openrouteservice."""
    CACHE_TTL = 60 * 60 * 24

    PROFILE = "driving-car"

    def __init__(self, client):
        self.client = client

    def get_cache_key(self, start, finish):
        """Generate a deterministic cache key for each route."""
        payload = {
            "profile": self.PROFILE,
            "start": start,
            "finish": finish,
        }

        # Ensure consistent serialization for identical requests.
        serialized = json.dumps(
            payload,
            sort_keys=True,
        )

        digest = hashlib.sha256(
            serialized.encode("utf-8")
        ).hexdigest()

        return f"route:v1:{digest}"

    def get_route(self, start, finish):
        """Calculate a driving route between two geographic coordinates."""

        # Avoid unnecessary API calls when both locations are identical.
        if start == finish:
            return DrivingRoute(
                distance_meters=0,
                duration_seconds=0,
                geometry={
                    "type": "LineString",
                    "coordinates": [start, finish],
                },
            )

        # Reuse cached routes to reduce external API calls.
        cache_key = self.get_cache_key(start, finish)
        cached = cache.get(cache_key)

        if cached is not None:
            return DrivingRoute(**cached)

        # Request route geometry without turn-by-turn instructions.
        data = self.client.post(
            f"/openrouteservice/v2/directions/{self.PROFILE}/geojson",
            json={
                "coordinates": [start, finish],
                "instructions": False,
                "units": "m",
            },
        )

        try:
            features = data["features"]

            if not features:
                raise RouteNotFoundError(
                    "No driving route was found."
                )

            # Extract distance, duration, and route geometry.
            feature = features[0]

            summary = feature["properties"]["summary"]
            geometry = feature["geometry"]

            # Validate the geometry before further spatial processing.
            if geometry["type"] != "LineString":
                raise RoutingProviderError(
                    "Unexpected route geometry type."
                )

            if len(geometry["coordinates"]) < 2:
                raise RoutingProviderError(
                    "Route geometry is incomplete."
                )

            route = DrivingRoute(
                distance_meters=float(summary["distance"]),
                duration_seconds=float(summary["duration"]),
                geometry=geometry,
            )

        except (KeyError, TypeError, ValueError) as exc:
            raise RoutingProviderError(
                "Invalid directions response."
            ) from exc

        # Cache validated route data for subsequent requests.
        cache.set(
            cache_key,
            asdict(route),
            timeout=self.CACHE_TTL,
        )

        return route