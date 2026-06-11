from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from routing.services.optimization import calculate_fuel_cost, optimize_fuel_stops


def station(key, opis_id, name, longitude, price):
    return SimpleNamespace(
        station_key=key,
        opis_id=opis_id,
        name=name,
        address="Interstate exit",
        city="Test City",
        state="KS",
        retail_price=Decimal(price),
        latitude=40.0,
        longitude=longitude,
    )


class FuelOptimizationTests(SimpleTestCase):
    def test_calculates_gallons_and_cost(self):
        gallons, cost = calculate_fuel_cost(250, 10, 3.25)

        self.assertEqual(gallons, 25)
        self.assertEqual(cost, 81.25)

    def test_selects_cheaper_practical_stations_for_each_range_segment(self):
        result = optimize_fuel_stops(
            total_distance_miles=900,
            geometry=[[-100.0, 40.0], [-90.0, 40.0]],
            stations=[
                station("expensive-start", "1", "Expensive Start", -99.9, "4.10"),
                station("cheap-start", "2", "Cheap Start", -99.5, "3.10"),
                station("middle", "3", "Middle Stop", -94.6, "3.25"),
            ],
            average_price=3.50,
            vehicle_range_miles=500,
            fuel_efficiency_mpg=10,
            corridor_miles=25,
        )

        self.assertEqual(len(result.fuel_stops), 2)
        self.assertEqual(result.fuel_stops[0]["station_id"], "2")
        self.assertEqual(result.fuel_stops[1]["station_id"], "3")
        self.assertEqual(result.total_fuel_required_gallons, 90)
        self.assertEqual(result.total_fuel_cost, 285.21)

    def test_short_trip_still_returns_a_costed_station(self):
        result = optimize_fuel_stops(
            total_distance_miles=120,
            geometry=[[-100.0, 40.0], [-98.0, 40.0]],
            stations=[station("origin", "5", "Origin Fuel", -99.8, "3.00")],
            average_price=3.50,
        )

        self.assertEqual(len(result.fuel_stops), 1)
        self.assertEqual(result.total_fuel_required_gallons, 12)
        self.assertEqual(result.total_fuel_cost, 36)

    def test_recommended_stops_remain_within_vehicle_range(self):
        result = optimize_fuel_stops(
            total_distance_miles=1100,
            geometry=[[-100.0, 40.0], [-90.0, 40.0]],
            stations=[
                station("origin", "10", "Origin", -99.9, "3.20"),
                station("second", "11", "Second", -95.5, "3.10"),
                station("third", "12", "Third", -91.0, "3.00"),
            ],
            average_price=3.50,
        )

        stop_distances = [
            stop["distance_from_start_miles"] for stop in result.fuel_stops
        ]
        gaps = [
            stop_distances[index] - stop_distances[index - 1]
            for index in range(1, len(stop_distances))
        ]
        self.assertLessEqual(stop_distances[1], 500)
        self.assertTrue(all(gap <= 500 for gap in gaps))
        self.assertLessEqual(1100 - stop_distances[-1], 500)
        self.assertTrue(all(stop["gallons"] <= 50 for stop in result.fuel_stops))
