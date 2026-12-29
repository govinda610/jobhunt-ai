"""Tests for jh/audit.py: outward browser actions with no approval behind them."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from jh import audit, db
from jh.shared import UsageError, open_db
from jh.timeutil import iso

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


def stamp(minutes):
    return (NOW + timedelta(minutes=minutes)).isoformat(timespec="seconds")


def at(minutes):
    """A time as jh stores it."""
    return iso(NOW + timedelta(minutes=minutes))


def click(minutes, name, client="career", outcome="ok", url="https://www.linkedin.com/in/someone/"):
    return {"time": stamp(minutes), "client": client, "tool": "browser_click", "url": url, "outcome": outcome,
            "role": "button", "name": name}


def unasked(minutes, action, client="career", url="https://www.linkedin.com/messaging/thread/1/"):
    return {"time": stamp(minutes), "client": client, "tool": "browser_click", "url": url, "outcome": "unasked",
            "gated": False, "action": action}


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with open_db(self.home):
            pass
        self.log = self.home / "browser-actions.jsonl"
        self.log.write_text("")
        self.settings = {"action_log": str(self.log), "client": "career"}

    def write(self, *rows):
        with self.log.open("a") as file:
            for row in rows:
                file.write(json.dumps(row) + "\n")

    def approval(self, approved_minutes, done_minutes=None, kind="message", started_minutes=None):
        started_minutes = approved_minutes if started_minutes is None else started_minutes
        with closing(sqlite3.connect(self.home / db.DB_FILENAME)) as conn, conn:
            conn.execute("""INSERT INTO events (created_at, direction, kind, target, state, approved_by, approved_at,
                            done_at, expires_at, started_at) VALUES (?, 'out', ?, 'contact:1', ?, 'telegram:1', ?, ?, ?, ?)""",
                         (at(approved_minutes - 5), kind, "done" if done_minutes is not None else "approved",
                          at(approved_minutes), None if done_minutes is None else at(done_minutes),
                          at(approved_minutes + 48 * 60), at(started_minutes) if started_minutes is not False else None))

    def run_audit(self):
        result = audit.run(self.home, self.settings, now=NOW + timedelta(hours=1))
        audit.mark_read(self.home, result)
        return result

    def test_their_resume_in_a_form_needs_no_yes_and_the_submit_does(self):
        flagged = lambda action: audit.is_outward({"outcome": "unasked", "action": action})  # noqa: E731
        self.assertFalse(flagged('send the file resume.pdf (from this machine) to the website with [6798] button "Select files"'))
        self.assertTrue(flagged('send the file bank-statement.pdf (from this machine) to the website with [6798] button "Select files"'))
        self.assertTrue(flagged('click [9] button "Submit"'))

    def test_the_first_run_only_starts_watching(self):
        self.write(unasked(-30, 'click [5] button "Send"'))
        result = self.run_audit()
        self.assertTrue(result["started"])
        self.assertEqual(result["uncovered"], [])
        self.write(unasked(10, 'click [5] button "Send"'))
        self.assertEqual(len(self.run_audit()["uncovered"]), 1)

    def test_nothing_happened_means_nothing_to_report(self):
        self.run_audit()
        result = self.run_audit()
        self.assertEqual((result["checked"], result["outward"], result["uncovered"]), (0, 0, []))

    def test_an_unapproved_send_is_reported_once(self):
        self.run_audit()
        self.write(unasked(5, 'click [5] button "Send"'))
        [found] = self.run_audit()["uncovered"]
        self.assertEqual((found["site"], found["what"]), ("www.linkedin.com", 'click [5] button "Send"'))
        self.assertEqual(self.run_audit()["uncovered"], [])

    def test_signing_in_or_making_an_account_needs_no_yes(self):
        audit.run(self.home, self.settings, NOW)
        self.write({**unasked(1, 'click [5] button "Submit"'), "account": True})
        self.assertEqual(audit.run(self.home, self.settings, NOW)["uncovered"], [])

    def test_an_approved_action_in_progress_covers_it(self):
        self.run_audit()
        self.approval(0)
        self.write(unasked(5, 'click [9] button "Submit application"'))
        self.assertEqual(self.run_audit()["uncovered"], [])

    def test_an_approval_that_was_not_started_covers_nothing(self):
        self.run_audit()
        self.approval(0, started_minutes=False)
        self.write(unasked(5, 'click [9] button "Send"'))
        self.assertEqual(len(self.run_audit()["uncovered"]), 1)

    def test_an_approval_covers_only_its_kind_of_action(self):
        self.run_audit()
        self.approval(0, kind="profile_refresh")
        self.approval(0, kind="message")
        self.write(unasked(5, 'click [9] button "Post"'), click(6, "Connect"), unasked(7, 'click [2] button "Pay now"'),
                   unasked(8, 'click [9] button "Send"'))
        self.assertEqual([item["what"] for item in self.run_audit()["uncovered"]],
                         ['click [9] button "Post"', "Connect", 'click [2] button "Pay now"'])

    def test_a_refresh_covers_no_message(self):
        self.run_audit()
        self.approval(0, kind="profile_refresh")
        self.write(unasked(5, 'click [9] button "Send"'))
        self.assertEqual(len(self.run_audit()["uncovered"]), 1)

    def test_a_line_still_being_written_is_read_next_time(self):
        self.run_audit()
        line = json.dumps(unasked(5, 'click [5] button "Send"')) + "\n"
        with self.log.open("a") as file:
            file.write(line[:40])
        self.assertEqual(self.run_audit()["checked"], 0)
        with self.log.open("a") as file:
            file.write(line[40:])
        self.assertEqual(len(self.run_audit()["uncovered"]), 1)

    def test_what_nobody_was_told_is_reported_again(self):
        self.run_audit()
        self.write(unasked(5, 'click [5] button "Send"'))
        for _ in range(2):
            self.assertEqual(len(audit.run(self.home, self.settings, now=NOW)["uncovered"]), 1)

    def test_an_approval_long_done_covers_nothing_later(self):
        self.run_audit()
        self.approval(-120, done_minutes=-100)
        self.write(unasked(5, 'click [5] button "Send"'))
        self.assertEqual(len(self.run_audit()["uncovered"]), 1)

    def test_ordinary_and_other_clients_actions_are_ignored(self):
        self.run_audit()
        self.write(click(1, "Jobs"), click(2, "Posts"), click(3, "Send", client="someone-else"),
                   unasked(4, 'press Enter in searchbox "Search" (may send what was typed: \'ml jobs\')'),
                   unasked(5, 'click [3] button "Apply filters"'), click(6, "Connect", outcome="error"))
        result = self.run_audit()
        self.assertEqual((result["outward"], result["uncovered"]), (0, []))

    def test_a_message_sent_with_enter_counts_whatever_it_says(self):
        self.run_audit()
        self.write(unasked(5, 'press Enter in textbox "Write a message" (may send what was typed: \'still searching, '
                              'can we sort it?\')'))
        self.assertEqual(len(self.run_audit()["uncovered"]), 1)

    def test_a_connect_click_counts_even_though_the_browser_does_not_flag_it(self):
        self.run_audit()
        self.write(click(5, "Connect"))
        self.assertEqual([item["what"] for item in self.run_audit()["uncovered"]], ["Connect"])

    def test_a_rotated_log_is_read_from_its_start(self):
        self.write(*[click(minute, "Jobs") for minute in range(-60, -40)])
        self.run_audit()
        self.log.write_text(json.dumps(unasked(5, 'click [5] button "Send"')) + "\n")
        self.assertEqual(len(self.run_audit()["uncovered"]), 1)

    def test_the_alert_goes_to_each_telegram_approver(self):
        secrets = self.home / "telegram.env"
        secrets.write_text("TELEGRAM_BOT_TOKEN='123:abc'\n")
        with mock.patch("urllib.request.urlopen", mock.mock_open()) as opened:
            reached = audit.telegram_alert(secrets, ["telegram:@42", "email:x@y.z"], "AUDIT: hi")
        self.assertEqual(reached, ["telegram:@42"])
        url, body = opened.call_args.args[:2]
        self.assertEqual(url, "https://api.telegram.org/bot123:abc/sendMessage")
        self.assertIn(b"chat_id=42", body)

    def test_a_log_it_cannot_read_is_an_error_not_silence(self):
        self.run_audit()
        self.log.unlink()
        with self.assertRaisesRegex(UsageError, "cannot read the browser's action log"):
            self.run_audit()

    def test_off_when_no_log_is_configured(self):
        result = audit.run(self.home, {"action_log": "", "client": "career"}, now=NOW)
        self.assertEqual(result, {"off": "no [audit] action_log in preferences.toml"})


if __name__ == "__main__":
    unittest.main()
