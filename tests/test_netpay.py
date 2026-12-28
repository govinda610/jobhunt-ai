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


class CaliforniaTests(unittest.TestCase):
    def test_the_state_s_own_table_for_2026(self):
        """https://www.ftb.ca.gov/forms/ Form 540 2EZ tables for 2026: tax on a year's pay, standard deduction and personal credit counted, to the nearest dollar."""
        for status, pay, tax in (("single", 24999, 109), ("single", 88900, 3879), ("single", 99900, 4902), ("married", 190900, 8975), ("married", 198400, 9673)):
            self.assertAlmostEqual(net("usa", pay, state="california", status=status)["tax"] - net("usa", pay, state="texas", status=status)["tax"], tax, delta=1.5, msg=pay)

    def test_disability_insurance_has_no_ceiling(self):
        """https://edd.ca.gov/siteassets/files/pdf_pub_ctr/de3395.pdf: 1.3 percent of all wages in 2026."""
        self.assertAlmostEqual(net("usa", 300000, state="California")["contributions"] - net("usa", 300000, state="texas")["contributions"], 3900, places=2)

    def test_pay_above_what_was_checked_is_refused(self):
        with self.assertRaisesRegex(UsageError, "above"):
            net("usa", 3000000, state="california")


class NewYorkTests(unittest.TestCase):
    """NYS-50-T-NYS and NYS-50-T-NYC (1/26), example 3 of the exact calculation method: 50,000 a month with 3 exemptions. Without them the same
    taxable pay is a year's pay of 597,000.80. The published tables round at each bracket, up to 5 a year."""

    def more_than_texas(self, state, status, gross=597000.8):
        return net("usa", gross, state=state, status=status)["tax"] - net("usa", gross, state="texas", status=status)["tax"]

    def test_the_state_s_example(self):
        self.assertAlmostEqual(self.more_than_texas("new york", "single"), 12 * 3576.63, delta=5)
        self.assertAlmostEqual(self.more_than_texas("new york", "married"), 12 * 3622.09, delta=5)

    def test_the_yearly_schedule(self):
        for status, taxable, tax in (("single", 80650, 4190), ("single", 265400, 19091), ("married", 157650, 9388), ("married", 373200, 27600)):
            self.assertAlmostEqual(self.more_than_texas("new york", status, taxable + (7400 if status == "single" else 7950)), tax, delta=5)

    def test_the_city_adds_its_own(self):
        self.assertAlmostEqual(self.more_than_texas("New York City", "single"), 12 * (3576.63 + 2070.50), delta=5)

    def test_family_leave_and_disability_stop_at_their_most(self):
        """https://paidfamilyleave.ny.gov/2026: at most 411.91; disability at most 60 cents a week."""
        found = net("usa", 200000, state="new york city")["contributions"] - net("usa", 200000, state="texas")["contributions"]
        self.assertAlmostEqual(found, 411.91 + 31.20, places=2)


class GermanyTests(unittest.TestCase):
    def test_the_finance_ministry_s_calculator_for_2026(self):
        """https://www.bmf-steuerrechner.de, wage tax 2026: a year's pay, statutory insurance, extra health rate 2.9, no children, no church tax. Wage tax + solidarity surcharge."""
        single = ((30000, 2248), (45000, 5570), (70000, 12220), (95000, 21343 + 118.16), (150000, 44193 + 2430.61), (320000, 116310 + 6397.05))
        married = ((30000, 0), (45000, 1850), (70000, 6952), (95000, 13580), (150000, 33112), (320000, 104456 + 5745.08))
        for status, figures in (("single", single), ("married", married)):
            for gross, tax in figures:
                self.assertAlmostEqual(net("germany", gross, status=status)["tax"], tax, places=1, msg=(status, gross))

    def test_the_insurance_s_own_example_and_its_ceilings(self):
        """https://www.kuenstlersozialkasse.de, values for 2026: on 10,000 a year 158.33 a month and half the extra health rate (1.45 percent); unemployment 1.3 percent is on top."""
        self.assertAlmostEqual(net("germany", 10000)["contributions"], 12 * 158.33 + 145 + 130, delta=0.1)
        self.assertEqual(net("germany", 120000)["contributions"], net("germany", 200000)["contributions"])


class SwitzerlandTests(unittest.TestCase):
    def test_the_canton_s_table(self):
        """https://www.zh.ch/quellensteuer-tarife, 2026, tariffs A0 and B0 without church tax: percent of a month's gross."""
        for month, single, married in ((7575, 8.32, None), (15000 + 675, 15.68, 12.15), (17000, 16.77, 13.36), (22000, 20.37, 17.24)):
            for status, percent in (("single", single), ("married", married)):
                if percent is not None:
                    self.assertAlmostEqual(net("switzerland", month * 12, state="Zürich", status=status)["tax"], month * 12 * percent / 100, places=2, msg=(month, status))

    def test_what_is_paid_in(self):
        """The canton's own basis for the table: 5.3 percent, 1.1 and 1.0 up to 148,200 (1,630.20 and 1,482 at most), 6.5 for the pension fund."""
        self.assertAlmostEqual(net("switzerland", 200000, state="zurich")["contributions"], 200000 * (0.053 + 0.065) + 1630.20 + 1482, places=2)

    def test_another_canton_is_refused(self):
        with self.assertRaisesRegex(UsageError, "canton"):
            net("switzerland", 120000, state="geneva")


class JapanTests(unittest.TestCase):
    rules = netpay.ABROAD["japan"]

    def test_the_tax_agency_s_worked_example_for_2026(self):
        """https://www.nta.go.jp/publication/pamph/gensen/nencho2026/pdf/201.pdf: Yamakawa Taro, paid 8,970,000."""
        self.assertEqual(netpay.japan_income(8970000, self.rules), 7020000)
        self.assertEqual(netpay.step(self.rules["basic_relief"], 7020000), 620000)
        self.assertEqual(netpay.slab_tax(2146000, self.rules["slabs"]), 117100)

    def test_minato_ward_s_worked_example_of_resident_tax(self):
        """https://www.city.minato.tokyo.jp/kazei/keisan.html: Mita Taro, paid 6,521,000; 255,800 a year (it drops what is under 100 yen, twice)."""
        self.assertEqual(netpay.japan_income(6521000, self.rules), 4776000)
        self.assertAlmostEqual(netpay.japan_resident_tax(2534000, 330000, self.rules), 255800, delta=200)

    def test_insurance_follows_the_tokyo_table(self):
        """https://www.kyoukaikenpo.or.jp/assets/R8_13tokyo.pdf: at 500,000 a month 24,625 + 575 + 45,750; at 1,400,000 the highest of each. And 0.5 percent of pay for unemployment."""
        self.assertAlmostEqual(net("japan", 6000000)["contributions"], 12 * (24625 + 575 + 45750 + 2500), places=2)
        self.assertAlmostEqual(net("japan", 16800000)["contributions"], 12 * (68457.5 + 1598.5 + 59475 + 7000), places=2)

    def test_a_husband_or_wife_without_an_income_lowers_the_tax(self):
        self.assertLess(net("japan", 8000000, status="married")["tax"], net("japan", 8000000)["tax"])
        self.assertEqual(net("japan", 20000000, status="married")["tax"], net("japan", 20000000)["tax"])


class RuleTests(unittest.TestCase):
    def test_nothing_is_taken_off_a_salary_in_the_emirates(self):
        self.assertEqual(net("uae", 240000)["in_hand_monthly"], 20000)

    def test_every_country_names_its_year_its_pages_and_what_it_leaves_out(self):
        for country in netpay.ABROAD:
            found = net(country, 100000, state="zurich" if country == "switzerland" else "texas")
            self.assertTrue(found["year"] and found["assumes"] and all(url.startswith("https://") for url in found["source"]), country)

    def test_an_unknown_country_is_refused(self):
        with self.assertRaises(UsageError):
            net("france", 100000)


if __name__ == "__main__":
    unittest.main()
