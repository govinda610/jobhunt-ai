"""Tests for jh/places.py: the country a job's location names, and where a remote job can be done from."""

import unittest

from jh import places


class CountryTests(unittest.TestCase):
    CASES = [
        ("Bengaluru, Karnataka, India", "IN"),
        ("Bangalore", "IN"),
        ("Hyderabad / Pune", "IN"),
        ("Mountain View, CA, United States", "US"),
        ("San Francisco", "US"),
        ("Remote - US", "US"),
        ("Remote (USA)", "US"),
        ("Amsterdam, Netherlands", "NL"),
        ("Stockholm", "SE"),
        ("Zürich", "CH"),
        ("Dubai, UAE", "AE"),
        ("Singapore", "SG"),
        ("Tokyo, Japan", "JP"),
        ("London, UK", "GB"),
        ("Remote", None),
        ("", None),
        (None, None),
        ("Anywhere in the world", None),
    ]

    def test_country_of(self):
        for location, expected in self.CASES:
            with self.subTest(location=location):
                self.assertEqual(places.country_of(location), expected)

    def test_a_us_city_name_inside_a_word_is_not_a_match(self):
        self.assertIsNone(places.country_of("Austinville Remote"))  # "austin" only as a whole word


class RemoteScopeTests(unittest.TestCase):
    CASES = [
        ("Remote - US", "US"),
        ("United States (Remote)", "US"),
        ("Remote", None),
        ("Remote, worldwide", "anywhere"),
        ("Anywhere", "anywhere"),
        ("Remote - India", "IN"),
        ("Remote (Global)", "anywhere"),
    ]

    def test_scope_of(self):
        for location, expected in self.CASES:
            with self.subTest(location=location):
                self.assertEqual(places.remote_scope_of(location), expected)


if __name__ == "__main__":
    unittest.main()
