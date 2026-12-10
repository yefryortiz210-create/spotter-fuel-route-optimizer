import logging

from math import isfinite
from time import perf_counter

from fuel.optimizer import FuelOptimizer
from fuel.repositories import FuelStationRepository

from routing.exceptions import FuelOptimizationError
from routing.services.client import ORSClient
from routing.services.geocoder import GeocodingService
from routing.services.geometry import RouteGeometry
from routing.services.router import DrivingRoute, RoutingService


logger = logging.getLogger(__name__)


class RoutePlanner:
    """Coordinate route planning and fuel optimization."""

    STATION_CHUNK_SIZE = 1000

    def plan(
        self,
        start: str,
        finish: str,
        optimize: bool = False,
        mpg: float = 10,
        max_range_miles: float = 500,
        initial_fuel_gallons: float = 50,
        corridor_miles: float = 2,
    ) -> dict:
        started_at = perf_counter()

        if optimize:
            self._validate_configuration(
                mpg,
                max_range_miles,
                initial_fuel_gallons,
                corridor_miles,
            )

        with ORSClient() as client:
            geocoder = GeocodingService(client)
            router = RoutingService(client)

            start_location, finish_location = geocoder.geocode_pair(
                start, finish
            )

            geocoding_ms = (perf_counter() - started_at) * 1000
            routing_started = perf_counter()

            route = router.get_route(
                start_location.coordinates,
                finish_location.coordinates,
            )

            routing_ms = (perf_counter() - routing_started) * 1000
            external_api_calls = client.request_count

        result = {
            "start": {
                "label": start_location.label,
                "coordinates": start_location.coordinates,
            },
            "finish": {
                "label": finish_location.label,
                "coordinates": finish_location.coordinates,
            },
            "distance_miles": round(route.distance_miles, 2),
            "duration_hours": round(route.duration_hours, 2),
            "distance_meters": route.distance_meters,
            "duration_seconds": route.duration_seconds,
            "route_geometry": route.geometry,
        }

        if optimize:
            result.update(
                self._optimize_route(
                    route,
                    mpg,
                    max_range_miles,
                    initial_fuel_gallons,
                    corridor_miles,
                )
            )

        execution_time_ms = round(
            (perf_counter() - started_at) * 1000, 2
        )

        result["metadata"] = {
            "external_api_calls": external_api_calls,
            "execution_time_ms": execution_time_ms,
        }

        logger.info(
            "Route planned: distance=%.2f mi, optimized=%s, "
            "external_calls=%d, geocoding=%.2f ms, "
            "routing=%.2f ms, total=%.2f ms",
            route.distance_miles,
            optimize,
            external_api_calls,
            geocoding_ms,
            routing_ms,
            execution_time_ms,
        )

        return result

    def _optimize_route(
        self,
        route: DrivingRoute,
        mpg: float,
        max_range_miles: float,
        initial_fuel_gallons: float,
        corridor_miles: float,
    ) -> dict:
        started_at = perf_counter()
        stations = []

        # Avoid spatial processing when the initial fuel is sufficient.
        if (
            route.distance_miles / mpg
            > initial_fuel_gallons + FuelOptimizer.EPSILON
        ):
            stations = self._collect_stations(route, corridor_miles)

        station_search_ms = (perf_counter() - started_at) * 1000
        optimization_started = perf_counter()

        fuel_plan = FuelOptimizer().optimize(
            distance_miles=route.distance_miles,
            stations=stations,
            mpg=mpg,
            max_range_miles=max_range_miles,
            initial_fuel_gallons=initial_fuel_gallons,
        )

        logger.debug(
            "Fuel optimization: candidates=%d, stops=%d, "
            "station_search=%.2f ms, optimization=%.2f ms",
            len(stations),
            fuel_plan["total_stops"],
            station_search_ms,
            (perf_counter() - optimization_started) * 1000,
        )

        return {
            "vehicle": {
                "mpg": mpg,
                "max_range_miles": max_range_miles,
                "tank_capacity_gallons": max_range_miles / mpg,
                "initial_fuel_gallons": initial_fuel_gallons,
            },
            "fuel_plan": fuel_plan,
            "optimization": {
                "candidate_stations": len(stations),
                "strategy": "greedy_fixed_route",
                "corridor_miles": corridor_miles,
                "includes_driving_detours": False,
            },
        }

    def _collect_stations(
        self,
        route: DrivingRoute,
        corridor_miles: float,
    ) -> list[dict]:
        geometry = RouteGeometry(
            route.geometry,
            route.distance_meters,
        )

        candidates = FuelStationRepository().find_near_route(
            geometry,
            corridor_miles,
        )

        stations = []

        for station in candidates.iterator(
            chunk_size=self.STATION_CHUNK_SIZE
        ):
            longitude, latitude = station.location.coords

            position = geometry.locate_station(
                longitude,
                latitude,
            )

            if position["distance_from_route_miles"] > corridor_miles:
                continue

            stations.append({
                "id": station.external_id,
                "name": station.name,
                "address": station.address,
                "city": station.city,
                "state": station.state,
                "coordinates": [longitude, latitude],
                "price_per_gallon": float(station.price_per_gallon),
                "distance_miles": position["distance_along_route_miles"],
                "distance_from_route_miles": (
                    position["distance_from_route_miles"]
                ),
            })

        return stations

    @staticmethod
    def _validate_configuration(
        mpg: float,
        max_range_miles: float,
        initial_fuel_gallons: float,
        corridor_miles: float,
    ) -> None:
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

        if not isfinite(corridor_miles) or not 0.1 <= corridor_miles <= 10:
            raise FuelOptimizationError("Invalid route corridor.")