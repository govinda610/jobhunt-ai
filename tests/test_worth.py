"""What a job in another city must pay: the same savings, the same life, that country's tax."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jh import prefs, score, worth
from tests.test_score import job

FX = {"USD": 90.0, "SGD": 70.0, "AED": 24.5}
HOME = {"city": "Bengaluru", "people": 2, "rent": 50000, "spend": 70000}
SEARCH = {**prefs.DEFAULTS["search"], "comp_floor": 4500000, "comp_floor_remote": 4000000}


def rows(living=HOME, search=SEARCH):
    return {row["city"]: row for row in worth.everywhere(search, living, FX)}


class WorthTests(unittest.TestCase):
    def test_the_savings_stay_and_the_spending_follows_the_prices(self):
        singapore, home = rows()["Singapore"], worth.CITIES["Bengaluru"]
        costs = 12 * (50000 * 68.7 / home["rents"] + 70000 * 95.9 / home["prices"])
        saved = worth.in_hand("india", None, 4500000) - 12 * 120000
        left = worth.in_hand("singapore", None, singapore["pay"]) * 70 - costs
        self.assertGreaterEqual(left, saved)
        self.assertLess(left, saved + 0.02 * singapore["at_home"])  # and no more than that: the last digits are rounded up

    def test_who_spends_more_needs_more_and_no_tax_needs_less(self):
        modest = {**HOME, "rent": 20000, "spend": 30000}
        for city in ("Singapore", "Dubai", "San Francisco"):
            self.assertLess(rows(modest)[city]["pay"], rows()[city]["pay"])
        self.assertEqual(worth.in_hand("uae", None, 300000), 300000)

    def test_a_city_like_home_needs_the_same(self):
        same = {**worth.CITIES, "Twin": worth.CITIES["Bengaluru"]}
        with mock.patch.object(worth, "CITIES", same):
            self.assertAlmostEqual(rows()["Twin"]["pay"] / 4500000, 1, places=2)

    def test_what_is_not_known_is_left_out(self):
        self.assertNotIn("Zurich", rows())  # no rate for the franc
        self.assertEqual(worth.everywhere({**SEARCH, "comp_floor": 0}, HOME, FX), [])
        self.assertEqual(worth.everywhere(SEARCH, {**HOME, "city": "Paris"}, FX), [])

    def test_unsaid_spending_is_the_typical_one(self):
        alone, two = ({"city": "Bengaluru", "people": people, "rent": 0, "spend": 0} for people in (1, 2))
        self.assertEqual([round(part) for part in worth.spending(alone)], [29244, 36797])
        self.assertEqual([round(part) for part in worth.spending(two)], [48968, 73594])

    def test_a_job_abroad_is_measured_by_its_own_place(self):
        search = prefs.scoring({**prefs.DEFAULTS, "search": SEARCH, "living": HOME, "fx": FX})
        need = search["floors"]["singapore"]
        pays = lambda amount, **where: score.pay_part(job(comp_max=amount, comp_currency="INR", **where), search, 10)[0]  # noqa: E731
        self.assertEqual(pays(need, location="Singapore"), 10)
        self.assertEqual(pays(need - 1, location="Singapore"), 0)
        self.assertEqual(pays(4500000, location="Bengaluru"), 10)
        self.assertEqual(pays(4000000, location="Remote, India", remote=1), 10)
        self.assertEqual(pays(4000000, location="Singapore", remote=1, remote_scope="anywhere"), 10)
        self.assertEqual(pays(4000000, location="Singapore", remote=1, remote_scope="SG"), 0)
        self.assertEqual(pays(4500000, location="Paris"), 10)  # no figures for France: home's lowest pay
        self.assertEqual(score.move_floor(job(location="Denver, United States"), search)[1], "US")
        self.assertEqual(search["floors"]["US"], min(row["at_home"] for row in rows().values() if row["country"] == "US"))

    def test_rates_are_kept_for_a_week(self):
        with tempfile.TemporaryDirectory() as folder:
            home, answer = Path(folder), mock.MagicMock()
            answer.__enter__.return_value.read.return_value = json.dumps({"rates": {"INR": 1, "USD": 0.0111, "XXX": 0}}).encode()
            with mock.patch.object(worth.urllib.request, "urlopen", return_value=answer) as fetch:
                self.assertTrue(worth.refresh_rates(home, "INR")["fetched"])
                self.assertFalse(worth.refresh_rates(home, "INR")["fetched"])
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(worth.rates(home, "INR"), {"USD": 90.1})
            self.assertEqual(worth.rates(home, "EUR"), {})


if __name__ == "__main__":
    unittest.main()
