
from unittest.mock import Mock, patch

import httpx

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from routing.exceptions import (
    LocationNotFoundError,
    RouteNotFoundError,
    RoutingConfigurationError,
    RoutingProviderError,
    RoutingRateLimitError,
    RoutingTimeoutError,
)
from routing.services.client import ORSClient
from routing.services.geocoder import GeocodingService
from routing.services.router import RoutingService


# Isolate tests from Redis and the application's cached data.
TEST_CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "routing-tests",
    }
}


def geocode_response():
    return {
        "features": [
            {
                "properties": {
                    "label": "Chicago, Illinois, USA",
                    "country_a": "USA",
                },
                "geometry": {
                    "coordinates": [-87.6298, 41.8781],
                },
            }
        ]
    }


def route_response():
    return {
        "features": [
            {
                "properties": {
                    "summary": {
                        "distance": 1609344,
                        "duration": 36000,
                    }
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": [
                        [-87.6298, 41.8781],
                        [-96.7970, 32.7767],
                    ],
                },
            }
        ]
    }


@override_settings(CACHES=TEST_CACHES)
class GeocodingServiceTests(SimpleTestCase):
    """Test address resolution, validation and caching."""

    def setUp(self):
        cache.clear()
        self.client = Mock()
        self.geocoder = GeocodingService(self.client)

    def test_geocode_returns_location(self):
        self.client.get.return_value = geocode_response()

        location = self.geocoder.geocode("Chicago, IL")

        self.assertEqual(location.country, "USA")
        self.assertEqual(
            location.coordinates, [-87.6298, 41.8781]
        )

        self.client.get.assert_called_once()

    def test_geocode_uses_correct_endpoint(self):
        self.client.get.return_value = geocode_response()

        self.geocoder.geocode("Chicago, IL")

        self.client.get.assert_called_once_with(
            "/pelias/v1/search",
            params={
                "text": "Chicago, IL",
                "boundary.country": "USA",
                "size": 1,
            },
        )

    def test_geocode_uses_cached_result(self):
        self.client.get.return_value = geocode_response()

        first = self.geocoder.geocode("Chicago, IL")
        second = self.geocoder.geocode("Chicago, IL")

        # The second lookup must not call the external provider.
        self.assertEqual(first, second)
        self.client.get.assert_called_once()

    def test_address_normalization(self):
        first = self.geocoder.get_cache_key(" Chicago, IL ")
        second = self.geocoder.get_cache_key("chicago, il")

        self.assertEqual(first, second)

    def test_empty_address(self):
        with self.assertRaises(LocationNotFoundError):
            self.geocoder.geocode("")

        self.client.get.assert_not_called()

    def test_location_not_found(self):
        self.client.get.return_value = {"features": []}

        with self.assertRaises(LocationNotFoundError):
            self.geocoder.geocode("Unknown location")

    def test_non_us_location(self):
        response = geocode_response()
        response["features"][0]["properties"]["country_a"] = "CAN"

        self.client.get.return_value = response

        with self.assertRaises(LocationNotFoundError):
            self.geocoder.geocode("Toronto, Canada")

    def test_invalid_provider_response(self):
        self.client.get.return_value = {}

        with self.assertRaises(RoutingProviderError):
            self.geocoder.geocode("Chicago, IL")

    def test_identical_locations_require_one_lookup(self):
        self.client.get.return_value = geocode_response()

        start, finish = self.geocoder.geocode_pair(
            "Chicago, IL", "chicago, il"
        )

        self.assertEqual(start, finish)
        self.client.get.assert_called_once()


@override_settings(CACHES=TEST_CACHES)
class RoutingServiceTests(SimpleTestCase):
    """Test route retrieval and response validation."""

    def setUp(self):
        cache.clear()
        self.client = Mock()
        self.router = RoutingService(self.client)

        self.start = [-87.6298, 41.8781]
        self.finish = [-96.7970, 32.7767]

    def test_get_route(self):
        self.client.post.return_value = route_response()

        route = self.router.get_route(self.start, self.finish)

        self.assertAlmostEqual(route.distance_miles, 1000)
        self.assertAlmostEqual(route.duration_hours, 10)
        self.assertEqual(route.geometry["type"], "LineString")

    def test_route_uses_correct_endpoint(self):
        self.client.post.return_value = route_response()

        self.router.get_route(self.start, self.finish)

        self.client.post.assert_called_once_with(
            "/openrouteservice/v2/directions/driving-car/geojson",
            json={
                "coordinates": [self.start, self.finish],
                "instructions": False,
                "units": "m",
            },
        )

    def test_route_cache(self):
        self.client.post.return_value = route_response()

        first = self.router.get_route(self.start, self.finish)
        second = self.router.get_route(self.start, self.finish)

        self.assertEqual(first, second)
        self.client.post.assert_called_once()

    def test_identical_start_and_finish(self):
        route = self.router.get_route(self.start, self.start)

        self.assertEqual(route.distance_meters, 0)
        self.assertEqual(route.duration_seconds, 0)
        self.client.post.assert_not_called()

    def test_route_not_found(self):
        self.client.post.return_value = {"features": []}

        with self.assertRaises(RouteNotFoundError):
            self.router.get_route(self.start, self.finish)

    def test_invalid_geometry_type(self):
        response = route_response()
        response["features"][0]["geometry"]["type"] = "Point"

        self.client.post.return_value = response

        with self.assertRaises(RoutingProviderError):
            self.router.get_route(self.start, self.finish)

    def test_incomplete_geometry(self):
        response = route_response()
        response["features"][0]["geometry"]["coordinates"] = [
            self.start
        ]

        self.client.post.return_value = response

        with self.assertRaises(RoutingProviderError):
            self.router.get_route(self.start, self.finish)

    def test_invalid_route_response(self):
        self.client.post.return_value = {}

        with self.assertRaises(RoutingProviderError):
            self.router.get_route(self.start, self.finish)

    def test_reverse_route_has_different_cache_key(self):
        # A reverse journey may follow a different driving route.
        forward = self.router.get_cache_key(self.start, self.finish)
        reverse = self.router.get_cache_key(self.finish, self.start)

        self.assertNotEqual(forward, reverse)


@override_settings(
    ORS_API_KEY="test-api-key",
    ORS_BASE_URL="https://example.com",
    ROUTING_TIMEOUT_SECONDS=15,
)
class ORSClientTests(SimpleTestCase):
    """Test external provider error handling."""

    @override_settings(ORS_API_KEY="")
    def test_missing_api_key(self):
        with self.assertRaises(RoutingConfigurationError):
            ORSClient()

    @patch("routing.services.client.httpx.Client")
    def test_successful_request(self, mock_client):
        response = Mock()
        response.status_code = 200
        response.json.return_value = {"features": []}

        mock_client.return_value.request.return_value = response

        with ORSClient() as client:
            result = client.get("/pelias/v1/search")

            self.assertEqual(result, {"features": []})
            self.assertEqual(client.request_count, 1)

        mock_client.return_value.close.assert_called_once()

    @patch("routing.services.client.httpx.Client")
    def test_quota_exceeded(self, mock_client):
        response = httpx.Response(
            403,
            json={"error": "Quota exceeded"},
        )

        with self.assertRaises(RoutingRateLimitError):
            ORSClient._handle_response(
                response,
                "/pelias/v1/search",
            )
    
    @patch("routing.services.client.httpx.Client")
    def test_rate_limit(self, mock_client):
        response = Mock(status_code=429)
        mock_client.return_value.request.return_value = response

        with ORSClient() as client:
            with self.assertRaises(RoutingRateLimitError):
                client.get("/pelias/v1/search")

    @patch("routing.services.client.httpx.Client")
    def test_invalid_credentials(self, mock_client):
        response = Mock(
            status_code=403,
            text="Invalid API credentials",
        )

        mock_client.return_value.request.return_value = response

        with ORSClient() as client:
            with self.assertRaises(RoutingConfigurationError):
                client.get("/pelias/v1/search")

    @patch("routing.services.client.httpx.Client")
    def test_request_timeout(self, mock_client):
        mock_client.return_value.request.side_effect = (
            httpx.ReadTimeout("Request timed out")
        )

        with ORSClient() as client:
            with self.assertRaises(RoutingTimeoutError):
                client.get("/pelias/v1/search")

    @patch("routing.services.client.httpx.Client")
    def test_connection_failure(self, mock_client):
        mock_client.return_value.request.side_effect = (
            httpx.ConnectError("Connection failed")
        )

        with ORSClient() as client:
            with self.assertRaises(RoutingProviderError):
                client.get("/pelias/v1/search")

    @patch("routing.services.client.httpx.Client")
    def test_invalid_json_response(self, mock_client):
        response = Mock(status_code=200)
        response.json.side_effect = ValueError("Invalid JSON")

        mock_client.return_value.request.return_value = response

        with ORSClient() as client:
            with self.assertRaises(RoutingProviderError):
                client.get("/pelias/v1/search")
