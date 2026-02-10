# Django Fuel Optimizer API

REST API built with Django 6+ and Django REST Framework that computes an **optimal fueling plan** for road trips within the USA, minimizing total fuel cost.

## Features

- 🗺️ **Route planning** via OpenRouteService (free API, max 3 calls per request)
- ⛽ **Optimal fuel stops** selected by cheapest price within vehicle range
- 📊 **6,626 fuel stations** loaded from CSV with real retail prices
- 🏎️ Configurable vehicle efficiency (MPG) and tank range
- 💾 Built-in caching (1-hour TTL) to minimize external API calls
- 🌍 Offline geocoding using pre-downloaded US city coordinates (29,738 cities)

## Quick Start

### 1. Setup

```bash
# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run migrations
python manage.py migrate

# Import fuel station data (instant — no API calls)
python manage.py import_fuel_data
```

### 2. Set your ORS API key (optional — default is included)

```bash
export ORS_API_KEY="your_openrouteservice_api_key"
```

Get a free key at [openrouteservice.org](https://openrouteservice.org)

### 3. Run the server

```bash
python manage.py runserver
```

## API Usage

### `POST /api/route/`

Compute an optimal fueling plan.

#### Request

```json
{
  "start_location": "New York, NY",
  "finish_location": "Los Angeles, CA",
  "vehicle_efficiency_mpg": 10,
  "fuel_tank_range_miles": 500
}
```

| Field | Type | Default | Description |
|---|---|---|---|
| `start_location` | string | *required* | Start city (e.g., "New York, NY") |
| `finish_location` | string | *required* | Destination city |
| `vehicle_efficiency_mpg` | float | 10 | Miles per gallon |
| `fuel_tank_range_miles` | float | 500 | Max miles per tank fill |

#### Response

```json
{
  "route_map_link": "https://maps.openrouteservice.org/directions?...",
  "encoded_polyline": "...",
  "fueling_stops": [
    {
      "index": 1,
      "location": "PILOT TRAVEL CENTER, Breezewood, PA",
      "city": "Breezewood",
      "state": "PA",
      "latitude": 39.999,
      "longitude": -78.239,
      "distance_from_start_miles": 210.0,
      "leg_miles": 210.0,
      "fuel_price_per_gallon": 3.49,
      "estimated_fuel_needed_gallons": 21.0,
      "estimated_cost_dollars": 73.29
    }
  ],
  "total_estimated_fuel_cost_dollars": 450.00,
  "total_route_distance_miles": 2790.0,
  "total_time_minutes": 2520.0
}
```

#### Example with curl

```bash
curl -X POST http://localhost:8000/api/route/ \
  -H "Content-Type: application/json" \
  -d '{
    "start_location": "New York, NY",
    "finish_location": "Los Angeles, CA"
  }'
```

## Architecture

```
fuel_optimizer/          # Django project settings
route_optimizer/         # Main app
├── models.py            # FuelStation model
├── serializers.py       # Input/output validation
├── views.py             # POST /api/route/ endpoint
├── services/
│   ├── routing.py       # ORS geocoding + directions (cached)
│   ├── fuel_optimizer.py # Greedy optimizer engine
│   └── geocoder.py      # City/state → coordinates
├── management/commands/
│   └── import_fuel_data.py  # CSV import + offline geocoding
├── data/
│   └── us_cities_coords.json  # 29,738 US city coordinates
└── tests.py
```

## Optimization Algorithm

1. Decode route polyline into coordinate segments
2. Find all fuel stations within 10-mile corridor of the route
3. Greedy cheapest-within-range selection:
   - Start at mile 0 with full tank (500-mile range, 50-mile safety margin)
   - Look ahead for cheapest station within remaining range
   - Refuel and continue until destination
4. Cost: `gallons × price_per_gallon` per stop

## Running Tests

```bash
python manage.py test route_optimizer
```

## Tech Stack

- **Python 3.14+** / **Django 6.0** / **Django REST Framework 3.16**
- **SQLite** (lightweight, no setup needed)
- **OpenRouteService** for routing (free tier, 40 req/min)
- **Offline geocoding** via US Census city coordinates
