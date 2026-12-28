"""Tests for the terms of offers (jh/offers.py)."""

from datetime import timedelta

from jh import offers
from jh.shared import UsageError
from jh.timeutil import iso
from tests.test_applications import NOW, AppCase, ago


class OfferTests(AppCase):
    def setUp(self):
        super().setUp()
        self.app = self.add(at=ago(days=20))["id"]
        self.record(self.app, "offer", when=iso(NOW + timedelta(days=5)), note="24 LPA fixed, 2 LPA variable")

    def change(self, changes, *how, **more):
        with self.conn:
            return offers.change(self.conn, self.app, changes, *how, **more)

    def first(self):
        return offers.overview(self.conn, self.home)["offers"][0]

    def test_an_offer_nobody_wrote_out_is_read_from_the_words(self):
        offer = self.first()
        self.assertEqual((offer["terms"]["fixed"], offer["terms"]["variable"], offer["terms"]["from"]), (2400000, 200000, "note"))
        self.assertGreater(offer["net"]["in_hand_monthly"], 100000)

    def test_every_offer_in_the_same_terms(self):
        self.change({"currency": "INR", "fixed": "24,00,000", "variable": "400000", "joining_bonus": "100000", "stock": "800000"})
        offer = self.first()
        self.assertEqual((offer["steady_year"], offer["first_year"], offer["stock_year"], offer["country"]), (2720000, 2820000, 100000, "india"))

    def test_a_country_without_checked_rules_says_so_and_shows_the_rest(self):
        self.change({"country": "France", "currency": "EUR", "fixed": 70000})
        offer = self.first()
        self.assertIn("france", offer["why_not"])
        self.assertEqual(offer["steady_year"], 70000)

    def test_the_bot_cannot_undo_what_the_person_corrected_unless_a_newer_mail_says_so(self):
        self.change({"fixed": 2500000}, "person")
        with self.assertRaisesRegex(UsageError, "fixed"):
            self.change({"fixed": 2400000})
        self.change({"variable": 100000})
        self.change({"fixed": 2600000}, newer=True)
        self.assertEqual(self.first()["terms"]["fixed"], 2600000)

    def test_numbers_in_full_only(self):
        for wrong in ({"fixed": "24 lakh"}, {"payout": 80}, {"fixed": -1}, {"salary": 1}):
            with self.assertRaises(UsageError):
                self.change(wrong)

    def test_the_present_pay_beside_them(self):
        self.assertIsNone(offers.overview(self.conn, self.home)["present"])
        offers.change_present(self.home, {"currency": "INR", "fixed": 1800000}, "person")
        self.assertEqual(offers.overview(self.conn, self.home)["present"]["steady_year"], 1800000)
