from math import isfinite

from routing.exceptions import FuelOptimizationError


class FuelOptimizer:
    """Minimize fuel purchase costs along a fixed driving route."""

    EPSILON = 1e-7

    def optimize(
        self,
        distance_miles: float,
        stations: list[dict],
        mpg: float = 10,
        max_range_miles: float = 500,
        initial_fuel_gallons: float = 50,
    ) -> dict:
        if not isfinite(distance_miles) or distance_miles < 0:
            raise FuelOptimizationError("Invalid route distance.")

        if (
            not isfinite(mpg)
            or not isfinite(max_range_miles)
            or mpg <= 0
            or max_range_miles <= 0
        ):
            raise FuelOptimizationError("Invalid vehicle configuration.")

        capacity = max_range_miles / mpg

        if (
            not isfinite(capacity)
            or not isfinite(initial_fuel_gallons)
            or not 0 <= initial_fuel_gallons <= capacity
        ):
            raise FuelOptimizationError("Invalid initial fuel level.")

        fuel = initial_fuel_gallons
        position = 0.0
        total_cost = 0.0
        total_purchased = 0.0
        stops = []

        total_consumption = distance_miles / mpg

        if total_consumption <= fuel + self.EPSILON:
            return self._build_result(
                stops=[],
                consumed=total_consumption,
                purchased=0.0,
                cost=0.0,
                remaining=max(0.0, fuel - total_consumption),
            )

        stations = sorted(
            (
                station
                for station in stations
                if (
                    isfinite(station["distance_miles"])
                    and isfinite(station["price_per_gallon"])
                    and 0 <= station["distance_miles"] < distance_miles
                    and station["price_per_gallon"] > 0
                )
            ),
            key=lambda station: (
                station["distance_miles"],
                station["price_per_gallon"],
            ),
        )

        cheaper_stations = self._next_cheaper_stations(stations)

        for index, station in enumerate(stations):
            if (distance_miles - position) / mpg <= fuel + self.EPSILON:
                break

            station_position = station["distance_miles"]
            required_fuel = (station_position - position) / mpg

            if required_fuel > fuel + self.EPSILON:
                raise FuelOptimizationError(
                    "No reachable fuel station was found."
                )

            fuel = max(0.0, fuel - required_fuel)
            position = station_position

            arrival_fuel = fuel
            price = float(station["price_per_gallon"])

            target_fuel = min(
                capacity,
                (distance_miles - position) / mpg,
            )

            cheaper_index = cheaper_stations[index]

            if cheaper_index is not None:
                gap = (
                    stations[cheaper_index]["distance_miles"] - position
                )

                if gap <= max_range_miles:
                    target_fuel = min(capacity, gap / mpg)

            gallons = max(0.0, target_fuel - fuel)

            if gallons <= self.EPSILON:
                continue

            cost = gallons * price

            fuel += gallons
            total_cost += cost
            total_purchased += gallons

            stops.append({
                **station,
                "arrival_fuel_gallons": round(arrival_fuel, 4),
                "departure_fuel_gallons": round(fuel, 4),
                "gallons_purchased": round(gallons, 4),
                "cost": round(cost, 2),
            })

        required_fuel = (distance_miles - position) / mpg

        if required_fuel > fuel + self.EPSILON:
            raise FuelOptimizationError(
                "The destination cannot be reached "
                "with the available fuel stations."
            )

        return self._build_result(
            stops=stops,
            consumed=total_consumption,
            purchased=total_purchased,
            cost=total_cost,
            remaining=max(0.0, fuel - required_fuel),
        )

    @staticmethod
    def _next_cheaper_stations(stations: list[dict]) -> list[int | None]:
        """Find the next strictly cheaper station in linear time."""

        result = [None] * len(stations)
        stack = []

        for index, station in enumerate(stations):
            price = station["price_per_gallon"]

            while stack and stations[stack[-1]]["price_per_gallon"] > price:
                result[stack.pop()] = index

            stack.append(index)

        return result

    @staticmethod
    def _build_result(
        stops: list[dict],
        consumed: float,
        purchased: float,
        cost: float,
        remaining: float,
    ) -> dict:
        return {
            "fuel_stops": stops,
            "total_stops": len(stops),
            "total_fuel_consumed_gallons": round(consumed, 4),
            "total_gallons_purchased": round(purchased, 4),
            "total_fuel_cost": round(cost, 2),
            "remaining_fuel_gallons": round(remaining, 4),
            "currency": "USD",
        }