"""What a job in another city must pay: the same savings, the same life, that country's tax."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jh import prefs, score, worth
from tests.test_score import job

FX = {"USD": 90.0, "SGD": 70.0, "AED": 24.5}
HOME = {"city": "Bengaluru", "people": 2, "owns": False, "rent": 50000, "spend": 70000}
SEARCH = {**prefs.DEFAULTS["search"], "comp_floor": 4500000, "comp_floor_remote": 4000000}


def rows(living=HOME, search=SEARCH):
    return {row["city"]: row for row in worth.everywhere(search, living, FX)}


class WorthTests(unittest.TestCase):
    def test_the_savings_stay_and_the_spending_follows_the_prices(self):
        singapore, home = rows()["Singapore"], worth.CITIES["Bengaluru"]
        costs = 12 * (50000 * 68.7 / home["rents"] + 70000 * 95.9 / home["prices"]) + (2160 + 2 * 498) * 70  # cover for the second one, a flight home for each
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
        twin = next(row for row in worth.everywhere(SEARCH, HOME, FX, same) if row["city"] == "Twin")
        self.assertAlmostEqual(twin["pay"] / 4500000, 1, places=2)

    def test_what_is_not_known_is_left_out(self):
        self.assertNotIn("Zurich", rows())  # no rate for the franc
        self.assertEqual(worth.everywhere({**SEARCH, "comp_floor": 0}, HOME, FX), [])
        self.assertEqual(worth.everywhere(SEARCH, {**HOME, "city": "Paris"}, FX), [])

    def test_unsaid_spending_is_the_typical_one(self):
        alone, two = ({"city": "Bengaluru", "people": people, "owns": False, "rent": 0, "spend": 0} for people in (1, 2))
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

    def test_the_better_of_the_two_lowest_pays_is_what_a_move_must_match(self):
        """Remote from a home of their own leaves more than an office job with a rent to pay."""
        own = {"city": "Ajmer", "people": 2, "owns": True, "rent": 0, "spend": 40000}
        search = {**SEARCH, "locations": ["Bengaluru", "Pune"]}
        best, other = worth.left_over(search, own)
        self.assertEqual((best[1:], other[1:]), ((4000000, "Ajmer"), (4500000, "Bengaluru")))
        self.assertEqual(worth.spending(own), (0, 40000))
        self.assertGreater(worth.spending(own, city="Bengaluru")[0], 40000)  # there they would pay a rent
        self.assertGreater(rows(own, search)["Bengaluru"]["pay"], 4500000)
        self.assertNotIn("Ajmer", rows(own, search))

    def test_what_they_said_grows_with_prices(self):
        from datetime import date
        inflation = {"2026": 5, "2027": 4.4}
        self.assertEqual(worth.grown(4500000, "2026-12-28", inflation, date(2026, 12, 29)), 4500000)
        self.assertEqual(worth.grown(4500000, "2026-12-28", inflation, date(2027, 12, 28)), 4700000)
        self.assertEqual(worth.grown(4500000, "2026-01-01", inflation, date(2028, 1, 1)), 4950000)  # a year nobody has a figure for yet: like the last one
        self.assertEqual(worth.grown(4500000, "", inflation), 4500000)
        self.assertEqual(worth.grown(4500000, "2026-01-01", {"2026": -3}, date(2026, 12, 31)), 4500000)

    def fetched(self, page):
        """What each address answers."""
        return mock.patch.object(worth, "fetch", side_effect=lambda url, agent="": next(text for part, text in page.items() if part in url))

    def test_rates_are_kept_for_a_week(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            answers = {"er-api": json.dumps({"rates": {"INR": 1, "USD": 0.0111, "XXX": 0}}), "imf.org": json.dumps({"values": {"PCPIPCH": {"IND": {"1999": 9, "2026": 5}}}}), "numbeo": "a new page nobody can read"}
            with self.fetched(answers) as fetch:
                said = worth.refresh(home, "INR")
                self.assertEqual((said["rates"]["fetched"], "ValueError" in said["costs"]["error"]), (True, True))
                self.assertFalse(worth.refresh(home, "INR")["rates"]["fetched"])
            self.assertEqual(sum("er-api" in call.args[0] for call in fetch.call_args_list), 1)
            self.assertEqual(worth.rates(home, "INR"), {"USD": 90.1})
            self.assertEqual(worth.kept(home, worth.RATES_PATH)["inflation"], {"2026": 5})
            self.assertEqual(worth.rates(home, "EUR"), {})
            self.assertEqual(worth.cities(home), worth.CITIES)

    def test_new_prices_are_believed_only_when_they_are_likely(self):
        row = '<td><a href="x" class="discreet_link">{}, {}</a></td> <td style="r">{}</td> <td style="r">{}</td>'
        page = [row.format(city.get("page", name), worth.COUNTRY[city["country"]], city["prices"] + 1, city["rents"]) for name, city in worth.CITIES.items() if "like" not in city and name != "Dubai"]
        page += [row.format("London", "Canada", 60, 30), row.format("Dubai", "United Arab Emirates", 6.6, 52.8)]
        with tempfile.TemporaryDirectory() as folder, self.fetched({"numbeo": "\n".join(page), "": "{}"}):
            home = Path(folder)
            self.assertIn("error", worth.refresh(home, "INR")["rates"])
            now = worth.cities(home)
            self.assertEqual((now["London"]["prices"], now["Ajmer"]["prices"], now["Dubai"]["prices"]), (86.2, 23.3, 66.1))
            self.assertEqual(worth.kept(home, worth.COSTS_PATH)["odd"], ["Dubai"])


if __name__ == "__main__":
    unittest.main()
