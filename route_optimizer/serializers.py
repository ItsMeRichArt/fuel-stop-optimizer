from rest_framework import serializers


class RouteRequestSerializer(serializers.Serializer):
    """Validates the input for the route optimization endpoint."""
    start_location = serializers.CharField(
        max_length=200,
        help_text="Start location (e.g., 'New York, NY')"
    )
    finish_location = serializers.CharField(
        max_length=200,
        help_text="Finish location (e.g., 'Los Angeles, CA')"
    )
    vehicle_efficiency_mpg = serializers.FloatField(
        default=10,
        min_value=1,
        max_value=100,
        help_text="Vehicle fuel efficiency in miles per gallon (default: 10)"
    )
    fuel_tank_range_miles = serializers.FloatField(
        default=500,
        min_value=50,
        max_value=1500,
        help_text="Maximum driving range per fuel tank fill (default: 500 miles)"
    )


class FuelingStopSerializer(serializers.Serializer):
    """Serializes individual fuel stop data."""
    index = serializers.IntegerField()
    location = serializers.CharField()
    city = serializers.CharField()
    state = serializers.CharField()
    latitude = serializers.FloatField()
    longitude = serializers.FloatField()
    distance_from_start_miles = serializers.FloatField()
    leg_miles = serializers.FloatField()
    fuel_price_per_gallon = serializers.FloatField()
    estimated_fuel_needed_gallons = serializers.FloatField()
    estimated_cost_dollars = serializers.FloatField()


class RouteResponseSerializer(serializers.Serializer):
    """Serializes the full route optimization response."""
    route_map_link = serializers.CharField()
    encoded_polyline = serializers.CharField()
    fueling_stops = FuelingStopSerializer(many=True)
    total_estimated_fuel_cost_dollars = serializers.FloatField()
    total_route_distance_miles = serializers.FloatField()
    total_time_minutes = serializers.FloatField(allow_null=True)
