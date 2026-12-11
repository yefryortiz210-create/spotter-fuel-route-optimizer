from django.contrib.gis.db import models


class FuelStation(models.Model):
    """Represent a fuel station with its location and price information."""
    external_id = models.CharField(
        max_length=100,
        unique=True,
    )

    name = models.CharField(max_length=255)
    address = models.CharField(max_length=500)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2)

    location = models.PointField(
        srid=4326,
        geography=True,
        spatial_index=True,
    )

    price_per_gallon = models.DecimalField(
        max_digits=8,
        decimal_places=4,
    )

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["state"]),
        ]