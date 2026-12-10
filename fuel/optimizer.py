
from routing.exceptions import FuelOptimizationError


class FuelOptimizer:
    """Minimize fuel costs along a fixed driving route."""

    # Tolerance for floating-point comparisons.
    EPSILON = 1e-7

    def optimize(
        self,
        distance_miles,
        stations,
        mpg=10,
        max_range_miles=500,
        initial_fuel_gallons=50,
    ):
        """Calculate cost-effective fuel stops and purchase quantities."""

       

        # Validate vehicle configuration.
        if mpg <= 0 or max_range_miles <= 0:
            raise FuelOptimizationError(
                "Invalid vehicle configuration."
            )
        
        #Calculate maximum fuel tank capacity
        capacity = max_range_miles / mpg
        
        # Ensure the initial fuel level is within tank capacity.
        if not 0 <= initial_fuel_gallons <= capacity:
            raise FuelOptimizationError(
                "Invalid initial fuel level."
            )

        # Exclude invalid stations and sort candidates by their
        # position along the route, followed by fuel price.
        stations = sorted(
            [
                station
                for station in stations
                if (
                    0 <= station["distance_miles"]
                    < distance_miles
                    and station["price_per_gallon"] > 0
                )
            ],
            key=lambda station: (
                station["distance_miles"],
                station["price_per_gallon"],
            ),
        )

        # Initialize vehicle state and optimization results.
        fuel = initial_fuel_gallons
        position = 0.0
        total_cost = 0.0
        stops = []

        for index, station in enumerate(stations):
            station_position = station["distance_miles"]

            remaining_trip = (
                distance_miles - position
            )

            # Stop searching if the remaining fuel is sufficient
            # to reach the destination.
            if (remaining_trip / mpg <= fuel + self.EPSILON):
                break

            # Calculate fuel required to reach the current station.
            travel = station_position - position
            required_fuel = travel / mpg

            # Reject routes with unreachable fuel stations.
            if required_fuel > fuel + self.EPSILON:
                raise FuelOptimizationError(
                    "No reachable fuel station was found."
                )
            
            # Update vehicle position and remaining fuel.
            fuel = max(0, fuel - required_fuel)
            position = station_position

            arrival_fuel = fuel
            price = station["price_per_gallon"]


            # Default strategy: purchase enough fuel to reach
            # the destination or maximize the vehicle's range.

            target_fuel = min(capacity,(distance_miles - position) / mpg)

            # Search for a cheaper station within the maximum range.
            for next_station in stations[index + 1:]:
                gap = (next_station["distance_miles"] - position)

                # Stations beyond the maximum range are unreachable.
                if gap > max_range_miles:
                    break

                # If a cheaper station exists, purchase only
                # enough fuel to reach that station.
                if (next_station["price_per_gallon"] < price):
                    target_fuel = gap / mpg
                    break

            # Purchase only the additional fuel required.
            gallons = max(0.0,target_fuel - fuel)

            # Skip stations where no refueling is necessary.
            if gallons <= self.EPSILON:
                continue

            # Calculate refueling cost and update vehicle fuel.
            cost = gallons * price

            fuel += gallons
            total_cost += cost

            # Record the selected station and refueling details.
            stops.append({
                **station,
                "arrival_fuel_gallons": round(
                    arrival_fuel, 4
                ),
                "departure_fuel_gallons": round(
                    fuel, 4
                ),
                "gallons_purchased": round(
                    gallons, 4
                ),
                "cost": round(cost, 2),
            })

        # Calculate fuel required for the final route segment.
        final_leg = distance_miles - position
        required_fuel = final_leg / mpg

        # Ensure the destination is reachable with remaining fuel.
        if required_fuel > fuel + self.EPSILON:
            raise FuelOptimizationError(
                "The destination cannot be reached "
                "with the available fuel stations."
            )

        fuel = max(0, fuel - required_fuel)

        # Return the fuel plan and aggregated trip statistics.
        return {
            "fuel_stops": stops,
            "total_stops": len(stops),
            "total_fuel_consumed_gallons": round(
                distance_miles / mpg, 4
            ),
            "total_gallons_purchased": round(
                sum(
                    stop["gallons_purchased"]
                    for stop in stops
                ),
                4,
            ),
            "total_fuel_cost": round(
                total_cost, 2
            ),
            "remaining_fuel_gallons": round(
                fuel, 4
            ),
            "currency": "USD",
        }
