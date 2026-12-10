from math import isfinite

from django.contrib.gis.measure import D
from django.db.models import QuerySet

from fuel.models import FuelStation
from routing.services.geometry import RouteGeometry


class FuelStationRepository:
    """Retrieve fuel stations for route optimization."""

    def find_near_route(
        self,
        route_geometry: RouteGeometry,
        corridor_miles: float = 2.0,
    ) -> QuerySet[FuelStation]:
        if not isfinite(corridor_miles) or corridor_miles <= 0:
            raise ValueError("Route corridor must be a positive distance.")

        return FuelStation.objects.filter(
            location__dwithin=(
                route_geometry.line,
                D(mi=corridor_miles),
            ),
            price_per_gallon__gt=0,
        ).only(
            "external_id",
            "name",
            "address",
            "city",
            "state",
            "location",
            "price_per_gallon",
        )