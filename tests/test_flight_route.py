import unittest

from tools.flight_tool import parse_route


class FlightRouteParsingTests(unittest.TestCase):
    def test_country_trip_phrase_extracts_origin_and_destination(self):
        self.assertEqual(parse_route("india trip from bangladesh"), ("DAC", "DEL"))

    def test_explicit_from_to_route(self):
        self.assertEqual(parse_route("flights from Dhaka to Delhi"), ("DAC", "DEL"))

    def test_reversed_to_from_route(self):
        self.assertEqual(parse_route("flights to India from Bangladesh"), ("DAC", "DEL"))

    def test_unknown_route_does_not_become_global_search(self):
        self.assertEqual(parse_route("plan a relaxing holiday"), (None, None))


if __name__ == "__main__":
    unittest.main()
