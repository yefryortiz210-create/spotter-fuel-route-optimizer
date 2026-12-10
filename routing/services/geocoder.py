import hashlib
import logging
import math

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass

from django.core.cache import cache

from routing.exceptions import (
    LocationNotFoundError,
    RoutingProviderError,
)
from routing.services.client import ORSClient


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Location:
    """Geocoded location with immutable coordinates."""

    label: str
    longitude: float
    latitude: float
    country: str

    @property
    def coordinates(self) -> list[float]:
        # GeoJSON uses longitude before latitude.
        return [self.longitude, self.latitude]


class GeocodingService:
    """Resolve and cache geographic locations within the USA."""

    CACHE_TTL = 60 * 60 * 24 * 7

    def __init__(self, client: ORSClient) -> None:
        self.client = client

    @staticmethod
    def normalize_address(address: str) -> str:
        return " ".join(address.casefold().split())

    def get_cache_key(self, address: str) -> str:
        normalized = self.normalize_address(address)
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()

        return f"geocode:v1:usa:{digest}"

    def geocode(self, address: str) -> Location:
        if not isinstance(address, str) or not address.strip():
            raise LocationNotFoundError("Location cannot be empty.")

        address = address.strip()
        cache_key = self.get_cache_key(address)

        cached = cache.get(cache_key)

        if cached is not None:
            try:
                return Location(**cached)
            except (TypeError, ValueError):
                logger.warning("Invalid cached geocoding result.")
                cache.delete(cache_key)

        data = self.client.get(
            "/pelias/v1/search",
            params={
                "text": address,
                "boundary.country": "USA",
                "size": 1,
            },
        )

        location = self._parse_location(data, address)

        cache.set(
            cache_key,
            asdict(location),
            timeout=self.CACHE_TTL,
        )

        return location

    @staticmethod
    def _parse_location(data: dict, address: str) -> Location:
        try:
            features = data["features"]

            if not isinstance(features, list):
                raise RoutingProviderError("Invalid geocoding response.")

            if not features:
                raise LocationNotFoundError(
                    "No matching US location was found."
                )

            feature = features[0]
            properties = feature["properties"]

            longitude, latitude = feature["geometry"]["coordinates"]

            longitude = float(longitude)
            latitude = float(latitude)

            country = properties.get("country_a")

            if country not in ("USA", "US"):
                raise LocationNotFoundError(
                    "Location must be within the USA."
                )

        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise RoutingProviderError(
                "Invalid geocoding response."
            ) from exc

        if (
            not math.isfinite(longitude)
            or not math.isfinite(latitude)
            or not -180 <= longitude <= 180
            or not -90 <= latitude <= 90
        ):
            raise RoutingProviderError(
                "Invalid coordinates returned by geocoding provider."
            )

        return Location(
            label=properties.get("label") or address,
            longitude=longitude,
            latitude=latitude,
            country="USA",
        )

    def geocode_pair(
        self,
        start: str,
        finish: str,
    ) -> tuple[Location, Location]:

        for address in (start, finish):
            if not isinstance(address, str) or not address.strip():
                raise LocationNotFoundError("Location cannot be empty.")

        if self.normalize_address(start) == self.normalize_address(finish):
            location = self.geocode(start)
            return location, location

        # Resolve both addresses concurrently to reduce network latency.
        with ThreadPoolExecutor(max_workers=2) as executor:
            start_future = executor.submit(self.geocode, start)
            finish_future = executor.submit(self.geocode, finish)

            return start_future.result(), finish_future.result()