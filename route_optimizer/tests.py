"""
Tests for the route_optimizer app.
"""

from unittest.mock import patch, MagicMock
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from route_optimizer.models import FuelStation
from route_optimizer.services.fuel_optimizer import (
    haversine,
    optimize_fuel_stops,
    _cumulative_distances,
)


class HaversineTest(TestCase):
    """Test the Haversine distance function."""

    def test_same_point(self):
        dist = haversine(40.7128, -74.0060, 40.7128, -74.0060)
        self.assertAlmostEqual(dist, 0.0, places=5)

    def test_nyc_to_la(self):
        # NYC to LA is ~2,451 miles as the crow flies
        dist = haversine(40.7128, -74.0060, 34.0522, -118.2437)
        self.assertGreater(dist, 2400)
        self.assertLess(dist, 2500)

    def test_short_distance(self):
        # Two points ~1 mile apart
        dist = haversine(40.7128, -74.0060, 40.7270, -74.0060)
        self.assertGreater(dist, 0.5)
        self.assertLess(dist, 2.0)


class CumulativeDistancesTest(TestCase):
    """Test cumulative route distance calculation."""

    def test_empty(self):
        result = _cumulative_distances([])
        self.assertEqual(result, [0.0])

    def test_single_point(self):
        result = _cumulative_distances([(40.0, -74.0)])
        self.assertEqual(result, [0.0])

    def test_two_points(self):
        result = _cumulative_distances([(40.0, -74.0), (41.0, -74.0)])
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0], 0.0)
        self.assertGreater(result[1], 60)  # ~69 miles per degree of lat


class FuelStationModelTest(TestCase):
    """Test FuelStation model."""

    def test_create_station(self):
        station = FuelStation.objects.create(
            opis_id=1,
            name="Test Station",
            address="123 Main St",
            city="Test City",
            state="NY",
            rack_id=100,
            retail_price=3.50,
            latitude=40.7128,
            longitude=-74.0060,
        )
        self.assertEqual(str(station), "Test Station - Test City, NY ($3.5/gal)")
        self.assertEqual(FuelStation.objects.count(), 1)


class RouteAPITest(TestCase):
    """Integration tests for the POST /api/route/ endpoint."""

    def setUp(self):
        self.client = APIClient()
        # Create some test fuel stations along a route
        for i, (city, state, lat, lng, price) in enumerate([
            ("Breezewood", "PA", 39.999, -78.239, 3.49),
            ("Zanesville", "OH", 39.940, -82.013, 3.29),
            ("Indianapolis", "IN", 39.768, -86.158, 3.19),
            ("St. Louis", "MO", 38.627, -90.199, 2.99),
            ("Oklahoma City", "OK", 35.468, -97.516, 2.89),
            ("Amarillo", "TX", 35.222, -101.831, 2.79),
            ("Albuquerque", "NM", 35.085, -106.650, 3.09),
            ("Flagstaff", "AZ", 35.198, -111.651, 3.39),
        ]):
            FuelStation.objects.create(
                opis_id=1000 + i,
                name=f"Test Station {city}",
                address=f"I-{70 + i}",
                city=city,
                state=state,
                rack_id=100,
                retail_price=price,
                latitude=lat,
                longitude=lng,
            )

    def test_missing_fields(self):
        response = self.client.post('/api/route/', {}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_invalid_method(self):
        response = self.client.get('/api/route/')
        self.assertEqual(response.status_code, 405)

    @patch('route_optimizer.views.geocode')
    @patch('route_optimizer.views.get_route')
    def test_successful_route(self, mock_get_route, mock_geocode):
        """Test a mocked successful route computation."""
        # Mock geocode responses
        mock_geocode.side_effect = [
            {'lat': 40.7128, 'lng': -74.0060, 'label': 'New York, NY'},
            {'lat': 34.0522, 'lng': -118.2437, 'label': 'Los Angeles, CA'},
        ]

        # Mock route response with a path through our test stations
        mock_get_route.return_value = {
            'distance_miles': 2790.0,
            'duration_minutes': 2520.0,
            'geometry': 'encoded_polyline_string',
            'coordinates': [
                (40.7128, -74.0060),  # NYC
                (39.999, -78.239),    # Breezewood PA
                (39.940, -82.013),    # Zanesville OH
                (39.768, -86.158),    # Indianapolis IN
                (38.627, -90.199),    # St. Louis MO
                (35.468, -97.516),    # Oklahoma City OK
                (35.222, -101.831),   # Amarillo TX
                (35.085, -106.650),   # Albuquerque NM
                (35.198, -111.651),   # Flagstaff AZ
                (34.0522, -118.2437), # LA
            ],
            'steps': [],
        }

        response = self.client.post('/api/route/', {
            'start_location': 'New York, NY',
            'finish_location': 'Los Angeles, CA',
        }, format='json')

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn('fueling_stops', data)
        self.assertIn('total_estimated_fuel_cost_dollars', data)
        self.assertIn('total_route_distance_miles', data)
        self.assertEqual(data['total_route_distance_miles'], 2790.0)

    def test_serializer_validation(self):
        """Test that invalid efficiency values are rejected."""
        response = self.client.post('/api/route/', {
            'start_location': 'New York, NY',
            'finish_location': 'Los Angeles, CA',
            'vehicle_efficiency_mpg': 0,  # invalid: min is 1
        }, format='json')
        self.assertEqual(response.status_code, 400)
