
from django.contrib.gis.measure import D

from fuel.models import FuelStation


class FuelStationRepository:
    """Handle spatial queries and fuel station data retrieval."""
    def find_near_route(
        self,
        route_geometry,
        corridor_miles=2,
    ):
        """Retrieve valid fuel stations within a given route corridor."""
        return FuelStation.objects.filter(
            location__dwithin=(
                route_geometry.line,
                D(mi=corridor_miles),
            ),

            # Exclude stations with invalid or zero fuel prices.
            price_per_gallon__gt=0,
        ).only(
            
            # Retrieve only the fields required for fuel optimization.
            "external_id",
            "name",
            "address",
            "city",
            "state",
            "location",
            "price_per_gallon",
        )
