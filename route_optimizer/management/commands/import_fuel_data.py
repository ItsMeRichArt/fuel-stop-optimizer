"""
Management command to import fuel station data from CSV with offline geocoding.

Uses a pre-downloaded US cities coordinate database (JSON) for instant
offline geocoding — no API calls needed.

Usage:
    python manage.py import_fuel_data
    python manage.py import_fuel_data --csv /path/to/fuel-prices.csv
    python manage.py import_fuel_data --clear
"""

import csv
import json
import logging
import os

from django.conf import settings
from django.core.management.base import BaseCommand

from route_optimizer.models import FuelStation

logger = logging.getLogger(__name__)

# State centroid fallbacks (when city not found in coords DB)
US_STATE_COORDS = {
    'AL': (32.806671, -86.791130), 'AK': (61.370716, -152.404419),
    'AZ': (33.729759, -111.431221), 'AR': (34.969704, -92.373123),
    'CA': (36.116203, -119.681564), 'CO': (39.059811, -105.311104),
    'CT': (41.597782, -72.755371), 'DE': (39.318523, -75.507141),
    'FL': (27.766279, -81.686783), 'GA': (33.040619, -83.643074),
    'HI': (21.094318, -157.498337), 'ID': (44.240459, -114.478773),
    'IL': (40.349457, -88.986137), 'IN': (39.849426, -86.258278),
    'IA': (42.011539, -93.210526), 'KS': (38.526600, -96.726486),
    'KY': (37.668140, -84.670067), 'LA': (31.169546, -91.867805),
    'ME': (44.693947, -69.381927), 'MD': (39.063946, -76.802101),
    'MA': (42.230171, -71.530106), 'MI': (43.326618, -84.536095),
    'MN': (45.694454, -93.900192), 'MS': (32.741646, -89.678696),
    'MO': (38.456085, -92.288368), 'MT': (46.921925, -110.454353),
    'NE': (41.125370, -98.268082), 'NV': (38.313515, -117.055374),
    'NH': (43.452492, -71.563896), 'NJ': (40.298904, -74.521011),
    'NM': (34.840515, -106.248482), 'NY': (42.165726, -74.948051),
    'NC': (35.630066, -79.806419), 'ND': (47.528912, -99.784012),
    'OH': (40.388783, -82.764915), 'OK': (35.565342, -96.928917),
    'OR': (44.572021, -122.070938), 'PA': (40.590752, -77.209755),
    'RI': (41.680893, -71.511780), 'SC': (33.856892, -80.945007),
    'SD': (44.299782, -99.438828), 'TN': (35.747845, -86.692345),
    'TX': (31.054487, -97.563461), 'UT': (40.150032, -111.862434),
    'VT': (44.045876, -72.710686), 'VA': (37.769337, -78.169968),
    'WA': (47.400902, -121.490494), 'WV': (38.491226, -80.954456),
    'WI': (44.268543, -89.616508), 'WY': (42.755966, -107.302490),
}

# US state abbreviation to full name (for CSV entries with abbreviations)
US_VALID_STATES = set(US_STATE_COORDS.keys())


def _load_city_coords():
    """Load the pre-downloaded US cities coordinate database."""
    json_path = os.path.join(
        settings.BASE_DIR, 'route_optimizer', 'data', 'us_cities_coords.json'
    )
    with open(json_path, 'r') as f:
        return json.load(f)


class Command(BaseCommand):
    help = 'Import fuel station data from CSV with offline geocoding.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--csv',
            type=str,
            default=str(settings.FUEL_CSV_PATH),
            help='Path to the fuel prices CSV file.',
        )
        parser.add_argument(
            '--clear',
            action='store_true',
            help='Clear existing fuel station data before import.',
        )

    def handle(self, *args, **options):
        csv_path = options['csv']
        do_clear = options['clear']

        if do_clear:
            count = FuelStation.objects.count()
            FuelStation.objects.all().delete()
            self.stdout.write(f"Cleared {count} existing stations.")

        self.stdout.write(f"Importing fuel data from: {csv_path}")
        stations = self._parse_csv(csv_path)
        self.stdout.write(f"Parsed {len(stations)} records from CSV.")

        # Deduplicate: keep cheapest price per OPIS ID
        deduped = {}
        for s in stations:
            opis_id = s['opis_id']
            if opis_id not in deduped or s['retail_price'] < deduped[opis_id]['retail_price']:
                deduped[opis_id] = s

        self.stdout.write(f"Deduplicated to {len(deduped)} unique stations.")

        # Load offline city coordinates
        self.stdout.write("Loading offline city coordinates database...")
        city_coords = _load_city_coords()
        self.stdout.write(f"  Loaded {len(city_coords)} city coordinates.")

        # Build stations with geocoded coordinates
        fuel_stations = []
        geocoded_count = 0
        fallback_count = 0

        for s in deduped.values():
            state = s['state']
            city = s['city']
            cache_key = f"{city.lower().strip()}|{state}"

            coords = city_coords.get(cache_key)
            if coords:
                lat, lng = coords[0], coords[1]
                geocoded_count += 1
            else:
                lat, lng = US_STATE_COORDS.get(state, (39.8283, -98.5795))
                fallback_count += 1

            fuel_stations.append(FuelStation(
                opis_id=s['opis_id'],
                name=s['name'],
                address=s['address'],
                city=city,
                state=state,
                rack_id=s['rack_id'],
                retail_price=s['retail_price'],
                latitude=lat,
                longitude=lng,
            ))

        FuelStation.objects.bulk_create(fuel_stations, batch_size=500)
        self.stdout.write(self.style.SUCCESS(
            f"Imported {len(fuel_stations)} stations: "
            f"{geocoded_count} geocoded via offline DB, "
            f"{fallback_count} using state centroid fallback."
        ))

    def _parse_csv(self, csv_path):
        """Parse the fuel prices CSV file, filtering to US-only entries."""
        stations = []
        with open(csv_path, 'r', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            for row in reader:
                try:
                    state = row['State'].strip().upper()
                    if state not in US_VALID_STATES:
                        continue
                    stations.append({
                        'opis_id': int(row['OPIS Truckstop ID']),
                        'name': row['Truckstop Name'].strip(),
                        'address': row['Address'].strip(),
                        'city': row['City'].strip(),
                        'state': state,
                        'rack_id': int(row['Rack ID']),
                        'retail_price': float(row['Retail Price']),
                    })
                except (ValueError, KeyError) as e:
                    logger.warning(f"Skipping invalid row: {row} — {e}")
        return stations
