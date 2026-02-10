"""
API view for the route optimization endpoint.
POST /api/route/  →  computes optimal fueling plan.
"""

import logging

from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from route_optimizer.serializers import RouteRequestSerializer, RouteResponseSerializer
from route_optimizer.services.routing import geocode, get_route
from route_optimizer.services.fuel_optimizer import optimize_fuel_stops

logger = logging.getLogger(__name__)


@api_view(['POST'])
def compute_route(request):
    """
    Compute optimal fueling plan for a USA road trip.

    Request body (JSON):
    {
        "start_location": "New York, NY",
        "finish_location": "Los Angeles, CA",
        "vehicle_efficiency_mpg": 10,   // optional, default 10
        "fuel_tank_range_miles": 500    // optional, default 500
    }
    """
    serializer = RouteRequestSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(
            {"error": "Invalid input", "details": serializer.errors},
            status=status.HTTP_400_BAD_REQUEST,
        )

    data = serializer.validated_data
    start_location = data['start_location']
    finish_location = data['finish_location']
    mpg = data.get('vehicle_efficiency_mpg', 10)
    tank_range = data.get('fuel_tank_range_miles', 500)

    try:
        # Step 1: Geocode start and finish (2 API calls)
        start_coords = geocode(start_location)
        end_coords = geocode(finish_location)

        # Step 2: Get route from ORS (1 API call)
        route = get_route(start_coords, end_coords)

        # Step 3: Optimize fuel stops (no API calls — uses local DB)
        stops = optimize_fuel_stops(
            route_coords=route['coordinates'],
            total_distance_miles=route['distance_miles'],
            mpg=mpg,
            tank_range_miles=tank_range,
        )

        # Compute totals
        total_fuel_cost = round(
            sum(s['estimated_cost_dollars'] for s in stops), 2
        )

        # Build ORS map link
        route_map_link = (
            f"https://maps.openrouteservice.org/directions?"
            f"a={start_coords['lat']},{start_coords['lng']},"
            f"{end_coords['lat']},{end_coords['lng']}"
            f"&b=0&c=0&k1=en-US&k2=km"
        )

        response_data = {
            'route_map_link': route_map_link,
            'encoded_polyline': route['geometry'],
            'fueling_stops': stops,
            'total_estimated_fuel_cost_dollars': total_fuel_cost,
            'total_route_distance_miles': round(route['distance_miles'], 1),
            'total_time_minutes': route['duration_minutes'],
        }

        response_serializer = RouteResponseSerializer(data=response_data)
        if response_serializer.is_valid():
            return Response(response_serializer.validated_data)
        else:
            # Return data directly if serialization has issues
            return Response(response_data)

    except ValueError as e:
        return Response(
            {"error": str(e)},
            status=status.HTTP_400_BAD_REQUEST,
        )
    except Exception as e:
        logger.exception("Error computing route")
        return Response(
            {"error": f"Failed to compute route: {str(e)}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
