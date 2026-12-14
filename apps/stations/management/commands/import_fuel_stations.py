from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.core.gazetteer import get_gazetteer
from apps.stations.importer import import_fuel_stations


class Command(BaseCommand):
    help = "Load (or reload) fuel stations and prices from the CSV file."

    def add_arguments(self, parser):
        parser.add_argument(
            "--csv",
            type=Path,
            default=settings.FUEL_PRICES_CSV,
            help="Path to the fuel prices CSV (default: %(default)s).",
        )

    def handle(self, *args, **options):
        csv_path: Path = options["csv"]
        if not csv_path.is_file():
            raise CommandError(f"Fuel prices file not found: {csv_path}")
        try:
            report = import_fuel_stations(csv_path, get_gazetteer())
        except ValueError as error:
            raise CommandError(str(error)) from error

        self.stdout.write(
            self.style.SUCCESS(
                f"Imported {report.imported} fuel stations from {report.rows_read} rows "
                f"({report.duplicates} duplicate rows merged, "
                f"{report.outside_usa} outside the USA, "
                f"{report.ungeocoded} with an unknown city)."
            )
        )
