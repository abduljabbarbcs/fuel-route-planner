from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import CommandError, call_command

from apps.core.gazetteer import Gazetteer
from apps.stations.importer import import_fuel_stations
from apps.stations.index import get_station_index
from apps.stations.models import FuelStation

HEADER = "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"
ROWS = (
    '7,WOODSHED OF BIG CABIN,"I-44, EXIT 283 & US-69",Big Cabin,OK,307,3.00733333\n'
    '20,PILOT TRAVEL CENTER #1243,"I-8, EXIT 119 & SR-85",Gila Bend,AZ,930,3.899\n'
    '20,PILOT #1243,"I-8, EXIT 119 & SR-85",Gila Bend,AZ,930,3.799\n'
    "79,DELAWARE TRUCK PLAZA,US-13 & US-40,New Castle                    ,DE,243,3.249\n"
    "500,HUSKY TRAVEL CENTRE,HWY 401,London,ON,1,4.10\n"
    "600,MYSTERY FUEL,SR-1,Nowhereville,OK,307,2.50\n"
)


@pytest.fixture
def gazetteer(tmp_path):
    path = tmp_path / "places.csv"
    path.write_text(
        "name,state,latitude,longitude\n"
        "Big Cabin,OK,36.5384,-95.2214\n"
        "Gila Bend,AZ,32.9478,-112.7168\n"
        "New Castle,DE,39.6620,-75.5663\n",
        encoding="utf-8",
    )
    return Gazetteer.from_csv(path)


@pytest.fixture
def csv_path(tmp_path):
    path = tmp_path / "fuel.csv"
    path.write_text(HEADER + ROWS, encoding="utf-8")
    return path


@pytest.mark.django_db
class TestImportFuelStations:
    def test_imports_geocoded_us_stations(self, csv_path, gazetteer):
        import_fuel_stations(csv_path, gazetteer)

        station = FuelStation.objects.get(opis_id=7)
        assert station.name == "WOODSHED OF BIG CABIN"
        assert station.address == "I-44, EXIT 283 & US-69"
        assert (station.city, station.state, station.rack_id) == ("Big Cabin", "OK", 307)
        assert station.retail_price == Decimal("3.00733333")
        assert (station.latitude, station.longitude) == (36.5384, -95.2214)

    def test_keeps_the_cheapest_row_for_a_duplicated_station_id(self, csv_path, gazetteer):
        import_fuel_stations(csv_path, gazetteer)

        station = FuelStation.objects.get(opis_id=20)
        assert station.retail_price == Decimal("3.799")
        assert station.name == "PILOT #1243"

    def test_strips_padding_from_text_columns(self, csv_path, gazetteer):
        import_fuel_stations(csv_path, gazetteer)

        assert FuelStation.objects.get(opis_id=79).city == "New Castle"

    def test_skips_stations_outside_the_usa_and_ungeocodable_ones(self, csv_path, gazetteer):
        import_fuel_stations(csv_path, gazetteer)

        assert set(FuelStation.objects.values_list("opis_id", flat=True)) == {7, 20, 79}

    def test_reports_what_happened_to_every_row(self, csv_path, gazetteer):
        report = import_fuel_stations(csv_path, gazetteer)

        assert report.rows_read == 6
        assert report.imported == 3
        assert report.duplicates == 1
        assert report.outside_usa == 1
        assert report.ungeocoded == 1

    def test_is_idempotent_and_replaces_previous_data(self, csv_path, gazetteer):
        import_fuel_stations(csv_path, gazetteer)
        csv_path.write_text(
            HEADER + "7,WOODSHED OF BIG CABIN,I-44,Big Cabin,OK,307,2.999\n", encoding="utf-8"
        )

        import_fuel_stations(csv_path, gazetteer)

        assert FuelStation.objects.count() == 1
        assert FuelStation.objects.get().retail_price == Decimal("2.999")

    def test_rejects_rows_with_an_invalid_price(self, csv_path, gazetteer):
        csv_path.write_text(HEADER + "7,WOODSHED,I-44,Big Cabin,OK,307,free\n", encoding="utf-8")

        with pytest.raises(ValueError, match="line 2"):
            import_fuel_stations(csv_path, gazetteer)

    @pytest.mark.parametrize("price", ["0", "-3.10", "NaN"])
    def test_rejects_rows_with_a_non_positive_price(self, csv_path, gazetteer, price):
        csv_path.write_text(
            HEADER + f"7,WOODSHED,I-44,Big Cabin,OK,307,{price}\n", encoding="utf-8"
        )

        with pytest.raises(ValueError, match="line 2"):
            import_fuel_stations(csv_path, gazetteer)

    def test_a_bad_file_leaves_existing_data_untouched(self, csv_path, gazetteer):
        import_fuel_stations(csv_path, gazetteer)
        csv_path.write_text(HEADER + "7,WOODSHED,I-44,Big Cabin,OK,307,free\n", encoding="utf-8")

        with pytest.raises(ValueError):
            import_fuel_stations(csv_path, gazetteer)

        assert FuelStation.objects.count() == 3

    def test_invalidates_the_cached_station_index(self, csv_path, gazetteer):
        assert len(get_station_index()) == 0

        import_fuel_stations(csv_path, gazetteer)

        assert len(get_station_index()) == 3


@pytest.mark.django_db
class TestImportCommand:
    def test_command_imports_and_prints_a_summary(self, csv_path, gazetteer, settings, tmp_path):
        settings.GAZETTEER_PATH = tmp_path / "places.csv"
        out = StringIO()

        call_command("import_fuel_stations", "--csv", str(csv_path), stdout=out)

        assert FuelStation.objects.count() == 3
        assert "Imported 3 fuel stations" in out.getvalue()

    def test_command_fails_clearly_when_the_file_is_missing(self, tmp_path):
        with pytest.raises(CommandError, match="not found"):
            call_command("import_fuel_stations", "--csv", str(tmp_path / "missing.csv"))
