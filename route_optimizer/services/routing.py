"""
OpenRouteService integration for geocoding and route directions.

Minimizes API calls:
  - 1 geocode call for start location
  - 1 geocode call for finish location
  - 1 directions call for the full route
Total: 3 API calls max per request, cached for 1 hour.
"""

import hashlib
import logging

import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

ORS_GEOCODE_URL = f"{settings.ORS_BASE_URL}/geocode/search"
ORS_DIRECTIONS_URL = f"{settings.ORS_BASE_URL}/v2/directions/driving-car"


def _cache_key(*parts):
    """Generate a deterministic cache key from parts."""
    raw = "|".join(str(p) for p in parts)
    return f"ors:{hashlib.md5(raw.encode()).hexdigest()}"


def geocode(location_text: str) -> dict:
    """
    Geocode a location string to (lat, lng) using ORS.

    Returns:
        dict with 'lat', 'lng', 'label'
    Raises:
        ValueError if geocoding fails.
    """
    key = _cache_key("geocode", location_text.lower().strip())
    cached = cache.get(key)
    if cached:
        logger.debug(f"Geocode cache hit for: {location_text}")
        return cached

    params = {
        "api_key": settings.ORS_API_KEY,
        "text": location_text,
        "boundary.country": "US",
        "size": 1,
    }

    resp = requests.get(ORS_GEOCODE_URL, params=params, timeout=10)
    resp.raise_for_status()
    data = resp.json()

    features = data.get("features", [])
    if not features:
        raise ValueError(f"Could not geocode location: '{location_text}'")

    coords = features[0]["geometry"]["coordinates"]  # [lng, lat]
    label = features[0]["properties"].get("label", location_text)

    result = {
        "lat": coords[1],
        "lng": coords[0],
        "label": label,
    }

    cache.set(key, result, timeout=3600)
    return result


def get_route(start_coords: dict, end_coords: dict) -> dict:
    """
    Get driving route from ORS Directions API.

    Args:
        start_coords: dict with 'lat', 'lng'
        end_coords:   dict with 'lat', 'lng'

    Returns:
        dict with keys:
        - 'distance_miles': total route distance
        - 'duration_minutes': total estimated time
        - 'geometry': encoded polyline string
        - 'coordinates': list of [lng, lat] pairs from the route
        - 'steps': list of route step dicts
    """
    key = _cache_key(
        "route",
        round(start_coords["lat"], 5),
        round(start_coords["lng"], 5),
        round(end_coords["lat"], 5),
        round(end_coords["lng"], 5),
    )
    cached = cache.get(key)
    if cached:
        logger.debug("Route cache hit")
        return cached

    headers = {
        "Authorization": settings.ORS_API_KEY,
        "Content-Type": "application/json; charset=utf-8",
    }

    body = {
        "coordinates": [
            [start_coords["lng"], start_coords["lat"]],
            [end_coords["lng"], end_coords["lat"]],
        ],
        "geometry": True,
        "instructions": True,
        "units": "mi",
    }

    resp = requests.post(
        ORS_DIRECTIONS_URL, json=body, headers=headers, timeout=30
    )
    resp.raise_for_status()
    data = resp.json()

    route = data["routes"][0]
    summary = route["summary"]

    # ORS returns geometry as encoded polyline (in the 'geometry' field)
    geometry_encoded = route.get("geometry", "")

    # Decode the polyline to get coordinates
    import polyline as pl
    decoded_coords = pl.decode(geometry_encoded)  # list of (lat, lng) tuples

    # Convert steps
    segments = route.get("segments", [])
    steps = []
    for segment in segments:
        for step in segment.get("steps", []):
            steps.append({
                "distance_miles": step.get("distance", 0),
                "duration_seconds": step.get("duration", 0),
                "instruction": step.get("instruction", ""),
                "way_points": step.get("way_points", []),
            })

    result = {
        "distance_miles": summary.get("distance", 0),
        "duration_minutes": round(summary.get("duration", 0) / 60, 1),
        "geometry": geometry_encoded,
        "coordinates": decoded_coords,  # list of (lat, lng) tuples
        "steps": steps,
    }

    cache.set(key, result, timeout=3600)
    return result
