from django.contrib.gis.measure import D

from fuel.models import FuelStation


class FuelStationRepository:
    """Retrieve fuel stations for route optimization."""

    FIELDS = (
        "external_id",
        "name",
        "address",
        "city",
        "state",
        "location",
        "price_per_gallon",
    )

    def find_near_route(self, route_geometry, corridor_miles=2):
        return FuelStation.objects.filter(
            location__dwithin=(
                route_geometry.line,
                D(mi=corridor_miles),
            ),
            price_per_gallon__gt=0,
        ).only(*self.FIELDS)

    def find_by_ids(self, station_ids):
        """Retrieve current station records without a spatial query."""
        return FuelStation.objects.filter(
            external_id__in=station_ids,
        ).only(*self.FIELDS)