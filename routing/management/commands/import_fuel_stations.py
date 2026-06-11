from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from routing.services.exceptions import FuelDataImportError
from routing.services.fuel_data import import_fuel_stations


class Command(BaseCommand):
    help = "Import fuel stations from the assessment CSV into SQLite."

    def add_arguments(self, parser):
        parser.add_argument(
            "--path",
            default=str(settings.FUEL_DATA_CSV),
            help="Path to the fuel-price CSV.",
        )
        parser.add_argument(
            "--skip-geocoding",
            action="store_true",
            help="Import rows without local city-centroid coordinates.",
        )

    def handle(self, *args, **options):
        try:
            result = import_fuel_stations(
                options["path"], geocode=not options["skip_geocoding"]
            )
        except FuelDataImportError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(
                "Fuel import complete: "
                f"{result['processed']} CSV rows processed, "
                f"{result['unique']} unique stations, "
                f"{result['duplicates']} duplicate rows collapsed, "
                f"{result['created']} created, "
                f"{result['updated']} updated, "
                f"{result['geocoded']} with coordinates, "
                f"{result['without_coordinates']} without coordinates."
            )
        )
