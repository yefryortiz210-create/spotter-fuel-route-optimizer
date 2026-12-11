import logging
import hashlib
import json

from django.conf import settings
from django.core.cache import cache

from math import isfinite
from time import perf_counter

from fuel.optimizer import FuelOptimizer
from fuel.repositories import FuelStationRepository

from routing.exceptions import FuelOptimizationError
from routing.services.client import ORSClient
from routing.services.geocoder import GeocodingService
from routing.services.geometry import RouteGeometry
from routing.services.router import DrivingRoute, RoutingService
from redis.exceptions import LockError
from routing.exceptions import RoutingProviderError

logger = logging.getLogger(__name__)


class RoutePlanner:
    """Coordinate route planning and fuel optimization."""

    STATION_CHUNK_SIZE = 1000

    @staticmethod
    def _candidate_cache_key(route, corridor_miles):
        payload = {
            "geometry": route.geometry,
            "distance": route.distance_meters,
            "corridor": corridor_miles,
        }

        serialized = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
        )

        digest = hashlib.sha256(
            serialized.encode("utf-8")
        ).hexdigest()

        return f"route-candidates:v1:{digest}"


    @staticmethod
    def _build_station(station, position):
        return {
            "id": station.external_id,
            "name": station.name,
            "address": station.address,
            "city": station.city,
            "state": station.state,
            "coordinates": position["coordinates"],
            "price_per_gallon": float(station.price_per_gallon),
            "distance_miles": position["distance_along_route_miles"],
            "distance_from_route_miles": (
                position["distance_from_route_miles"]
            ),
        }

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
        cache_key = self._candidate_cache_key(
            route,
            corridor_miles,
        )

        if cache.get(cache_key) is not None:
            return self._collect_stations_cached(
                route,
                corridor_miles,
            )

        # Prevent concurrent requests from rebuilding the same cache.
        lock = cache.lock(
            f"{cache_key}:lock",
            timeout=30,
            blocking_timeout=5,
        )

        try:
            with lock:
                return self._collect_stations_cached(
                    route,
                    corridor_miles,
                )
        except LockError as exc:
            raise RoutingProviderError(
                "Route processing is temporarily busy. Please retry."
            ) from exc
    
    def _collect_stations_cached(
        self,
        route: DrivingRoute,
        corridor_miles: float,
    ) -> list[dict]:

        started_at = perf_counter()
        repository = FuelStationRepository()

        cache_key = self._candidate_cache_key(
            route,
            corridor_miles,
        )

        cached = cache.get(cache_key)

        if cached is not None:
            records = {
                station.external_id: station
                for station in repository.find_by_ids(cached.keys())
            }

            # Rebuild the cache if a known station was removed or relocated.
            valid = all(
                station_id in records
                and [
                    records[station_id].location.x,
                    records[station_id].location.y,
                ] == position["coordinates"]
                for station_id, position in cached.items()
            )

            if valid:
                stations = [
                    self._build_station(
                        records[station_id],
                        position,
                    )
                    for station_id, position in cached.items()
                    if records[station_id].price_per_gallon > 0
                ]

                logger.debug(
                    "Candidate cache hit: stations=%d, elapsed=%.2f ms",
                    len(stations),
                    (perf_counter() - started_at) * 1000,
                )

                return stations

        geometry = RouteGeometry(
            route.geometry,
            route.distance_meters,
        )

        candidates = list(
            repository.find_near_route(
                geometry,
                corridor_miles,
            ).iterator(chunk_size=self.STATION_CHUNK_SIZE)
        )

        coordinates = [
            (station.location.x, station.location.y)
            for station in candidates
        ]

        positions = geometry.locate_stations(coordinates)

        stations = []
        cached_positions = {}

        for station, coordinate, position in zip(
            candidates,
            coordinates,
            positions,
        ):
            if position["distance_from_route_miles"] > corridor_miles:
                continue

            candidate = {
                "coordinates": list(coordinate),
                "distance_along_route_miles": (
                    position["distance_along_route_miles"]
                ),
                "distance_from_route_miles": (
                    position["distance_from_route_miles"]
                ),
            }

            cached_positions[station.external_id] = candidate

            stations.append(
                self._build_station(station, candidate)
            )

        cache.set(
            cache_key,
            cached_positions,
            timeout=settings.ROUTE_CANDIDATE_CACHE_TTL,
        )

        logger.debug(
            "Candidate cache miss: stations=%d, elapsed=%.2f ms",
            len(stations),
            (perf_counter() - started_at) * 1000,
        )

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