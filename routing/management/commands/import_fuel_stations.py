import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from routing.models import FuelStation
from routing.services import places, station_index


class Command(BaseCommand):
    help = (
        "Load the OPIS fuel price CSV into the database, geocoding each station "
        "offline from its city/state. Stations listed several times (one row per "
        "rack) keep their lowest price. Non-US rows (Canadian provinces) are skipped."
    )

    def add_arguments(self, parser):
        parser.add_argument("csv_path", nargs="?", default=str(settings.FUEL_PRICES_CSV))

    def handle(self, csv_path, **options):
        path = Path(csv_path)
        if not path.exists():
            raise CommandError(f"{path} not found")

        best: dict[int, dict] = {}
        skipped_non_us = 0
        unmatched: set[tuple[str, str]] = set()

        with path.open(newline="", encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                state = row["State"].strip().upper()
                city = row["City"].strip()
                if state not in places.US_STATES:
                    skipped_non_us += 1
                    continue
                try:
                    opis_id = int(row["OPIS Truckstop ID"])
                    price = Decimal(row["Retail Price"].strip())
                except (ValueError, InvalidOperation):
                    continue
                if opis_id in best and best[opis_id]["price"] <= price:
                    continue
                coords = places.lookup(city, state)
                if coords is None:
                    unmatched.add((city, state))
                    continue
                best[opis_id] = {
                    "opis_id": opis_id,
                    "name": row["Truckstop Name"].strip(),
                    "address": row["Address"].strip(),
                    "city": city,
                    "state": state,
                    "rack_id": int(row["Rack ID"]) if row["Rack ID"].strip().isdigit() else None,
                    "price": price,
                    "latitude": coords[0],
                    "longitude": coords[1],
                }

        with transaction.atomic():
            FuelStation.objects.all().delete()
            FuelStation.objects.bulk_create(FuelStation(**s) for s in best.values())
        station_index.reset()

        self.stdout.write(self.style.SUCCESS(f"Imported {len(best)} stations."))
        self.stdout.write(f"Skipped {skipped_non_us} non-US rows.")
        if unmatched:
            sample = ", ".join(f"{c}, {s}" for c, s in sorted(unmatched)[:10])
            self.stdout.write(self.style.WARNING(
                f"{len(unmatched)} towns could not be geocoded (e.g. {sample})."
            ))
