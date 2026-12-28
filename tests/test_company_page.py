"""Tests for a company's page (kabootar/company.py): the card, pay, ratings near the person, and follow / never show me."""

import json
from pathlib import Path
from unittest import mock

from jh import jobs_store, prefs
from jh.shared import UsageError
from kabootar import asks, company
from tests.test_applications import AppCase, ago

CARD = """# Acme

Card date: 2026-11-02 (refresh before any interview)

## Verdict (one line)
Worth applying.

## Reviews
- Rating: 4.1 on AmbitionBox
- Long hours in the warehouse (Loader, Delhi, Oct 2026, Glassdoor)
- Managers listen (Data Analyst, Pune, Sep 2026,
  AmbitionBox)

## Interview process
- Asked: {{question}} (reported by {{n}})
- Asked: a window function (reported by 3)

## Red flags
- None found
"""


class CompanyPageTests(AppCase):
    def setUp(self):
        super().setUp()
        settings = prefs.load(self.home)
        settings["search"] = {**settings["search"], "roles": ["Data Analyst"], "locations": ["Pune"], "fit_bar": 0}
        patch = mock.patch.object(prefs, "load", return_value=settings)
        patch.start()
        self.addCleanup(patch.stop)
        self.app = self.add(at=ago(days=3))["id"]
        self.id = self.conn.execute("SELECT id FROM companies WHERE name = 'Acme'").fetchone()[0]

    def page(self):
        return company.company(self.home, self.id)

    def card(self, text=CARD, name="acme.md"):
        (self.home / "companies").mkdir(exist_ok=True)
        (self.home / "companies" / name).write_text(text)

    def test_without_a_card_it_still_says_what_is_known(self):
        page = self.page()
        self.assertEqual((page["name"], page["card"], page["pay"], page["ratings"], page["applications"]), ("Acme", None, [], [], [self.app]))

    def test_the_card_in_parts_with_what_is_close_to_the_person_first(self):
        self.card()
        card = self.page()["card"]
        self.assertEqual((card["at"], card["verdict"], card["interviews"]), ("2026-11-02", ["Worth applying."], ["Asked: a window function (reported by 3)"]))
        self.assertEqual([said["near"] for said in card["reviews"]], [True, False])
        self.assertEqual(card["reviews"][0]["text"], "Managers listen (Data Analyst, Pune, Sep 2026, AmbitionBox)")

    def test_a_card_path_outside_the_workspace_is_not_read(self):
        outside = Path(self.home).parent / "secret.md"
        with self.conn:
            self.conn.execute("UPDATE companies SET card_path = ?", (str(outside),))
        outside.write_text(CARD)
        self.addCleanup(outside.unlink)
        self.assertIsNone(self.page()["card"])

    def test_pay_low_and_high_together_the_persons_role_first_and_broken_lines_left_out(self):
        (self.home / "pay").mkdir(exist_ok=True)
        note = {"company": "Acme", "city": "Pune", "currency": "INR", "basis": "ctc", "source": "levels.fyi"}
        rows = [{**note, "role_family": "Cook", "date": "2026-12-01", "figure": 5e5}, {**note, "role_family": "Data Analyst", "date": "2026-10-01", "figure": 14e5}, {**note, "role_family": "Data Analyst", "date": "2026-10-01", "figure": 20e5},
                {**note, "company": "Other", "role_family": "Data Analyst", "date": "2026-10-01", "figure": 9e5}]
        (self.home / "pay" / "observations.jsonl").write_text("\n".join(["not json", '"text"', *map(json.dumps, rows)]) + "\n")
        self.assertEqual([(row["role"], row["low"], row["high"]) for row in self.page()["pay"]], [("Data Analyst", 14e5, 20e5), ("Cook", 5e5, 5e5)])

    def test_follow_never_and_neither(self):
        for act, expected in (("follow", ("target", 0)), ("never", ("target", 1)), ("show", ("target", 0)), ("unfollow", ("discovered", 0))):
            company.change(self.home, self.id, act)
            self.assertEqual(tuple(jobs_store.get_company(self.conn, "Acme")[key] for key in ("tier", "never")), expected)  # back in the lists, still followed
        with self.assertRaises(UsageError):
            company.change(self.home, self.id, "target")

    def test_a_button_asks_the_bot_in_known_words_only(self):
        self.assertIn("Acme (jh company", asks.note(self.home, "company", self.id))
        with self.assertRaises(UsageError):
            asks.note(self.home, "anything", 1)
