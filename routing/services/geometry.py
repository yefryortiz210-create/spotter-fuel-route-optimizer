from itertools import accumulate
from math import hypot, isfinite

from django.contrib.gis.geos import LineString
from pyproj import Geod, Transformer

from routing.services.router import METERS_PER_MILE


class RouteGeometry:
    """Spatial calculations for positioning fuel stations along a route."""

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

        # Account for differences between geometry length and road distance.
        self.distance_scale = (
            distance_meters / self.geometry_length
            if self.geometry_length > 0
            else 0.0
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

        # Center the projection on the station to measure distances in meters.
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