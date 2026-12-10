
from decimal import Decimal
from unittest.mock import patch

from django.contrib.gis.geos import Point
from django.test import override_settings
from django.urls import reverse

from rest_framework import status
from rest_framework.test import APITestCase

from fuel.models import FuelStation
from routing.exceptions import (
    FuelOptimizationError,
    LocationNotFoundError,
    RoutingTimeoutError,
)
from routing.services.geocoder import Location


TEST_CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "api-tests",
    }
}


def sample_route():
    """Return a predictable route response for API tests."""
    return {
        "start": {
            "label": "Chicago, IL",
            "coordinates": [-87.6298, 41.8781],
        },
        "finish": {
            "label": "Dallas, TX",
            "coordinates": [-96.7970, 32.7767],
        },
        "distance_miles": 971.03,
        "duration_hours": 15.8,
        "distance_meters": 1562713.29732,
        "duration_seconds": 56880,
        "route_geometry": {
            "type": "LineString",
            "coordinates": [
                [-87.6298, 41.8781],
                [-96.7970, 32.7767],
            ],
        },
        "metadata": {
            "external_api_calls": 3,
            "execution_time_ms": 250,
        },
    }


@override_settings(CACHES=TEST_CACHES)
class HealthAPITests(APITestCase):
    """Verify application health checks."""

    def test_health_endpoint(self):
        response = self.client.get(reverse("routing:health"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "healthy")
        self.assertEqual(
            response.data["services"]["database"], "healthy"
        )
        self.assertEqual(
            response.data["services"]["cache"], "healthy"
        )


@override_settings(CACHES=TEST_CACHES)
class GeocodeAPITests(APITestCase):
    """Verify geocoding requests and error responses."""

    def setUp(self):
        self.url = reverse("routing:geocode")

    @patch("routing.views.ORSClient")
    @patch("routing.views.GeocodingService")
    def test_valid_address(self, mock_geocoder, mock_client):
        mock_geocoder.return_value.geocode.return_value = Location(
            label="Chicago, IL, USA",
            longitude=-87.6298,
            latitude=41.8781,
            country="USA",
        )

        response = self.client.get(
            self.url, {"address": "Chicago, IL"}
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["country"], "USA")
        self.assertEqual(
            response.data["coordinates"], [-87.6298, 41.8781]
        )

    def test_missing_address(self):
        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    def test_empty_address(self):
        response = self.client.get(self.url, {"address": ""})

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    @patch("routing.views.ORSClient")
    @patch("routing.views.GeocodingService")
    def test_location_not_found(self, mock_geocoder, mock_client):
        mock_geocoder.return_value.geocode.side_effect = (
            LocationNotFoundError("Location not found.")
        )

        response = self.client.get(
            self.url, {"address": "Unknown location"}
        )

        self.assertEqual(
            response.status_code, status.HTTP_404_NOT_FOUND
        )
        self.assertEqual(
            response.data["error"]["code"], "location_not_found"
        )


@override_settings(CACHES=TEST_CACHES)
class RouteAPITests(APITestCase):
    """Test route request validation and response structure."""

    def setUp(self):
        self.url = reverse("routing:route")

        self.payload = {
            "start": "Chicago, IL",
            "finish": "Dallas, TX",
        }

    @patch("routing.views.RoutePlanner.plan")
    def test_valid_route_request(self, mock_plan):
        mock_plan.return_value = sample_route()

        response = self.client.post(
            self.url, self.payload, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertAlmostEqual(response.data["distance_miles"], 971.03)
        self.assertEqual(
            response.data["route_geometry"]["type"], "LineString"
        )

        mock_plan.assert_called_once_with(**self.payload)

    @patch("routing.views.RoutePlanner.plan")
    def test_missing_start_location(self, mock_plan):
        response = self.client.post(
            self.url,
            {"finish": "Dallas, TX"},
            format="json",
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

        # Invalid input must be rejected before reaching the planner.
        mock_plan.assert_not_called()

    def test_missing_finish_location(self):
        response = self.client.post(
            self.url,
            {"start": "Chicago, IL"},
            format="json",
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    def test_blank_locations(self):
        response = self.client.post(
            self.url,
            {"start": "", "finish": ""},
            format="json",
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    def test_get_method_not_allowed(self):
        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    @patch("routing.views.RoutePlanner.plan")
    def test_provider_timeout(self, mock_plan):
        mock_plan.side_effect = RoutingTimeoutError(
            "Routing provider request timed out."
        )

        response = self.client.post(
            self.url, self.payload, format="json"
        )

        self.assertEqual(
            response.status_code, status.HTTP_504_GATEWAY_TIMEOUT
        )


@override_settings(CACHES=TEST_CACHES)
class OptimizeRouteAPITests(APITestCase):
    """Verify fuel optimization requests and vehicle constraints."""

    def setUp(self):
        self.url = reverse("routing:optimize-route")

        self.payload = {
            "start": "Chicago, IL",
            "finish": "Dallas, TX",
        }

    @patch("routing.views.RoutePlanner.plan")
    def test_successful_optimization(self, mock_plan):
        result = sample_route()
        result["fuel_plan"] = {
            "fuel_stops": [
                {
                    "name": "Test Fuel Station",
                    "distance_miles": 480,
                    "price_per_gallon": 3.20,
                    "gallons_purchased": 47.103,
                    "cost": 150.73,
                }
            ],
            "total_stops": 1,
            "total_fuel_cost": 150.73,
        }

        mock_plan.return_value = result

        response = self.client.post(
            self.url, self.payload, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["fuel_plan"]["total_stops"], 1
        )

        # Verify that the view enables optimization and applies defaults.
        mock_plan.assert_called_once_with(
            start="Chicago, IL",
            finish="Dallas, TX",
            optimize=True,
            mpg=10,
            max_range_miles=500,
            initial_fuel_gallons=50,
            corridor_miles=2,
        )

    def test_invalid_initial_fuel(self):
        response = self.client.post(
            self.url,
            {**self.payload, "initial_fuel_gallons": 60},
            format="json",
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    def test_negative_initial_fuel(self):
        response = self.client.post(
            self.url,
            {**self.payload, "initial_fuel_gallons": -1},
            format="json",
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    def test_invalid_fuel_efficiency(self):
        response = self.client.post(
            self.url,
            {**self.payload, "mpg": 0},
            format="json",
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    def test_invalid_vehicle_range(self):
        response = self.client.post(
            self.url,
            {**self.payload, "max_range_miles": 600},
            format="json",
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    def test_invalid_corridor(self):
        response = self.client.post(
            self.url,
            {**self.payload, "corridor_miles": -2},
            format="json",
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    @patch("routing.views.RoutePlanner.plan")
    def test_unreachable_destination(self, mock_plan):
        mock_plan.side_effect = FuelOptimizationError(
            "The destination cannot be reached."
        )

        response = self.client.post(
            self.url, self.payload, format="json"
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(
            response.data["error"]["code"],
            "fuel_optimization_error",
        )


class FuelStationAPITests(APITestCase):
    """Test fuel station filtering, sorting and pagination."""

    @classmethod
    def setUpTestData(cls):
        # Create independent fixtures in the temporary test database.
        stations = [
            ("1", "Station A", "TX", "3.80", -96.8, 32.7),
            ("2", "Station B", "TX", "3.20", -97.0, 32.8),
            ("3", "Station C", "IL", "3.50", -87.6, 41.8),
        ]

        for station_id, name, state, price, lng, lat in stations:
            FuelStation.objects.create(
                external_id=station_id,
                name=name,
                address="100 Test Street",
                city="Dallas" if state == "TX" else "Chicago",
                state=state,
                location=Point(lng, lat, srid=4326),
                price_per_gallon=Decimal(price),
            )

    def setUp(self):
        self.url = reverse("routing:fuel-stations")

    def test_list_stations(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 3)

    def test_filter_by_state(self):
        response = self.client.get(self.url, {"state": "TX"})

        self.assertEqual(response.data["count"], 2)

        for station in response.data["results"]:
            self.assertEqual(station["state"], "TX")

    def test_state_filter_is_normalized(self):
        response = self.client.get(self.url, {"state": " tx "})

        self.assertEqual(response.data["count"], 2)

    def test_stations_are_sorted_by_price(self):
        response = self.client.get(self.url)
        stations = response.data["results"]

        prices = [
            Decimal(station["price_per_gallon"])
            for station in stations
        ]

        self.assertEqual(prices, sorted(prices))

    def test_pagination(self):
        response = self.client.get(self.url, {"page_size": 1})

        self.assertEqual(response.data["count"], 3)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertIsNotNone(response.data["next"])

    def test_empty_state_results(self):
        response = self.client.get(self.url, {"state": "CA"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["results"], [])

    def test_coordinates_are_serialized_correctly(self):
        response = self.client.get(self.url)

        station = response.data["results"][0]

        # The cheapest station should appear first in GeoJSON order.
        self.assertEqual(station["external_id"], "2")
        self.assertEqual(station["coordinates"], [-97.0, 32.8])

from decimal import Decimal
from unittest.mock import patch

from django.contrib.gis.geos import Point
from django.test import override_settings
from django.urls import reverse

from rest_framework import status
from rest_framework.test import APITestCase

from fuel.models import FuelStation
from routing.exceptions import (
    FuelOptimizationError,
    LocationNotFoundError,
    RoutingTimeoutError,
)
from routing.services.geocoder import Location


TEST_CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "api-tests",
    }
}


def sample_route():
    """Return a predictable route response for API tests."""
    return {
        "start": {
            "label": "Chicago, IL",
            "coordinates": [-87.6298, 41.8781],
        },
        "finish": {
            "label": "Dallas, TX",
            "coordinates": [-96.7970, 32.7767],
        },
        "distance_miles": 971.03,
        "duration_hours": 15.8,
        "distance_meters": 1562713.29732,
        "duration_seconds": 56880,
        "route_geometry": {
            "type": "LineString",
            "coordinates": [
                [-87.6298, 41.8781],
                [-96.7970, 32.7767],
            ],
        },
        "metadata": {
            "external_api_calls": 3,
            "execution_time_ms": 250,
        },
    }


@override_settings(CACHES=TEST_CACHES)
class HealthAPITests(APITestCase):
    """Verify application health checks."""

    def test_health_endpoint(self):
        response = self.client.get(reverse("routing:health"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "healthy")
        self.assertEqual(
            response.data["services"]["database"], "healthy"
        )
        self.assertEqual(
            response.data["services"]["cache"], "healthy"
        )


@override_settings(CACHES=TEST_CACHES)
class GeocodeAPITests(APITestCase):
    """Verify geocoding requests and error responses."""

    def setUp(self):
        self.url = reverse("routing:geocode")

    @patch("routing.views.ORSClient")
    @patch("routing.views.GeocodingService")
    def test_valid_address(self, mock_geocoder, mock_client):
        mock_geocoder.return_value.geocode.return_value = Location(
            label="Chicago, IL, USA",
            longitude=-87.6298,
            latitude=41.8781,
            country="USA",
        )

        response = self.client.get(
            self.url, {"address": "Chicago, IL"}
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["country"], "USA")
        self.assertEqual(
            response.data["coordinates"], [-87.6298, 41.8781]
        )

    def test_missing_address(self):
        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    def test_empty_address(self):
        response = self.client.get(self.url, {"address": ""})

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    @patch("routing.views.ORSClient")
    @patch("routing.views.GeocodingService")
    def test_location_not_found(self, mock_geocoder, mock_client):
        mock_geocoder.return_value.geocode.side_effect = (
            LocationNotFoundError("Location not found.")
        )

        response = self.client.get(
            self.url, {"address": "Unknown location"}
        )

        self.assertEqual(
            response.status_code, status.HTTP_404_NOT_FOUND
        )
        self.assertEqual(
            response.data["error"]["code"], "location_not_found"
        )


@override_settings(CACHES=TEST_CACHES)
class RouteAPITests(APITestCase):
    """Test route request validation and response structure."""

    def setUp(self):
        self.url = reverse("routing:route")

        self.payload = {
            "start": "Chicago, IL",
            "finish": "Dallas, TX",
        }

    @patch("routing.views.RoutePlanner.plan")
    def test_valid_route_request(self, mock_plan):
        mock_plan.return_value = sample_route()

        response = self.client.post(
            self.url, self.payload, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertAlmostEqual(response.data["distance_miles"], 971.03)
        self.assertEqual(
            response.data["route_geometry"]["type"], "LineString"
        )

        mock_plan.assert_called_once_with(**self.payload)

    @patch("routing.views.RoutePlanner.plan")
    def test_missing_start_location(self, mock_plan):
        response = self.client.post(
            self.url,
            {"finish": "Dallas, TX"},
            format="json",
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

        # Invalid input must be rejected before reaching the planner.
        mock_plan.assert_not_called()

    def test_missing_finish_location(self):
        response = self.client.post(
            self.url,
            {"start": "Chicago, IL"},
            format="json",
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    def test_blank_locations(self):
        response = self.client.post(
            self.url,
            {"start": "", "finish": ""},
            format="json",
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    def test_get_method_not_allowed(self):
        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    @patch("routing.views.RoutePlanner.plan")
    def test_provider_timeout(self, mock_plan):
        mock_plan.side_effect = RoutingTimeoutError(
            "Routing provider request timed out."
        )

        response = self.client.post(
            self.url, self.payload, format="json"
        )

        self.assertEqual(
            response.status_code, status.HTTP_504_GATEWAY_TIMEOUT
        )


@override_settings(CACHES=TEST_CACHES)
class OptimizeRouteAPITests(APITestCase):
    """Verify fuel optimization requests and vehicle constraints."""

    def setUp(self):
        self.url = reverse("routing:optimize-route")

        self.payload = {
            "start": "Chicago, IL",
            "finish": "Dallas, TX",
        }

    @patch("routing.views.RoutePlanner.plan")
    def test_successful_optimization(self, mock_plan):
        result = sample_route()
        result["fuel_plan"] = {
            "fuel_stops": [
                {
                    "name": "Test Fuel Station",
                    "distance_miles": 480,
                    "price_per_gallon": 3.20,
                    "gallons_purchased": 47.103,
                    "cost": 150.73,
                }
            ],
            "total_stops": 1,
            "total_fuel_cost": 150.73,
        }

        mock_plan.return_value = result

        response = self.client.post(
            self.url, self.payload, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["fuel_plan"]["total_stops"], 1
        )

        # Verify that the view enables optimization and applies defaults.
        mock_plan.assert_called_once_with(
            start="Chicago, IL",
            finish="Dallas, TX",
            optimize=True,
            mpg=10,
            max_range_miles=500,
            initial_fuel_gallons=50,
            corridor_miles=2,
        )

    def test_invalid_initial_fuel(self):
        response = self.client.post(
            self.url,
            {**self.payload, "initial_fuel_gallons": 60},
            format="json",
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    def test_negative_initial_fuel(self):
        response = self.client.post(
            self.url,
            {**self.payload, "initial_fuel_gallons": -1},
            format="json",
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    def test_invalid_fuel_efficiency(self):
        response = self.client.post(
            self.url,
            {**self.payload, "mpg": 0},
            format="json",
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    def test_invalid_vehicle_range(self):
        response = self.client.post(
            self.url,
            {**self.payload, "max_range_miles": 600},
            format="json",
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    def test_invalid_corridor(self):
        response = self.client.post(
            self.url,
            {**self.payload, "corridor_miles": -2},
            format="json",
        )

        self.assertEqual(
            response.status_code, status.HTTP_400_BAD_REQUEST
        )

    @patch("routing.views.RoutePlanner.plan")
    def test_unreachable_destination(self, mock_plan):
        mock_plan.side_effect = FuelOptimizationError(
            "The destination cannot be reached."
        )

        response = self.client.post(
            self.url, self.payload, format="json"
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(
            response.data["error"]["code"],
            "fuel_optimization_error",
        )


class FuelStationAPITests(APITestCase):
    """Test fuel station filtering, sorting and pagination."""

    @classmethod
    def setUpTestData(cls):
        # Create independent fixtures in the temporary test database.
        stations = [
            ("1", "Station A", "TX", "3.80", -96.8, 32.7),
            ("2", "Station B", "TX", "3.20", -97.0, 32.8),
            ("3", "Station C", "IL", "3.50", -87.6, 41.8),
        ]

        for station_id, name, state, price, lng, lat in stations:
            FuelStation.objects.create(
                external_id=station_id,
                name=name,
                address="100 Test Street",
                city="Dallas" if state == "TX" else "Chicago",
                state=state,
                location=Point(lng, lat, srid=4326),
                price_per_gallon=Decimal(price),
            )

    def setUp(self):
        self.url = reverse("routing:fuel-stations")

    def test_list_stations(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 3)

    def test_filter_by_state(self):
        response = self.client.get(self.url, {"state": "TX"})

        self.assertEqual(response.data["count"], 2)

        for station in response.data["results"]:
            self.assertEqual(station["state"], "TX")

    def test_state_filter_is_normalized(self):
        response = self.client.get(self.url, {"state": " tx "})

        self.assertEqual(response.data["count"], 2)

    def test_stations_are_sorted_by_price(self):
        response = self.client.get(self.url)
        stations = response.data["results"]

        prices = [
            Decimal(station["price_per_gallon"])
            for station in stations
        ]

        self.assertEqual(prices, sorted(prices))

    def test_pagination(self):
        response = self.client.get(self.url, {"page_size": 1})

        self.assertEqual(response.data["count"], 3)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertIsNotNone(response.data["next"])

    def test_empty_state_results(self):
        response = self.client.get(self.url, {"state": "CA"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["results"], [])

    def test_coordinates_are_serialized_correctly(self):
        response = self.client.get(self.url)

        station = response.data["results"][0]

        # The cheapest station should appear first in GeoJSON order.
        self.assertEqual(station["external_id"], "2")
        self.assertEqual(station["coordinates"], [-97.0, 32.8])
