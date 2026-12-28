"""Tests for the filters on the app's Jobs page (workspace.filtered): held against every job, and silent ones never dropped unasked."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jh import db
from jh.timeutil import iso, utc_now
from kabootar import workspace


class FilterTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        (self.home / "profile").mkdir()
        (self.home / "profile" / "preferences.toml").write_text('[search]\ncomp_currency = "INR"\n[fx]\nUSD = 90\n')
        now = iso(utc_now())
        with db.connect(self.home / "jh.db") as conn:
            db.migrate(conn)
            for name, rating in (("Moth Mills", 4.4), ("Kite Works", None)):
                conn.execute("INSERT INTO companies (name, rating, created_at, updated_at) VALUES (?, ?, ?, ?)", (name, rating, now, now))
            for n, (title, company, place, pay, currency, years, posted) in enumerate((
                    ("Rupees", 1, "Bangalore, India", 2_000_000, "INR", "3+ years", now), ("Dollars", 1, "Remote, India", 50_000, "USD", "8+ years", "2026-01-01T00:00:00Z"),
                    ("Silent", 2, "Pune", None, None, None, now), ("Little", 2, "Pune", 600_000, "INR", "1+ years", now))):
                conn.execute("INSERT INTO jobs (company_id, canonical_url, title, location, comp_max, comp_currency, exp_text, posted_at, first_seen, last_seen, fit, sources) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 70, 'naukri')",
                             (company, f"https://a.example/{n}", title, place, pay, currency, years, posted, now, now))

    def left(self, **wanted):
        with mock.patch.object(workspace, "MOST_ROWS", 0):
            return {job["title"] for job in workspace.filtered(self.home, wanted, {})["jobs"]}

    def test_each_filter(self):
        self.assertEqual(self.left(pay=1_500_000), {"Rupees", "Dollars", "Silent"})  # 50,000 dollars are 45 lakh rupees
        self.assertEqual(self.left(pay=1_500_000, statedOnly=True), {"Rupees", "Dollars"})
        self.assertEqual(self.left(years=3), {"Rupees", "Silent", "Little"})
        self.assertEqual(self.left(years=3, statedOnly=True), {"Rupees", "Little"})
        self.assertEqual(self.left(rating=4, statedOnly=True), {"Rupees", "Dollars"})
        self.assertEqual(self.left(place="Bengaluru"), {"Rupees"})
        self.assertEqual(self.left(remote=True), {"Dollars"})
        self.assertEqual(self.left(posted=7, company="Moth Mills", source="Naukri"), {"Rupees"})

    def test_what_is_left_is_counted_and_comes_next(self):
        with mock.patch.multiple(workspace, MOST_ROWS=0, MOST_HITS=2):
            first = workspace.filtered(self.home, {}, {})
            self.assertEqual((len(first["jobs"]), first["left"]["found"]), (2, 2))
            then = workspace.filtered(self.home, {}, {"found": 2})
            self.assertEqual((len(then["jobs"]), then["left"]["found"]), (2, 0))
            self.assertEqual(len({job["id"] for job in first["jobs"] + then["jobs"]}), 4)


if __name__ == "__main__":
    unittest.main()
