
from django.urls import path

from fuel.views import FuelStationListView

from routing.views import (
    HealthView,
    GeocodeView,
    RouteView,
    OptimizeRouteView,
)


app_name = "routing"

urlpatterns = [
    path(
        "health/",
        HealthView.as_view(),
        name="health",
    ),
    path(
        "geocode/",
        GeocodeView.as_view(),
        name="geocode",
    ),
    path(
        "routes/",
        RouteView.as_view(),
        name="route",
    ),
    path(
        "routes/optimize/",
        OptimizeRouteView.as_view(),
        name="optimize-route",
    ),
    path(
        "fuel-stations/",
        FuelStationListView.as_view(),
        name="fuel-stations",
    ),
]
