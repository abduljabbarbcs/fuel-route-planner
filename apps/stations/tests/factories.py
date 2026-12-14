from decimal import Decimal
from itertools import count

from apps.stations.models import FuelStation

_ids = count(1)


def make_station(
    latitude: float, longitude: float, price: str = "3.50", **overrides
) -> FuelStation:
    """Build an unsaved ``FuelStation`` with sensible defaults."""
    opis_id = overrides.pop("opis_id", next(_ids))
    defaults = {
        "opis_id": opis_id,
        "name": f"STATION {opis_id}",
        "address": "I-80, EXIT 1",
        "city": "Testville",
        "state": "NE",
        "rack_id": 1,
        "retail_price": Decimal(price),
        "latitude": latitude,
        "longitude": longitude,
    }
    return FuelStation(**{**defaults, **overrides})
