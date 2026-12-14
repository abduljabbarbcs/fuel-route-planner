import pytest
from django.db import IntegrityError, transaction

from apps.core.geo import Coordinate

from .factories import make_station


def test_coordinate_property_and_str():
    station = make_station(40.0, -100.0, name="BIG RIG STOP", city="Omaha", state="NE")

    assert station.coordinate == Coordinate(40.0, -100.0)
    assert str(station) == "BIG RIG STOP (Omaha, NE)"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "overrides",
    [
        {"price": "0"},
        {"price": "-1.00"},
        {"latitude": 91.0},
        {"latitude": -91.0},
        {"longitude": 181.0},
        {"longitude": -181.0},
    ],
)
def test_database_rejects_impossible_values(overrides):
    values = {"latitude": 40.0, "longitude": -100.0, "price": "3.50", **overrides}

    with pytest.raises(IntegrityError), transaction.atomic():
        make_station(**values).save()


@pytest.mark.django_db
def test_opis_id_is_unique():
    make_station(40.0, -100.0, opis_id=7).save()

    with pytest.raises(IntegrityError), transaction.atomic():
        make_station(41.0, -101.0, opis_id=7).save()
