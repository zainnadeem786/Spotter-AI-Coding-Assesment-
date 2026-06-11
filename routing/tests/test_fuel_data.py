from decimal import Decimal

from django.test import SimpleTestCase

from routing.services.fuel_data import parse_station_row


class FuelDataParsingTests(SimpleTestCase):
    def test_maps_assessment_csv_columns(self):
        record = parse_station_row(
            {
                "OPIS Truckstop ID": " 7 ",
                "Truckstop Name": " WOODSHED OF BIG CABIN ",
                "Address": " I-44, EXIT 283 & US-69 ",
                "City": " Big Cabin ",
                "State": " ok ",
                "Rack ID": " 307 ",
                "Retail Price": "3.00733333",
            },
            row_number=2,
        )

        self.assertEqual(record.opis_id, "7")
        self.assertEqual(record.name, "WOODSHED OF BIG CABIN")
        self.assertEqual(record.city, "Big Cabin")
        self.assertEqual(record.state, "OK")
        self.assertEqual(record.rack_id, "307")
        self.assertEqual(record.retail_price, Decimal("3.0073"))
        self.assertEqual(len(record.station_key), 64)
