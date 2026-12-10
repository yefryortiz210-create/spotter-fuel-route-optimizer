
from time import perf_counter

from fuel.optimizer import FuelOptimizer
from fuel.repositories import FuelStationRepository

from routing.services.client import ORSClient
from routing.services.geocoder import GeocodingService
from routing.services.router import RoutingService
from routing.services.geometry import RouteGeometry


class RoutePlanner:
    """Coordinate route planning and fuel cost optimization."""

    def plan(
        self,
        start,
        finish,
        optimize=False,
        mpg=10,
        max_range_miles=500,
        initial_fuel_gallons=50,
        corridor_miles=2,
    ):
        """Calculate a driving route with optional fuel optimization."""
        started_at = perf_counter()

        # Share a single HTTP client across geocoding and routing services.
        with ORSClient() as client:
            geocoder = GeocodingService(client)
            router = RoutingService(client)

            # Resolve both addresses concurrently.
            start_location, finish_location = (
                geocoder.geocode_pair(
                    start,
                    finish,
                )
            )

            # Retrieve the driving route between the resolved locations.
            route = router.get_route(
                start_location.coordinates,
                finish_location.coordinates,
            )

            external_api_calls = client.request_count

        # Build the base route response.
        result = {
            "start": {
                "label": start_location.label,
                "coordinates": (
                    start_location.coordinates
                ),
            },
            "finish": {
                "label": finish_location.label,
                "coordinates": (
                    finish_location.coordinates
                ),
            },
            "distance_miles": round(
                route.distance_miles, 2
            ),
            "duration_hours": round(
                route.duration_hours, 2
            ),
            "distance_meters": route.distance_meters,
            "duration_seconds": route.duration_seconds,
            "route_geometry": route.geometry,
        }

        # Perform fuel optimization only when requested.
        if optimize:
            stations = []

            # Skip spatial queries when the initial fuel is sufficient.
            if (route.distance_miles > initial_fuel_gallons * mpg):
                geometry = RouteGeometry(
                    route.geometry,
                    route.distance_meters,
                )

                repository = FuelStationRepository()

                # Retrieve candidate stations within the route corridor.
                candidates = repository.find_near_route(
                    geometry,
                    corridor_miles,
                )

                # Process database records in chunks to limit memory usage.
                for station in candidates.iterator(chunk_size=1000):
                    position = geometry.locate_station(
                        station.location.x,
                        station.location.y,
                    )

                    # Exclude stations outside the specified corridor.
                    if (position["distance_from_route_miles"] > corridor_miles):
                        continue

                    # Prepare station data for the optimization algorithm.
                    stations.append({
                        "id": station.external_id,
                        "name": station.name,
                        "address": station.address,
                        "city": station.city,
                        "state": station.state,
                        "coordinates": [
                            station.location.x,
                            station.location.y,
                        ],
                        "price_per_gallon": float(
                            station.price_per_gallon
                        ),
                        "distance_miles": position[
                            "distance_along_route_miles"
                        ],
                        "distance_from_route_miles": (
                            position[
                                "distance_from_route_miles"
                            ]
                        ),
                    })

            # Calculate cost-effective fuel stops and purchase quantities.
            optimizer = FuelOptimizer()

            fuel_plan = optimizer.optimize(
                distance_miles=route.distance_miles,
                stations=stations,
                mpg=mpg,
                max_range_miles=max_range_miles,
                initial_fuel_gallons=(
                    initial_fuel_gallons
                ),
            )

            # Include vehicle specifications for response transparency.
            result["vehicle"] = {
                "mpg": mpg,
                "max_range_miles": max_range_miles,
                "tank_capacity_gallons": (
                    max_range_miles / mpg
                ),
                "initial_fuel_gallons": (
                    initial_fuel_gallons
                ),
            }

             # Expose optimization strategy and current assumptions.
            result["fuel_plan"] = fuel_plan

            result["optimization"] = {
                "candidate_stations": len(stations),
                "strategy": "greedy_fixed_route",
                "corridor_miles": corridor_miles,
                "includes_driving_detours": False,
            }

        # Track external API usage and overall execution time.
        result["metadata"] = {
            "external_api_calls": external_api_calls,
            "execution_time_ms": round(
                (perf_counter() - started_at) * 1000,
                2,
            ),
        }

        return result
