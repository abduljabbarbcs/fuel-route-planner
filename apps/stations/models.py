from django.db import models

from apps.core.geo import Coordinate


class FuelStation(models.Model):
    """A truck stop and its retail fuel price, geocoded to its city."""

    opis_id = models.PositiveIntegerField(unique=True)
    name = models.CharField(max_length=255)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2)
    rack_id = models.PositiveIntegerField()
    retail_price = models.DecimalField(max_digits=10, decimal_places=8, help_text="USD per gallon")
    latitude = models.FloatField()
    longitude = models.FloatField()

    class Meta:
        ordering = ["opis_id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(retail_price__gt=0), name="fuelstation_price_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(latitude__gte=-90, latitude__lte=90),
                name="fuelstation_latitude_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(longitude__gte=-180, longitude__lte=180),
                name="fuelstation_longitude_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.city}, {self.state})"

    @property
    def coordinate(self) -> Coordinate:
        return Coordinate(self.latitude, self.longitude)
