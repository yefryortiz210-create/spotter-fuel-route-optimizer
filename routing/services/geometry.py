import hashlib
import json

from itertools import accumulate
from math import hypot, isfinite

from django.contrib.gis.geos import LineString
from django.core.cache import cache

from pyproj import Geod, Transformer

from routing.services.router import METERS_PER_MILE


class RouteGeometry:
    """Spatial calculations for positioning fuel stations along a route."""

    CACHE_TTL = 60 * 60 * 24

    def __init__(self, geometry: dict, distance_meters: float) -> None:
        self.coordinates = geometry["coordinates"]
        self.distance_meters = distance_meters

        if len(self.coordinates) < 2:
            raise ValueError("Route must contain at least two coordinates.")

        if not isfinite(distance_meters) or distance_meters < 0:
            raise ValueError("Invalid route distance.")

        self.line = LineString(self.coordinates, srid=4326)
        self.geod = Geod(ellps="WGS84")

        self.longitudes, self.latitudes = map(
            list, zip(*self.coordinates)
        )

        _, _, distances = self.geod.inv(
            self.longitudes[:-1],
            self.latitudes[:-1],
            self.longitudes[1:],
            self.latitudes[1:],
        )

        self.segment_distances = distances
        self.cumulative_distances = [0.0, *accumulate(distances)]
        self.geometry_length = self.cumulative_distances[-1]

        self.distance_scale = (
            distance_meters / self.geometry_length
            if self.geometry_length > 0
            else 0.0
        )

        self.route_hash = self._get_route_hash()

    def _get_route_hash(self) -> str:
        payload = json.dumps(
            {
                "coordinates": self.coordinates,
                "distance_meters": self.distance_meters,
            },
            separators=(",", ":"),
        )

        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _get_station_cache_key(
        self,
        longitude: float,
        latitude: float,
    ) -> str:
        return (
            f"station-position:v1:{self.route_hash}:"
            f"{longitude}:{latitude}"
        )

    def locate_station(
        self,
        longitude: float,
        latitude: float,
    ) -> dict[str, float]:

        if not (
            isfinite(longitude)
            and isfinite(latitude)
            and -180 <= longitude <= 180
            and -90 <= latitude <= 90
        ):
            raise ValueError("Invalid fuel station coordinates.")

        cache_key = self._get_station_cache_key(longitude, latitude)
        cached = cache.get(cache_key)

        if cached is not None:
            return cached

        position = self._calculate_position(longitude, latitude)

        cache.set(cache_key, position, timeout=self.CACHE_TTL)

        return position

    def locate_stations(self,coordinates: list[tuple[float, float]],) -> list[dict[str, float]]:
        if not coordinates:
            return []

        keys = []

        for longitude, latitude in coordinates:
            if not (
                isfinite(longitude)
                and isfinite(latitude)
                and -180 <= longitude <= 180
                and -90 <= latitude <= 90
            ):
                raise ValueError("Invalid fuel station coordinates.")

            keys.append(
                self._get_station_cache_key(longitude, latitude)
            )

        positions = cache.get_many(keys)
        missing = {}

        # Calculate only positions that are not already cached.
        for key, (longitude, latitude) in zip(keys, coordinates):
            if key not in positions:
                position = self._calculate_position(longitude, latitude)

                positions[key] = position
                missing[key] = position

        if missing:
            cache.set_many(missing, timeout=self.CACHE_TTL)

        return [positions[key] for key in keys]

    def _calculate_position(
        self,
        longitude: float,
        latitude: float,
    ) -> dict[str, float]:

        # Center the projection on the station for local distance accuracy.
        transformer = Transformer.from_crs(
            "EPSG:4326",
            (
                f"+proj=aeqd +lat_0={latitude} "
                f"+lon_0={longitude} "
                "+datum=WGS84 +units=m +no_defs"
            ),
            always_xy=True,
        )

        xs, ys = transformer.transform(
            self.longitudes,
            self.latitudes,
            errcheck=True,
        )

        best_distance = float("inf")
        best_position = 0.0

        for index in range(len(xs) - 1):
            ax, ay = xs[index], ys[index]
            bx, by = xs[index + 1], ys[index + 1]

            dx = bx - ax
            dy = by - ay

            length_squared = dx * dx + dy * dy

            if length_squared == 0:
                fraction = 0.0
            else:
                fraction = -(ax * dx + ay * dy) / length_squared
                fraction = max(0.0, min(1.0, fraction))

            px = ax + fraction * dx
            py = ay + fraction * dy

            distance = hypot(px, py)

            if distance < best_distance:
                best_distance = distance

                best_position = (
                    self.cumulative_distances[index]
                    + fraction * self.segment_distances[index]
                )

        return {
            "distance_along_route_miles": (
                best_position * self.distance_scale / METERS_PER_MILE
            ),
            "distance_from_route_miles": (
                best_distance / METERS_PER_MILE
            ),
        }