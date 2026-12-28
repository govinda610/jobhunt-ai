"""Net pay abroad (jh/netpay.py), against what each country's own authority published or its own calculator said on 2026-12-28."""

import unittest

from jh import netpay
from jh.shared import UsageError


def net(country, gross, **terms):
    return netpay.take_home(None, country, {"fixed": gross, **terms})


class UkTests(unittest.TestCase):
    def test_hmrc_take_home_calculator_for_2026_27(self):
        """https://www.tax.service.gov.uk/estimate-paye-take-home-pay, yearly pay, no tax code, no pension.
        It rounds the allowance up to 12,579 as payroll does (tax code 1257L), so its tax is up to 3.60 lower than the law's."""
        for gross, tax, insurance, home in ((60000, 7540 + 3888.40, 3210.60, 45361), (110000, 7540 + 25888.40, 4210.60, 72361), (200000, 7540 + 34976 + 33687, 6010.60, 117786.40)):
            found = net("uk", gross)
            self.assertAlmostEqual(found["tax"], tax, delta=3.7, msg=gross)
            self.assertAlmostEqual(found["contributions"], insurance, places=1, msg=gross)
            self.assertAlmostEqual(found["net_year"], home, delta=4, msg=gross)


class UsaTests(unittest.TestCase):
    def test_the_annual_table_of_irs_publication_15_t_for_2026(self):
        """https://www.irs.gov/pub/irs-prior/p15t--2026.pdf: tax withheld at a yearly wage. Its table is for wages less 8,600 (single) or 12,900 (married)."""
        for wage, single in ((19900, 1240), (57900, 5800), (113200, 17966), (209275, 41024), (263725, 58448), (648100, 192979.25)):
            self.assertAlmostEqual(net("usa", wage + 8600, state="texas")["tax"], single, places=2)
        for wage, married in ((44100, 2480), (120100, 11600), (230700, 35932), (422850, 82048), (531750, 116896), (788000, 206583.50)):
            self.assertAlmostEqual(net("usa", wage + 12900, state="Texas", status="married")["tax"], married, places=2)

    def test_social_security_stops_at_its_ceiling_and_medicare_does_not(self):
        """https://www.ssa.gov/news/en/cola/factsheets/2026.html: 7.65 percent up to 184,500; 1.45 on all; 0.9 more above 200,000 (250,000 together)."""
        self.assertAlmostEqual(net("usa", 1000, state="texas")["contributions"], 76.50)  # Publication 15's own example
        self.assertAlmostEqual(net("usa", 300000, state="texas")["contributions"], 184500 * 0.062 + 300000 * 0.0145 + 100000 * 0.009, places=2)
        self.assertAlmostEqual(net("usa", 300000, state="texas", status="married")["contributions"], 184500 * 0.062 + 300000 * 0.0145 + 50000 * 0.009, places=2)

    def test_a_state_nobody_checked_is_refused(self):
        for state in ("", "ohio"):
            with self.assertRaisesRegex(UsageError, "Texas"):
                net("usa", 100000, state=state)


class SingaporeTests(unittest.TestCase):
    def test_iras_sample_calculations(self):
        """https://www.iras.gov.sg/... sample-income-tax-calculations: tax on a chargeable income; ours takes 1,000 of relief off first."""
        for chargeable, tax in ((34750, 366.25), (234100, 27629), (80000, 3350), (320000, 44550), (1000000, 199150)):
            self.assertAlmostEqual(net("singapore", chargeable + 1000)["tax"], tax, places=2)


class RuleTests(unittest.TestCase):
    def test_nothing_is_taken_off_a_salary_in_the_emirates(self):
        self.assertEqual(net("uae", 240000)["in_hand_monthly"], 20000)

    def test_every_country_names_its_year_its_pages_and_what_it_leaves_out(self):
        for country in netpay.ABROAD:
            found = net(country, 100000, state="texas")
            self.assertTrue(found["year"] and found["assumes"] and all(url.startswith("https://") for url in found["source"]), country)

    def test_an_unknown_country_is_refused(self):
        with self.assertRaises(UsageError):
            net("france", 100000)


if __name__ == "__main__":
    unittest.main()
