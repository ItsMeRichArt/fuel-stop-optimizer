"""
Fuel stop optimizer engine.

Implements the refueling-optimizer skill algorithm:
1. Projects fuel stations onto the route corridor (within 10-mile radius).
2. Computes cumulative distance along route for each candidate station.
3. Uses a greedy cheapest-within-range strategy to select optimal stops.
4. Computes cost = (leg_distance / mpg) * price_per_gallon for each stop.

Formula:
    Cost_total = Σ (Distance_i / MPG) × Price_i
"""

import logging
import math

from route_optimizer.models import FuelStation

logger = logging.getLogger(__name__)

# Earth radius in miles (for Haversine)
EARTH_RADIUS_MI = 3958.8


def haversine(lat1, lng1, lat2, lng2):
    """Compute great-circle distance in miles between two points."""
    lat1, lng1, lat2, lng2 = map(math.radians, [lat1, lng1, lat2, lng2])
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(math.sqrt(a))


def _cumulative_distances(coords):
    """
    Compute cumulative distance along a list of (lat, lng) coordinates.

    Returns list of cumulative distances in miles, same length as coords.
    """
    distances = [0.0]
    for i in range(1, len(coords)):
        d = haversine(coords[i - 1][0], coords[i - 1][1], coords[i][0], coords[i][1])
        distances.append(distances[-1] + d)
    return distances


def _find_nearest_route_point(station_lat, station_lng, coords, cum_distances):
    """
    Find the nearest point on the route to a station, and return:
    - perpendicular distance from station to route (miles)
    - cumulative distance along route at that nearest point
    """
    best_dist = float('inf')
    best_cum = 0.0

    # Sample every N-th point for performance (route can have thousands of points)
    step = max(1, len(coords) // 500)
    for i in range(0, len(coords), step):
        d = haversine(station_lat, station_lng, coords[i][0], coords[i][1])
        if d < best_dist:
            best_dist = d
            best_cum = cum_distances[i]

    return best_dist, best_cum


def find_candidate_stations(route_coords, cum_distances, corridor_radius_miles=10):
    """
    Find all fuel stations within `corridor_radius_miles` of the route.

    Returns list of dicts sorted by distance along route:
    [
        {
            'station': FuelStation,
            'distance_to_route_miles': float,
            'cumulative_distance_miles': float,  # distance along route
        },
        ...
    ]
    """
    # Get bounding box of route to filter stations efficiently
    lats = [c[0] for c in route_coords]
    lngs = [c[1] for c in route_coords]
    lat_min, lat_max = min(lats) - 0.5, max(lats) + 0.5
    lng_min, lng_max = min(lngs) - 0.5, max(lngs) + 0.5

    # Query stations within the bounding box
    stations = FuelStation.objects.filter(
        latitude__isnull=False,
        longitude__isnull=False,
        latitude__gte=lat_min,
        latitude__lte=lat_max,
        longitude__gte=lng_min,
        longitude__lte=lng_max,
    ).order_by('retail_price')

    candidates = []
    for station in stations:
        dist_to_route, cum_dist = _find_nearest_route_point(
            station.latitude, station.longitude, route_coords, cum_distances
        )
        if dist_to_route <= corridor_radius_miles:
            candidates.append({
                'station': station,
                'distance_to_route_miles': dist_to_route,
                'cumulative_distance_miles': cum_dist,
            })

    # Sort by distance along route
    candidates.sort(key=lambda c: c['cumulative_distance_miles'])
    return candidates


def optimize_fuel_stops(
    route_coords,
    total_distance_miles,
    mpg=10,
    tank_range_miles=500,
    corridor_radius_miles=10,
):
    """
    Compute optimal fueling stops along the route.

    Algorithm (greedy + cheapest within range):
    1. Compute cumulative distances along the route.
    2. Find all candidate stations within the corridor.
    3. Starting from mile 0 (full tank), at each decision window:
       - Look ahead up to `tank_range_miles` (with 50-mile safety margin = 450 mi segments).
       - Among candidates within reachable range, pick the cheapest.
       - "Refuel" there and continue.

    Returns:
        list of fuel stop dicts, each with:
        - index, location, city, state, lat, lng
        - distance_from_start_miles, leg_miles
        - fuel_price_per_gallon, estimated_fuel_needed_gallons, estimated_cost_dollars
    """
    safety_margin = 50
    effective_range = tank_range_miles - safety_margin  # 450 miles by default

    cum_distances = _cumulative_distances(route_coords)
    candidates = find_candidate_stations(
        route_coords, cum_distances, corridor_radius_miles
    )

    if not candidates:
        logger.warning("No fuel stations found along route corridor!")
        return []

    stops = []
    current_mile = 0.0
    stop_index = 0

    while current_mile + effective_range < total_distance_miles:
        # We need to refuel before running out
        # Search window: from current_mile to current_mile + tank_range_miles
        reachable_min = current_mile + 50  # Don't stop too early
        reachable_max = current_mile + tank_range_miles

        # Filter candidates within reachable range
        reachable = [
            c for c in candidates
            if reachable_min <= c['cumulative_distance_miles'] <= reachable_max
        ]

        if not reachable:
            # Expand search: try any station ahead within tank range
            reachable = [
                c for c in candidates
                if current_mile < c['cumulative_distance_miles'] <= reachable_max
            ]

        if not reachable:
            # Last resort: pick the nearest station ahead
            ahead = [
                c for c in candidates
                if c['cumulative_distance_miles'] > current_mile
            ]
            if ahead:
                reachable = [ahead[0]]
            else:
                logger.warning(
                    f"No reachable stations found after mile {current_mile}. "
                    "Route may not have sufficient fuel coverage."
                )
                break

        # Pick the cheapest reachable station
        best = min(reachable, key=lambda c: c['station'].retail_price)
        station = best['station']
        station_mile = best['cumulative_distance_miles']

        leg_miles = station_mile - current_mile
        gallons = leg_miles / mpg
        cost = round(gallons * station.retail_price, 2)

        stop_index += 1
        stops.append({
            'index': stop_index,
            'location': f"{station.name}, {station.city}, {station.state}",
            'city': station.city.strip(),
            'state': station.state.strip(),
            'latitude': station.latitude,
            'longitude': station.longitude,
            'distance_from_start_miles': round(station_mile, 1),
            'leg_miles': round(leg_miles, 1),
            'fuel_price_per_gallon': station.retail_price,
            'estimated_fuel_needed_gallons': round(gallons, 2),
            'estimated_cost_dollars': cost,
        })

        current_mile = station_mile

        # Remove used candidates (behind us) to speed up next iteration
        candidates = [
            c for c in candidates
            if c['cumulative_distance_miles'] > current_mile
        ]

    # Add final leg cost (from last stop to destination)
    remaining_miles = total_distance_miles - current_mile
    if remaining_miles > 0 and stops:
        # The last stop's fuel covers the remaining distance
        # We need to account for this in the total
        last_stop = stops[-1]
        # Add the final leg to the last stop's fuel needs
        final_gallons = remaining_miles / mpg
        final_price = last_stop['fuel_price_per_gallon']
        final_cost = round(final_gallons * final_price, 2)

        # Update the last stop to include fuel for the final leg
        last_stop['estimated_fuel_needed_gallons'] = round(
            last_stop['estimated_fuel_needed_gallons'] + final_gallons, 2
        )
        last_stop['estimated_cost_dollars'] = round(
            last_stop['estimated_cost_dollars'] + final_cost, 2
        )

    return stops
