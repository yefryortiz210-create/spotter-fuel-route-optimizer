import csv
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Import fuel station data from a CSV file"

    def add_arguments(self, parser):
        parser.add_argument(
            "--file",
            type=str,
            required=True,
            help="Path to the fuel prices CSV file",
        )

    def handle(self, *args, **options):
        file_path = Path(options["file"])

        if not file_path.is_file():
            raise CommandError(f"File not found: {file_path}")

        with file_path.open(
            mode="r",
            encoding="utf-8-sig",
            newline="",
        ) as csv_file:
            reader = csv.DictReader(csv_file)

            self.stdout.write(
                f"CSV columns: {reader.fieldnames}"
            )

            count = 0

            for row in reader:
                count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully read {count} fuel station records."
            )
        )