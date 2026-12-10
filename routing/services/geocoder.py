import hashlib

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from django.core.cache import cache

from routing.exceptions import (
    LocationNotFoundError,
    RoutingProviderError,
)


@dataclass(frozen=True)
class Location:
    """Immutable representation of a geocoded location."""
    label: str
    longitude: float
    latitude: float
    country: str

    @property
    def coordinates(self):
        """Return coordinates in GeoJSON order."""
        return [self.longitude, self.latitude]


class GeocodingService:
    """Resolve addresses into geographic coordinates."""
    CACHE_TTL = 60 * 60 * 24 * 7

    def __init__(self, client):
        self.client = client

    @staticmethod
    def normalize_address(address):
        """Remote Unnecesssary spaces and normalizes capitalization"""
        return " ".join(address.strip().casefold().split())

    def get_cache_key(self, address):
        """Generate a consistent cache key using SHA-256"""
        normalized = self.normalize_address(address)

        digest = hashlib.sha256(
            normalized.encode("utf-8")
        ).hexdigest()

        return f"geocode:v1:usa:{digest}"

    def geocode(self, address):
        """Converts an address into geographic corordinates."""
        if not address or not address.strip():
            raise LocationNotFoundError(
                "Location cannot be empty."
            )

        cache_key = self.get_cache_key(address)
        cached = cache.get(cache_key)

        if cached is not None:
            return Location(**cached)

        data = self.client.get(
            "/pelias/v1/search",
            params={
                "text": address,
                "boundary.country": "USA",
                "size": 1,
            },
        )

        try:
            features = data["features"]

            if not features:
                raise LocationNotFoundError(
                    "No matching US location was found."
                )

            feature = features[0]
            properties = feature["properties"]

            longitude, latitude = (
                feature["geometry"]["coordinates"]
            )

            country = properties.get("country_a")

            if country not in ("USA", "US"):
                raise LocationNotFoundError(
                    "Location must be within the USA."
                )

            location = Location(
                label=properties.get("label", address),
                longitude=float(longitude),
                latitude=float(latitude),
                country="USA",
            )

        except (KeyError, TypeError, ValueError) as exc:
            raise RoutingProviderError(
                "Invalid geocoding response."
            ) from exc

        cache.set(
            cache_key,
            {
                "label": location.label,
                "longitude": location.longitude,
                "latitude": location.latitude,
                "country": location.country,
            },
            timeout=self.CACHE_TTL,
        )

        return location

    def geocode_pair(self, start, finish):
        """Convert start and Finish addresses into geographic coordinates."""
        if (self.normalize_address(start) == self.normalize_address(finish)):
            location = self.geocode(start)
            return location, location

        with ThreadPoolExecutor(max_workers=2) as executor:
            start_future = executor.submit(
                self.geocode, start
            )

            finish_future = executor.submit(
                self.geocode, finish
            )

            return (
                start_future.result(),
                finish_future.result(),
            )