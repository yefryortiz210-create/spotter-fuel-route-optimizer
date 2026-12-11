
import csv
import time
import math 
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand, CommandError
from dotenv import parser
from httpx import options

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
MIN_GEOCODING_CONFIDENCE = 0.8

class Command(BaseCommand):
    help = "Import fuel station locations and prices from a CSV file."

    def add_arguments(self, parser):
        parser.add_argument("csv_path", type=Path)
        parser.add_argument("--limit", type=int)
        parser.add_argument("--states", nargs="+")
        parser.add_argument("--delay", type=float, default=1.5)
        parser.add_argument("--refresh", action="store_true")
        parser.add_argument("--regeocode", action="store_true")
        parser.add_argument("--station-id", nargs="+")

    def handle(self, *args, **options):
        csv_path = options["csv_path"]
        limit = options["limit"]
        delay = options["delay"]
        regeocode = options["regeocode"]
        refresh = options["refresh"] or regeocode

        states = {
            state.strip().upper()
            for state in options["states"] or []
        }

        station_ids = {
            station_id.strip()
            for station_id in options["station_id"] or []
        }

        if not csv_path.is_file():
            raise CommandError(f"File not found: {csv_path}")

        if limit is not None and limit <= 0:
            raise CommandError("Limit must be positive.")

        if not math.isfinite(delay) or delay < 0:
            raise CommandError("Delay must be a finite, non-negative number.")

        if states - US_STATES:
            raise CommandError("Invalid US state abbreviation.")

        stations = self.load_stations(csv_path, states)

        if station_ids:
            stations = [
                station for station in stations
                if station["external_id"] in station_ids
            ]

            if not stations:
                raise CommandError("No matching station IDs found in CSV.")

        # Existing records act as checkpoints for interrupted imports.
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
                    is_created = self.save_station(
                        station,
                        geocoder,
                        regeocode=regeocode,
                    )

                    created += int(is_created)
                    updated += int(not is_created)

                except RoutingRateLimitError:
                    paused = True
                    self.stderr.write(
                        "Geocoding rate limit reached. Import paused."
                    )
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
                        f"Station {station['external_id']} "
                        f"({station['city']}, {station['state']}): {exc}"
                    )

                if index % 25 == 0 or index == len(stations):
                    self.stdout.write(
                        f"Processed {index}/{len(stations)} stations."
                    )

                if (
                    client.request_count > request_count
                    and index < len(stations)
                ):
                    time.sleep(delay)

            self.stdout.write(f"API requests: {client.request_count}")

        message = (
            f"Created: {created}, Updated: {updated}, "
            f"Failed: {failed}, Total: {FuelStation.objects.count()}"
        )

        if paused or failed:
            self.stdout.write(self.style.WARNING(message))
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
    def resolve_location(station, existing, geocoder, regeocode=False):
        if not regeocode and existing and all(
            getattr(existing, field) == station[field]
            for field in ("address", "city", "state")
        ):
            return existing.location

        address = (
            f"{station['address']}, {station['city']}, "
            f"{station['state']}, USA"
        )

        # Station imports require stricter matching than trip geocoding.
        data = geocoder.client.get(
            "/pelias/v1/search",
            params={
                "text": address,
                "boundary.country": "USA",
                "layers": "address,venue",
                "size": 5,
            },
        )

        features = data.get("features", [])

        if not isinstance(features, list):
            raise RoutingProviderError("Invalid geocoding response.")

        for feature in features:
            try:
                properties = feature["properties"]

                country = properties.get("country_a", "")
                state = properties.get("region_a", "")
                layer = properties.get("layer", "")

                confidence = float(properties.get("confidence", 0))

                expected_city = geocoder.normalize_address(station["city"])

                returned_cities = {
                    geocoder.normalize_address(value)
                    for value in (
                        properties.get("locality"),
                        properties.get("localadmin"),
                        properties.get("borough"),
                    )
                    if isinstance(value, str) and value.strip()
                }

                if country not in ("USA", "US"):
                    continue

                if state != station["state"]:
                    continue

                if expected_city not in returned_cities:
                    continue

                if layer not in ("address", "venue"):
                    continue

                if (
                    not math.isfinite(confidence)
                    or confidence < MIN_GEOCODING_CONFIDENCE
                ):
                    continue

                longitude, latitude = feature["geometry"]["coordinates"]

                longitude = float(longitude)
                latitude = float(latitude)

                if not (
                    math.isfinite(longitude)
                    and math.isfinite(latitude)
                    and -180 <= longitude <= 180
                    and -90 <= latitude <= 90
                ):
                    continue

                return Point(longitude, latitude, srid=4326)

            except (KeyError, TypeError, ValueError, AttributeError):
                continue

        raise LocationNotFoundError(
            f"No reliable address match found for {address}."
        )

    def save_station(self, station, geocoder, regeocode=False):
        existing = FuelStation.objects.filter(
            external_id=station["external_id"]
        ).first()

        location = self.resolve_location(
            station,
            existing,
            geocoder,
            regeocode=regeocode,
        )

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
