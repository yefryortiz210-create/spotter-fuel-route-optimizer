
from django.test import SimpleTestCase

from fuel.optimizer import FuelOptimizer
from routing.exceptions import FuelOptimizationError


def make_station(name, distance, price):
    """Create a fuel station fixture for optimization tests."""
    return {
        "name": name,
        "distance_miles": distance,
        "price_per_gallon": price,
    }


class FuelOptimizerTests(SimpleTestCase):
    """Test fuel cost optimization and vehicle range constraints."""

    def setUp(self):
        self.optimizer = FuelOptimizer()

    def test_short_route_requires_no_refueling(self):
        result = self.optimizer.optimize(300, [])

        # The initial full tank is sufficient for the entire trip.
        self.assertEqual(result["total_stops"], 0)
        self.assertEqual(result["total_fuel_cost"], 0)
        self.assertAlmostEqual(result["total_fuel_consumed_gallons"], 30)
        self.assertAlmostEqual(result["remaining_fuel_gallons"], 20)

    def test_route_at_maximum_vehicle_range(self):
        result = self.optimizer.optimize(500, [])

        # A full tank should cover exactly 500 miles.
        self.assertEqual(result["total_stops"], 0)
        self.assertEqual(result["total_gallons_purchased"], 0)
        self.assertAlmostEqual(result["remaining_fuel_gallons"], 0)

    def test_zero_distance_route(self):
        result = self.optimizer.optimize(0, [])

        self.assertEqual(result["fuel_stops"], [])
        self.assertEqual(result["total_fuel_cost"], 0)
        self.assertEqual(result["total_fuel_consumed_gallons"], 0)
        self.assertEqual(result["remaining_fuel_gallons"], 50)

    def test_prefers_cheaper_reachable_station(self):
        stations = [
            make_station("Station A", 250, 3.80),
            make_station("Station B", 450, 3.20),
            make_station("Station C", 650, 3.60),
        ]

        result = self.optimizer.optimize(850, stations)

        # Skip the expensive station because Station B is reachable.
        self.assertEqual(result["total_stops"], 1)
        self.assertEqual(result["fuel_stops"][0]["name"], "Station B")
        self.assertAlmostEqual(result["total_gallons_purchased"], 35)
        self.assertAlmostEqual(result["total_fuel_cost"], 112)

    def test_multiple_refueling_stops(self):
        stations = [
            make_station("Station A", 400, 3.00),
            make_station("Station B", 800, 3.00),
            make_station("Station C", 1200, 3.00),
        ]

        result = self.optimizer.optimize(1600, stations)

        # The trip requires 160 gallons, including 50 gallons
        # already available in the initial tank.
        self.assertGreaterEqual(result["total_stops"], 3)
        self.assertAlmostEqual(result["total_gallons_purchased"], 110)
        self.assertAlmostEqual(result["total_fuel_consumed_gallons"], 160)
        self.assertAlmostEqual(result["total_fuel_cost"], 330)

    def test_buys_only_enough_fuel_to_reach_cheaper_station(self):
        stations = [
            make_station("Station A", 400, 4.00),
            make_station("Station B", 700, 3.00),
        ]

        result = self.optimizer.optimize(1000, stations)
        first_stop, second_stop = result["fuel_stops"]

        # Buy the minimum required at Station A and purchase
        # the remaining fuel at the cheaper Station B.
        self.assertAlmostEqual(first_stop["gallons_purchased"], 20)
        self.assertAlmostEqual(second_stop["gallons_purchased"], 30)
        self.assertAlmostEqual(result["total_fuel_cost"], 170)

    def test_partial_initial_fuel(self):
        stations = [
            make_station("Station A", 200, 3.00),
        ]

        result = self.optimizer.optimize(
            distance_miles=400,
            stations=stations,
            initial_fuel_gallons=25,
        )

        # Starting with half a tank requires an additional 15 gallons.
        self.assertAlmostEqual(result["total_gallons_purchased"], 15)
        self.assertAlmostEqual(result["total_fuel_cost"], 45)

    def test_tank_capacity_is_never_exceeded(self):
        stations = [
            make_station("Station A", 300, 3.00),
            make_station("Station B", 600, 3.50),
            make_station("Station C", 900, 4.00),
        ]

        result = self.optimizer.optimize(1200, stations)

        # Every refueling stop must respect the vehicle's fuel constraints.
        for stop in result["fuel_stops"]:
            self.assertGreaterEqual(stop["arrival_fuel_gallons"], 0)
            self.assertLessEqual(stop["departure_fuel_gallons"], 50)
            self.assertGreater(stop["gallons_purchased"], 0)

    def test_unreachable_destination(self):
        # No stations are available beyond the initial vehicle range.
        with self.assertRaises(FuelOptimizationError):
            self.optimizer.optimize(800, [])

    def test_unreachable_first_station(self):
        stations = [
            make_station("Station A", 600, 3.00),
        ]

        with self.assertRaises(FuelOptimizationError):
            self.optimizer.optimize(900, stations)

    def test_insufficient_station_coverage(self):
        stations = [
            make_station("Station A", 400, 3.00),
            make_station("Station B", 1000, 3.00),
        ]

        # The 600-mile gap between stations exceeds the vehicle range.
        with self.assertRaises(FuelOptimizationError):
            self.optimizer.optimize(1200, stations)

    def test_invalid_station_prices_are_ignored(self):
        stations = [
            make_station("Invalid Station A", 200, 0),
            make_station("Invalid Station B", 300, -1),
            make_station("Valid Station", 450, 3.00),
        ]

        result = self.optimizer.optimize(800, stations)

        # Invalid prices must not influence station selection.
        self.assertEqual(result["total_stops"], 1)
        self.assertEqual(result["fuel_stops"][0]["name"], "Valid Station")

    def test_unsorted_stations(self):
        stations = [
            make_station("Station C", 650, 3.60),
            make_station("Station A", 250, 3.80),
            make_station("Station B", 450, 3.20),
        ]

        result = self.optimizer.optimize(850, stations)

        # Station ordering should not affect the optimization result.
        self.assertEqual(result["fuel_stops"][0]["name"], "Station B")
        self.assertAlmostEqual(result["total_fuel_cost"], 112)

    # Vehicle configuration validation

    def test_invalid_fuel_efficiency(self):
        with self.assertRaises(FuelOptimizationError):
            self.optimizer.optimize(500, [], mpg=0)

    def test_invalid_vehicle_range(self):
        with self.assertRaises(FuelOptimizationError):
            self.optimizer.optimize(500, [], max_range_miles=-100)

    def test_initial_fuel_exceeds_tank_capacity(self):
        with self.assertRaises(FuelOptimizationError):
            self.optimizer.optimize(500, [], initial_fuel_gallons=60)

    def test_negative_initial_fuel(self):
        with self.assertRaises(FuelOptimizationError):
            self.optimizer.optimize(500, [], initial_fuel_gallons=-10)
