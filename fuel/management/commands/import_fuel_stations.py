
import csv
import time

from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand, CommandError

from fuel.models import FuelStation
from routing.exceptions import (
    LocationNotFoundError,
    RoutingConfigurationError,
    RoutingProviderError,
    RoutingRateLimitError,
    RoutingTimeoutError,
)
from routing.services.client import ORSClient
from routing.services.geocoder import GeocodingService


US_STATES = frozenset("""
    AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA
    KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ
    NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT
    VA WA WV WI WY DC
""".split())

PRICE_PRECISION = Decimal("0.0001")


class Command(BaseCommand):
    help = "Import fuel station locations and prices from a CSV file."

    def add_arguments(self, parser):
        parser.add_argument("csv_path", type=Path)
        parser.add_argument("--limit", type=int)
        parser.add_argument("--states", nargs="+")
        parser.add_argument("--delay", type=float, default=1.5)
        parser.add_argument("--refresh", action="store_true")

    def handle(self, *args, **options):
        csv_path = options["csv_path"]
        limit = options["limit"]
        delay = options["delay"]
        refresh = options["refresh"]
        states = {s.strip().upper() for s in options["states"] or []}

        if not csv_path.is_file():
            raise CommandError(f"File not found: {csv_path}")

        if limit is not None and limit <= 0:
            raise CommandError("Limit must be positive.")

        if delay < 0:
            raise CommandError("Delay cannot be negative.")

        if states - US_STATES:
            raise CommandError("Invalid US state abbreviation.")

        stations = self.load_stations(csv_path, states)

        # Existing records also serve as checkpoints for interrupted imports.
        if not refresh:
            existing_ids = set(
                FuelStation.objects.values_list("external_id", flat=True)
            )
            stations = [
                station for station in stations
                if station["external_id"] not in existing_ids
            ]

        if limit is not None:
            stations = stations[:limit]

        if not stations:
            self.stdout.write("No stations to import.")
            return

        self.stdout.write(f"Importing {len(stations)} stations...")

        created = updated = failed = 0
        paused = False

        with ORSClient() as client:
            geocoder = GeocodingService(client)

            for index, station in enumerate(stations, 1):
                request_count = client.request_count

                try:
                    is_created = self.save_station(station, geocoder)

                    created += int(is_created)
                    updated += int(not is_created)

                except RoutingRateLimitError:
                    # Keep completed records and resume after the quota resets.
                    paused = True
                    self.stderr.write("Geocoding rate limit reached.")
                    break

                except RoutingConfigurationError as exc:
                    raise CommandError(str(exc)) from exc

                except (
                    LocationNotFoundError,
                    RoutingProviderError,
                    RoutingTimeoutError,
                ) as exc:
                    failed += 1
                    self.stderr.write(
                        f"Station {station['external_id']}: {exc}"
                    )

                if index % 25 == 0 or index == len(stations):
                    self.stdout.write(
                        f"Processed {index}/{len(stations)} stations."
                    )

                # Cached geocoding results do not consume provider quota.
                if client.request_count > request_count:
                    time.sleep(delay)

            self.stdout.write(f"API requests: {client.request_count}")

        message = (
            f"Created: {created}, Updated: {updated}, "
            f"Failed: {failed}, Total: {FuelStation.objects.count()}"
        )

        if paused:
            self.stdout.write(self.style.WARNING(f"Import paused. {message}"))
        else:
            self.stdout.write(self.style.SUCCESS(message))

    @staticmethod
    def load_stations(csv_path, states):
        """Read and deduplicate valid US station records."""

        stations = {}

        with csv_path.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)

            required_columns = {
                "OPIS Truckstop ID",
                "Truckstop Name",
                "Address",
                "City",
                "State",
                "Retail Price",
            }

            if not required_columns.issubset(reader.fieldnames or []):
                raise CommandError("CSV is missing required columns.")

            for row in reader:
                state = row["State"].strip().upper()
                external_id = row["OPIS Truckstop ID"].strip()

                if state not in US_STATES or not external_id:
                    continue

                if states and state not in states:
                    continue

                try:
                    price = Decimal(row["Retail Price"])

                    if not price.is_finite() or price <= 0:
                        continue

                    price = price.quantize(PRICE_PRECISION)

                except (InvalidOperation, ValueError):
                    continue

                if not 0 < price <= Decimal("9999.9999"):
                    continue

                station = {
                    "external_id": external_id,
                    "name": row["Truckstop Name"].strip(),
                    "address": row["Address"].strip(),
                    "city": row["City"].strip(),
                    "state": state,
                    "price_per_gallon": price,
                }

                if not all(
                    station[field] for field in ("name", "address", "city")
                ):
                    continue

                previous = stations.get(external_id)

                # Duplicate prices have no timestamps, so retain the lowest.
                if previous is None or price < previous["price_per_gallon"]:
                    stations[external_id] = station

        return list(stations.values())

    @staticmethod
    def resolve_location(station, existing, geocoder):
        """Reuse coordinates unless the station address has changed."""

        if existing and all(
            getattr(existing, field) == station[field]
            for field in ("address", "city", "state")
        ):
            return existing.location

        address = (
            f"{station['address']}, {station['city']}, "
            f"{station['state']}, USA"
        )

        location = geocoder.geocode(address)

        return Point(
            location.longitude,
            location.latitude,
            srid=4326,
        )

    def save_station(self, station, geocoder):
        existing = FuelStation.objects.filter(
            external_id=station["external_id"]
        ).first()

        location = self.resolve_location(station, existing, geocoder)

        defaults = {
            key: value
            for key, value in station.items()
            if key != "external_id"
        }

        defaults["location"] = location

        _, created = FuelStation.objects.update_or_create(
            external_id=station["external_id"],
            defaults=defaults,
        )

        return created
