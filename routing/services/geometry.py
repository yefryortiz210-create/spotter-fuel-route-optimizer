
from math import hypot

from django.contrib.gis.geos import LineString
from pyproj import Geod, Transformer

from routing.services.router import METERS_PER_MILE


class RouteGeometry:
    """Handle spatial calculations and fuel station positioning."""
    def __init__(self, geometry, distance_meters):
        self.coordinates = geometry["coordinates"]
        self.distance_meters = distance_meters

        # Convert GeoJSON coordinates into a PostGIS-compatible geometry.
        self.line = LineString(
            self.coordinates,
            srid=4326,
        )
        # Use the WGS84 ellipsoid for geodesic distance calculations.
        self.geod = Geod(ellps="WGS84")

        # Track cumulative distance from the beginning of the route.
        self.cumulative_distances = [0.0]

        # Calculate the geographic distance between consecutive points.
        for start, finish in zip(self.coordinates,self.coordinates[1:]):
            _, _, distance = self.geod.inv(
                start[0],
                start[1],
                finish[0],
                finish[1],
            )

            self.cumulative_distances.append(
                self.cumulative_distances[-1] + distance
            )

        # Store the total calculated geometry length.
        self.geometry_length = (
            self.cumulative_distances[-1]
        )

    def locate_station(self, longitude, latitude):
        """Estimate a station's position along and distance from the route."""

        # Create a local azimuthal equidistant projection centered
        # on the fuel station to perform distance calculations in meters.
        transformer = Transformer.from_crs(
            "EPSG:4326",
            (
                f"+proj=aeqd "
                f"+lat_0={latitude} "
                f"+lon_0={longitude} "
                "+datum=WGS84 +units=m +no_defs"
            ),
            always_xy=True,
        )

        # Transform geographic coordinates into planar coordinates.
        xs, ys = transformer.transform(
            [point[0] for point in self.coordinates],
            [point[1] for point in self.coordinates],
        )

        # Track the closest route segment and its cumulative position.
        best_distance = float("inf")
        best_position = 0.0

        # Search each route segment for the nearest point to the station.
        for index in range(len(xs) - 1):
            ax, ay = xs[index], ys[index]
            bx, by = xs[index + 1], ys[index + 1]

            # Calculate the segment direction vector.
            dx = bx - ax
            dy = by - ay

            
            length_squared = dx * dx + dy * dy

            # Handle zero-length segments to avoid division by zero.
            if length_squared == 0:
                fraction = 0.0
            else:
                # Project the station onto the segment and clamp
                # the result to remain within its endpoints.
                fraction = max(
                    0.0,
                    min(1.0,-(ax * dx + ay * dy) / length_squared,),
                )
            
            # Calculate the closest point on the current segment.
            px = ax + fraction * dx
            py = ay + fraction * dy

            # Calculate the straight-line distance from the station.
            distance = hypot(px, py)

            # Update the result when a closer segment is found.
            if distance < best_distance:
                best_distance = distance

                segment_length = (
                    self.cumulative_distances[index + 1] - self.cumulative_distances[index]
                )

                # Estimate the station's cumulative position
                # along the driving route.

                best_position = (
                    self.cumulative_distances[index] + fraction * segment_length
                )

        # Scale the estimated position to match the routing
        # provider's reported total driving distance.
        if self.geometry_length:
            best_position *= (
                self.distance_meters / self.geometry_length
            )
        
        # Return distance measurements in miles for fuel optimization.
        return {
            "distance_along_route_miles": (
                best_position / METERS_PER_MILE
            ),
            "distance_from_route_miles": (
                best_distance / METERS_PER_MILE
            ),
        }
