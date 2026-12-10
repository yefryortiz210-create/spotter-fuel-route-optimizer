
from django.test import SimpleTestCase
from pyproj import Geod

from routing.services.geometry import RouteGeometry
from routing.services.router import METERS_PER_MILE


class RouteGeometryTests(SimpleTestCase):
    """Test route distances and fuel station positioning."""

    def setUp(self):
        self.coordinates = [
            [-100.0, 35.0],
            [-99.0, 35.0],
            [-98.0, 35.0],
        ]

        self.geometry = {
            "type": "LineString",
            "coordinates": self.coordinates,
        }

        # Use geodesic distances to build a consistent test route.
        geod = Geod(ellps="WGS84")
        self.distance_meters = geod.line_length(
            [-100.0, -99.0, -98.0],
            [35.0, 35.0, 35.0],
        )

        self.route = RouteGeometry(
            self.geometry,
            self.distance_meters,
        )

    def test_creates_valid_linestring(self):
        self.assertEqual(self.route.line.geom_type, "LineString")
        self.assertEqual(self.route.line.srid, 4326)

    def test_cumulative_distances(self):
        distances = self.route.cumulative_distances

        self.assertEqual(len(distances), 3)
        self.assertEqual(distances[0], 0)
        self.assertGreater(distances[1], distances[0])
        self.assertGreater(distances[2], distances[1])

    def test_geometry_length_matches_route_length(self):
        self.assertAlmostEqual(
            self.route.geometry_length,
            self.distance_meters,
            places=3,
        )

    def test_station_at_route_start(self):
        result = self.route.locate_station(-100.0, 35.0)

        self.assertAlmostEqual(
            result["distance_along_route_miles"], 0, places=3
        )
        self.assertAlmostEqual(
            result["distance_from_route_miles"], 0, places=3
        )

    def test_station_at_route_end(self):
        result = self.route.locate_station(-98.0, 35.0)

        expected = self.distance_meters / METERS_PER_MILE

        self.assertAlmostEqual(
            result["distance_along_route_miles"], expected, places=3
        )
        self.assertAlmostEqual(
            result["distance_from_route_miles"], 0, places=3
        )

    def test_station_at_route_midpoint(self):
        result = self.route.locate_station(-99.0, 35.0)

        expected = self.distance_meters / METERS_PER_MILE / 2

        self.assertAlmostEqual(
            result["distance_along_route_miles"], expected, places=3
        )
        self.assertAlmostEqual(
            result["distance_from_route_miles"], 0, places=3
        )

    def test_station_outside_route(self):
        result = self.route.locate_station(-99.0, 35.1)

        # A station north of the route must have a positive offset.
        self.assertGreater(result["distance_from_route_miles"], 0)
        self.assertGreater(result["distance_along_route_miles"], 0)

    def test_station_beyond_route_endpoint(self):
        result = self.route.locate_station(-97.0, 35.0)

        route_miles = self.distance_meters / METERS_PER_MILE

        # The projected position must remain within the route.
        self.assertLessEqual(
            result["distance_along_route_miles"],
            route_miles + 1e-6,
        )
        self.assertGreater(result["distance_from_route_miles"], 0)

    def test_duplicate_coordinates(self):
        geometry = {
            "type": "LineString",
            "coordinates": [
                [-100.0, 35.0],
                [-100.0, 35.0],
                [-99.0, 35.0],
            ],
        }

        route = RouteGeometry(geometry, self.distance_meters)
        result = route.locate_station(-100.0, 35.0)

        # Repeated coordinates must not cause division by zero.
        self.assertAlmostEqual(
            result["distance_from_route_miles"], 0, places=3
        )

    def test_zero_length_route(self):
        geometry = {
            "type": "LineString",
            "coordinates": [
                [-100.0, 35.0],
                [-100.0, 35.0],
            ],
        }

        route = RouteGeometry(geometry, 0)
        result = route.locate_station(-100.0, 35.0)

        self.assertEqual(result["distance_along_route_miles"], 0)
        self.assertAlmostEqual(
            result["distance_from_route_miles"], 0, places=3
        )
