
from rest_framework import serializers
from rest_framework.generics import ListAPIView
from rest_framework.pagination import PageNumberPagination

from fuel.models import FuelStation


class FuelStationSerializer(
    serializers.ModelSerializer
):
    """Serialize fuel station records for API responses."""

    # Expose geographic coordinates as a custom read-only field.
    coordinates = serializers.SerializerMethodField()

    class Meta:
        model = FuelStation

        # Define the fields exposed through the API.
        fields = [
            "external_id",
            "name",
            "address",
            "city",
            "state",
            "coordinates",
            "price_per_gallon",
            "updated_at",
        ]

    def get_coordinates(self, instance):
        """Return station coordinates in GeoJSON order."""
        return [
            instance.location.x,
            instance.location.y,
        ]


class FuelStationPagination(PageNumberPagination):
    """Control pagination for fuel station responses."""

    # Default number of stations returned per page.
    page_size = 50

    # Allow clients to customize the page size.
    page_size_query_param = "page_size"

    # Limit response size to prevent excessive resource usage.
    max_page_size = 200


class FuelStationListView(ListAPIView):
    """Provide a read-only API for browsing fuel stations."""

    serializer_class = FuelStationSerializer
    pagination_class = FuelStationPagination

    def get_queryset(self):
        """Retrieve, filter, and sort fuel station records."""


        queryset = FuelStation.objects.all()

        # Retrieve the optional state filter from query parameters.
        state = self.request.query_params.get("state")

        # Normalize the state abbreviation before filtering.
        if state:
            queryset = queryset.filter(
                state=state.strip().upper(),
            )

        # Sort stations by ascending fuel price.
        # Use the unique external ID for deterministic pagination.
        return queryset.order_by(
            "price_per_gallon",
            "external_id",
        )
