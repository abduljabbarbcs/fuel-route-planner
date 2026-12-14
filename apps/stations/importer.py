"""Load the fuel price CSV into the database, geocoding each station by city."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.db import transaction

from apps.core.gazetteer import Gazetteer

from .index import get_station_index
from .models import FuelStation


@dataclass(frozen=True)
class ImportReport:
    rows_read: int
    imported: int
    duplicates: int
    outside_usa: int
    ungeocoded: int


def _parse_row(row: dict[str, str], line_number: int) -> FuelStation:
    try:
        price = Decimal(row["Retail Price"].strip())
        if not price.is_finite() or price <= 0:
            raise ValueError("price must be a positive number")
        return FuelStation(
            opis_id=int(row["OPIS Truckstop ID"]),
            name=row["Truckstop Name"].strip(),
            address=row["Address"].strip(),
            city=row["City"].strip(),
            state=row["State"].strip().upper(),
            rack_id=int(row["Rack ID"]),
            retail_price=price,
        )
    except (KeyError, ValueError, InvalidOperation, AttributeError) as error:
        raise ValueError(f"Invalid fuel price row on line {line_number}: {row!r}") from error


def import_fuel_stations(csv_path: Path, gazetteer: Gazetteer) -> ImportReport:
    """Replace all stored stations with the contents of ``csv_path``.

    * The file lists some stations several times with different prices; the cheapest
      row per OPIS id wins.
    * Stations outside the USA (the file includes Canadian provinces) are skipped.
    * Stations whose city is not in the gazetteer cannot be placed on a map and are skipped.
    """
    cheapest: dict[int, FuelStation] = {}
    rows_read = duplicates = outside_usa = ungeocoded = 0

    with Path(csv_path).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            rows_read += 1
            station = _parse_row(row, reader.line_num)
            if not gazetteer.has_state(station.state):
                outside_usa += 1
                continue
            coordinate = gazetteer.lookup(station.city, station.state)
            if coordinate is None:
                ungeocoded += 1
                continue
            station.latitude, station.longitude = coordinate
            existing = cheapest.get(station.opis_id)
            if existing is not None:
                duplicates += 1
                if existing.retail_price <= station.retail_price:
                    continue
            cheapest[station.opis_id] = station

    with transaction.atomic():
        FuelStation.objects.all().delete()
        FuelStation.objects.bulk_create(cheapest.values(), batch_size=1000)
    get_station_index.cache_clear()

    return ImportReport(
        rows_read=rows_read,
        imported=len(cheapest),
        duplicates=duplicates,
        outside_usa=outside_usa,
        ungeocoded=ungeocoded,
    )
