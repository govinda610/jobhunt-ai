"""Somebody inside before a cold application: whom to ask, and when to stop waiting (jh/referral.py)."""

import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from jh import act, cmd_network, db, referral
from jh.timeutil import iso, utc_now

NOW = utc_now()


def days_ago(days):
    return iso(NOW - timedelta(days=days))


class ReferralTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.conn = db.connect(Path(folder.name) / "jh.db")
        self.addCleanup(self.conn.close)
        db.migrate(self.conn)
        self.conn.execute("INSERT INTO companies (id, name, created_at, updated_at) VALUES (1, 'Acme', ?, ?)", (days_ago(9), days_ago(9)))
        self.conn.execute("INSERT INTO jobs (id, company_id, canonical_url, title, posted_at, first_seen, last_seen, status) VALUES (1, 1, 'https://acme.test/1', 'AI Engineer', ?, ?, ?, 'new')", (days_ago(3), days_ago(3), days_ago(3)))

    def knows(self, number, name, title, connected="yes", **more):
        row = {"id": number, "name": name, "title": title, "company_id": 1, "connected": connected, "kind": "first-degree", "strength": 3, "created_at": days_ago(400), "updated_at": days_ago(400), **more}
        self.conn.execute(f"INSERT INTO contacts ({', '.join(row)}) VALUES ({', '.join('?' for _ in row)})", tuple(row.values()))

    def ask(self, contact, state="done", days=1, kind="referral_ask"):
        return {"id": 7, "kind": kind, "target": f"contact:{contact}", "state": state, "created_at": days_ago(days), "approved_at": days_ago(days), "done_at": days_ago(days), "expires_at": iso(NOW + timedelta(days=1))}

    def standing(self, *requests):
        return referral.standing(self.conn, 1, list(requests), NOW)

    def test_nobody_inside_means_go(self):
        self.knows(1, "Ana Stranger", "Engineer", connected="no")
        self.assertEqual((self.standing()["advice"], self.standing()["inside"]), ("go", []))

    def test_who_knows_them_comes_before_who_is_important(self):
        self.knows(1, "Big Name", "Director, AI Research")
        self.knows(2, "Old Friend", "Product Manager", last_contact="2022-09-08T00:00:00Z", strength=5)
        self.knows(3, "Peer", "Senior Data Scientist")
        self.knows(4, "Classmate", "Consultant", kind="alumni")
        found = self.standing()
        self.assertEqual([one["name"] for one in found["inside"]], ["Old Friend", "Classmate", "Peer"])
        self.assertEqual((found["advice"], found["more"]), ("ask", 1))
        self.assertEqual(found["inside"][0]["why"], "you last wrote in 2022")

    def test_one_reminder_after_a_week_without_an_answer(self):
        self.knows(1, "Peer", "Senior Data Scientist")
        ask = {**self.ask(1, days=8), "body": "Hi Peer"}
        names = lambda *requests: [one["name"] for one in cmd_network.no_answer(self.conn, requests, NOW)]
        self.assertEqual(names(ask), ["Peer"])
        self.assertEqual(names({**self.ask(1, days=3), "body": ""}), [])
        self.assertEqual(names(ask, self.ask(1, "rejected", days=1, kind="follow_up")), [])
        self.conn.execute("INSERT INTO events (created_at, direction, kind, target, state) VALUES (?, 'in', 'reply', 'contact:1', 'logged')", (days_ago(1),))
        self.assertEqual(names(ask), [])

    def test_an_ask_has_five_days(self):
        self.knows(1, "Peer", "Senior Data Scientist")
        self.assertEqual(self.standing(self.ask(1, "proposed"))["advice"], "yours")
        self.assertEqual(self.standing(self.ask(1, days=2))["advice"], "wait")
        self.assertEqual(self.standing(self.ask(1, days=2))["until"], iso(NOW + timedelta(days=3)))
        self.assertEqual(self.standing(self.ask(1, days=6))["advice"], "go")
        self.assertEqual(self.standing(self.ask(1, days=60))["advice"], "ask")
        self.conn.execute("INSERT INTO events (created_at, direction, kind, target, state) VALUES (?, 'in', 'reply', 'contact:1', 'logged')", (days_ago(1),))
        self.assertEqual(self.standing(self.ask(1, days=2))["advice"], "answered")

    def test_a_no_to_one_person_leaves_the_others(self):
        self.knows(1, "Peer", "Senior Data Scientist")
        self.assertEqual(self.standing(self.ask(1, "rejected"))["advice"], "go")
        self.knows(2, "Another", "Engineer")
        found = self.standing(self.ask(1, "rejected"))
        self.assertEqual((found["advice"], [one["name"] for one in found["inside"]]), ("ask", ["Another"]))

    def test_requests_about_others_dont_count_and_an_old_opening_is_marked(self):
        self.knows(1, "Peer", "Senior Data Scientist")
        self.assertEqual(self.standing(self.ask(99), self.ask(1, kind="connect"))["advice"], "ask")
        self.assertFalse(self.standing()["aging"])
        self.conn.execute("UPDATE jobs SET posted_at = ?", (days_ago(30),))
        self.assertTrue(self.standing()["aging"])


class WordsTests(unittest.TestCase):
    def test_what_gives_a_mass_mailing_away_is_said_to_the_writer(self):
        plain = "Hi Ana, we worked at Acme at the same time. Your team has an opening for an AI Engineer (https://acme.test/1). Would you refer me, or tell me who to talk to?"
        self.assertEqual(act.reads_like_a_form(plain, []), [])
        self.assertIn("opens like another", act.reads_like_a_form(plain, ["Hey Ravi, we worked at Acme at the same time. How are you?"])[0])
        stiff = "Hi Ana, I cut errors by 20%, calls by 40% and cost by 3x \u2014 happy to send a blurb you can forward."
        self.assertEqual(len(act.reads_like_a_form(stiff, [])), 3)


if __name__ == "__main__":
    unittest.main()
