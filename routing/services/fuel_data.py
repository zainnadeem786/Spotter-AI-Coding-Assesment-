import csv
import hashlib
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from django.db import transaction

from routing.models import FuelStation, GeocodeCache
from routing.services.exceptions import FuelDataImportError
from routing.services.geocoding import LocalCityGeocoder, normalize_location_query

PRICE_QUANTUM = Decimal("0.0001")
REQUIRED_COLUMNS = {
    "OPIS Truckstop ID",
    "Truckstop Name",
    "Address",
    "City",
    "State",
    "Rack ID",
    "Retail Price",
}


@dataclass(frozen=True)
class FuelStationRecord:
    station_key: str
    opis_id: str
    name: str
    address: str
    city: str
    state: str
    rack_id: str
    retail_price: Decimal


def clean_cell(value):
    return " ".join((value or "").strip().split())


def build_station_key(values):
    raw_key = "|".join(value.casefold() for value in values)
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def parse_station_row(row, row_number):
    opis_id = clean_cell(row.get("OPIS Truckstop ID"))
    name = clean_cell(row.get("Truckstop Name"))
    address = clean_cell(row.get("Address"))
    city = clean_cell(row.get("City"))
    state = clean_cell(row.get("State")).upper()
    rack_id = clean_cell(row.get("Rack ID"))

    if not all((opis_id, name, city, state)):
        raise FuelDataImportError(
            f"CSV row {row_number} is missing station ID, name, city, or state."
        )
    if len(state) != 2:
        raise FuelDataImportError(f"CSV row {row_number} has invalid state '{state}'.")

    try:
        retail_price = Decimal(clean_cell(row.get("Retail Price"))).quantize(
            PRICE_QUANTUM, rounding=ROUND_HALF_UP
        )
    except InvalidOperation as exc:
        raise FuelDataImportError(
            f"CSV row {row_number} has an invalid retail price."
        ) from exc
    if retail_price <= 0:
        raise FuelDataImportError(f"CSV row {row_number} has a non-positive price.")

    station_key = build_station_key(
        (opis_id, name, address, city, state, rack_id)
    )
    return FuelStationRecord(
        station_key=station_key,
        opis_id=opis_id,
        name=name,
        address=address,
        city=city,
        state=state,
        rack_id=rack_id,
        retail_price=retail_price,
    )


def read_fuel_station_csv(csv_path):
    path = Path(csv_path)
    if not path.exists():
        raise FuelDataImportError(f"Fuel data file does not exist: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        missing_columns = REQUIRED_COLUMNS.difference(reader.fieldnames or [])
        if missing_columns:
            missing = ", ".join(sorted(missing_columns))
            raise FuelDataImportError(f"Fuel data CSV is missing columns: {missing}")
        return [
            parse_station_row(row, row_number)
            for row_number, row in enumerate(reader, start=2)
        ]


@transaction.atomic
def import_fuel_stations(csv_path, *, geocode=True):
    source_records = read_fuel_station_csv(csv_path)
    records_by_key = {record.station_key: record for record in source_records}
    records = list(records_by_key.values())
    coordinate_lookup = {}

    if geocode:
        local_geocoder = LocalCityGeocoder()
        cached_locations = {
            location.normalized_query: location
            for location in GeocodeCache.objects.all()
        }
        pending_cache_rows = []
        unique_places = {(record.city, record.state) for record in records}
        for city, state in unique_places:
            query = f"{city}, {state}"
            normalized_query = normalize_location_query(query)
            cached = cached_locations.get(normalized_query)
            if cached:
                coordinate_lookup[(city, state)] = (
                    float(cached.latitude),
                    float(cached.longitude),
                    cached.provider,
                )
                continue

            result = local_geocoder.geocode(city, state)
            if result:
                coordinate_lookup[(city, state)] = (
                    result.latitude,
                    result.longitude,
                    result.provider,
                )
                pending_cache_rows.append(
                    GeocodeCache(
                        normalized_query=normalized_query,
                        query=query,
                        latitude=result.latitude,
                        longitude=result.longitude,
                        provider=result.provider,
                        display_name=result.display_name,
                    )
                )
        GeocodeCache.objects.bulk_create(
            pending_cache_rows, batch_size=500, ignore_conflicts=True
        )

    existing_keys = set(FuelStation.objects.values_list("station_key", flat=True))
    stations = []
    geocoded_count = 0
    for record in records:
        coordinates = coordinate_lookup.get((record.city, record.state))
        latitude = longitude = None
        coordinate_source = ""
        if coordinates:
            latitude, longitude, coordinate_source = coordinates
            geocoded_count += 1
        stations.append(
            FuelStation(
                station_key=record.station_key,
                opis_id=record.opis_id,
                name=record.name,
                address=record.address,
                city=record.city,
                state=record.state,
                rack_id=record.rack_id,
                retail_price=record.retail_price,
                latitude=latitude,
                longitude=longitude,
                coordinate_source=coordinate_source,
            )
        )

    FuelStation.objects.bulk_create(
        stations,
        batch_size=500,
        update_conflicts=True,
        unique_fields=["station_key"],
        update_fields=[
            "opis_id",
            "name",
            "address",
            "city",
            "state",
            "rack_id",
            "retail_price",
            "latitude",
            "longitude",
            "coordinate_source",
        ],
    )
    created_count = sum(
        station.station_key not in existing_keys for station in stations
    )
    return {
        "processed": len(source_records),
        "unique": len(stations),
        "duplicates": len(source_records) - len(stations),
        "created": created_count,
        "updated": len(stations) - created_count,
        "geocoded": geocoded_count,
        "without_coordinates": len(stations) - geocoded_count,
    }
