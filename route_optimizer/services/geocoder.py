"""
Geocoder utility for converting city/state to coordinates.
Uses ORS geocoding API with caching to minimize API calls.
"""

import logging

from django.core.cache import cache

from route_optimizer.services.routing import geocode

logger = logging.getLogger(__name__)


def geocode_city_state(city: str, state: str) -> dict | None:
    """
    Geocode a city/state pair to coordinates.

    Returns:
        dict with 'lat', 'lng' keys, or None if geocoding fails.
    """
    location_text = f"{city}, {state}, USA"
    cache_key = f"geocode_cs:{city.lower()}:{state.lower()}"

    cached = cache.get(cache_key)
    if cached:
        return cached

    try:
        result = geocode(location_text)
        cache.set(cache_key, result, timeout=86400)  # Cache for 24 hours
        return result
    except (ValueError, Exception) as e:
        logger.warning(f"Geocoding failed for {location_text}: {e}")
        return None
