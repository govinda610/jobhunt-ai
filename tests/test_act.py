"""Tests for the approvals ledger (`jh act ...`), run through the real CLI."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from jh import act, db, prefs

os.environ.pop("JH_GATE", None)  # run on the server, tests once put 32 made-up requests in the person's real list (`discover` imports this file first)

REPO = Path(__file__).resolve().parent.parent
PREFERENCES = Path("profile") / "preferences.toml"
APPROVER = "telegram:1"
OUTSIDER = "telegram:999"


def run_jh(*args, home=None):
    """Run the jh CLI as a subprocess. JH_HOME is set only when `home` is given."""
    env = {key: value for key, value in os.environ.items() if key != "JH_HOME"}
    if home is not None:
        env["JH_HOME"] = str(home)
    return subprocess.run(
        [sys.executable, "-m", "jh.cli", *args],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
    )


def run_json(home, *args):
    """Run a command with --json; return (exit code, parsed stdout)."""
    result = run_jh(*args, "--json", home=home)
    return result.returncode, json.loads(result.stdout)


class ActTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)
        self.prefs_path = self.home / PREFERENCES
        self.configure("approvers = []", f'approvers = ["{APPROVER}"]')

    def configure(self, old, new):
        text = self.prefs_path.read_text()
        self.assertIn(old, text)
        self.prefs_path.write_text(text.replace(old, new))

    def event(self, event_id):
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        return dict(row)

    def expire(self, event_id):
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            conn.execute("UPDATE events SET expires_at = '2000-01-01T00:00:00Z' WHERE id = ?", (event_id,))
            conn.commit()

    def propose(self, target="job:1", kind="apply"):
        code, data = run_json(self.home, "act", "propose", "--kind", kind, "--target", target)
        self.assertEqual(code, 0, data)
        return data

    def act(self, verb, event_id, *extra):
        return run_json(self.home, "act", verb, str(event_id), *extra)

    def test_propose_creates_proposed_event(self):
        data = self.propose()
        self.assertEqual(data["state"], "proposed")
        self.assertTrue(data["needs_approval"])
        self.assertFalse(data["existing"])
        self.assertEqual(data["callback"], f"jh:{data['id']}:a")

    def test_same_kind_and_target_returns_existing(self):
        first = self.propose()
        second = self.propose()
        self.assertEqual(second["id"], first["id"])
        self.assertTrue(second["existing"])

    def test_approve_by_non_approver_exits_2(self):
        event_id = self.propose()["id"]
        code, data = run_json(self.home, "act", "approve", str(event_id), "--by", OUTSIDER)
        self.assertEqual(code, 2)
        self.assertFalse(data["ok"])
        self.assertTrue(data["error"])
        self.assertEqual(self.event(event_id)["state"], "proposed")

    def test_approve_by_approver_sets_approved(self):
        event_id = self.propose()["id"]
        code, _ = run_json(self.home, "act", "approve", str(event_id), "--by", APPROVER)
        self.assertEqual(code, 0)
        row = self.event(event_id)
        self.assertEqual(row["state"], "approved")
        self.assertEqual(row["approved_by"], APPROVER)
        self.assertIsNotNone(row["approved_at"])

    def test_done_after_approval(self):
        event_id = self.propose()["id"]
        self.act("approve", event_id, "--by", APPROVER)
        self.act("start", event_id)
        code, _ = self.act("done", event_id, "--seen", "it is there")
        self.assertEqual(code, 0)
        row = self.event(event_id)
        self.assertEqual(row["state"], "done")
        self.assertIsNotNone(row["done_at"])

    def test_done_on_proposed_exits_2(self):
        event_id = self.propose()["id"]
        code, _ = self.act("done", event_id, "--seen", "it is there")
        self.assertEqual(code, 2)
        self.assertEqual(self.event(event_id)["state"], "proposed")

    def test_expired_proposal_refuses_and_marks_expired(self):
        event_id = self.propose()["id"]
        self.expire(event_id)
        code, data = self.act("approve", event_id, "--by", APPROVER)
        self.assertEqual(code, 2)
        self.assertIn("expired", data["error"])
        self.assertEqual(self.event(event_id)["state"], "expired")

    def test_a_no_is_kept_and_asking_again_is_a_new_request(self):
        event_id = self.propose()["id"]
        self.act("reject", event_id, "--by", APPROVER)
        again = self.propose()
        self.assertNotEqual(again["id"], event_id)
        self.assertEqual((again["state"], self.event(event_id)["state"]), ("proposed", "rejected"))
        self.assertRegex(again["rejected_before"], r"^\d{4}-\d{2}-\d{2}")

    def test_auto_never_approves_what_the_person_refused(self):
        event_id = self.propose(kind="proposal", target="gig:1")["id"]
        self.act("reject", event_id, "--by", APPROVER)
        self.configure('proposal = "ask"', 'proposal = "auto"')
        self.assertEqual(self.propose(kind="proposal", target="gig:1")["state"], "proposed")
        self.assertEqual(self.propose(kind="proposal", target="gig:2")["state"], "approved")

    def approved(self, **kwargs):
        event_id = self.propose(**kwargs)["id"]
        self.act("approve", event_id, "--by", APPROVER)
        return event_id

    def test_an_approval_starts_once(self):
        event_id = self.approved()
        self.assertEqual(self.act("start", event_id)[0], 0)
        code, data = self.act("start", event_id)
        self.assertEqual(code, 2)
        self.assertIn("already started", data["error"])  # a crash in between must not send twice
        self.assertEqual(self.act("start", event_id, "--not-sent", "the thread has no message from us")[0], 0)
        self.assertEqual(self.act("done", event_id, "--seen", "it is there")[0], 0)
        self.assertEqual(self.act("start", event_id, "--not-sent", "x")[0], 2)

    def test_done_needs_a_start(self):
        event_id = self.approved()
        code, data = self.act("done", event_id, "--seen", "it is there")
        self.assertEqual(code, 2)
        self.assertIn("jh act start", data["error"])

    def test_an_old_approval_does_not_start(self):
        event_id = self.approved()
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            conn.execute("UPDATE events SET approved_at = '2026-01-01T00:00:00Z'")
            conn.commit()
        code, data = self.act("start", event_id)
        self.assertEqual((code, self.event(event_id)["state"]), (2, "expired"))
        self.assertIn("too old", data["error"])

    def test_a_no_that_lands_during_an_approval_wins(self):
        event_id = self.propose()["id"]
        with closing(db.connect(self.home / "jh.db")) as conn:
            settings = prefs.load(self.home)
            def skip_meanwhile(*_):
                self.act("reject", event_id, "--by", APPROVER)
            with mock.patch("jh.act.require_press", skip_meanwhile), self.assertRaisesRegex(act.Refused, "rejected"):
                act.approve(conn, settings, event_id, APPROVER)
        self.assertEqual(self.event(event_id)["state"], "rejected")

    def test_a_changed_form_is_a_new_request_and_an_application_goes_once(self):
        form = Path(self.tmp.name) / "answers.json"
        form.write_text('{"notice": "30 days"}')
        ask = lambda: run_json(self.home, "act", "propose", "--kind", "apply", "--target", "job:9", "--payload", str(form))
        first = ask()[1]["id"]
        form.write_text('{"notice": "60 days"}')
        second = ask()[1]["id"]
        self.assertNotEqual(first, second)
        self.assertEqual(self.act("approve", first, "--by", APPROVER)[0], 2)
        self.act("approve", second, "--by", APPROVER)
        self.assertEqual(json.loads(self.act("start", second)[1]["body"]), {"notice": "60 days"})
        self.act("done", second, "--seen", "it is there")
        form.write_text('{"notice": "90 days"}')
        self.assertEqual((ask()[1]["id"], ask()[1]["state"]), (second, "done"))

    def test_check_exits_0_only_when_approved(self):
        event_id = self.propose()["id"]
        self.assertEqual(self.act("check", event_id)[0], 2)
        self.act("approve", event_id, "--by", APPROVER)
        self.assertEqual(self.act("check", event_id)[0], 0)

    def test_unknown_id_exits_1(self):
        code, _ = self.act("approve", 999, "--by", APPROVER)
        self.assertEqual(code, 1)

    def test_auto_mode_respects_daily_cap(self):
        self.configure('apply = "ask"', 'apply = "auto"')
        self.configure("apply = 5", "apply = 1")
        first = self.propose(target="job:1")
        second = self.propose(target="job:2")
        self.assertEqual(first["state"], "approved")
        self.assertEqual(self.event(first["id"])["approved_by"], "auto")
        self.assertEqual(second["state"], "proposed")

    def test_never_auto_kind_stays_proposed_even_in_auto_mode(self):
        self.configure('apply = "ask"', 'apply = "ask"\npaid_action = "auto"')
        data = self.propose(target="x:1", kind="paid_action")
        self.assertEqual(data["state"], "proposed")

    def test_list_is_newest_first(self):
        first = self.propose(target="job:1")
        second = self.propose(target="job:2")
        code, data = run_json(self.home, "act", "list")
        self.assertEqual(code, 0)
        self.assertEqual([row["id"] for row in data["events"]], [second["id"], first["id"]])

    def test_a_request_that_ran_out_of_time_is_not_waiting(self):
        old, new = self.propose(target="job:1")["id"], self.propose(target="job:2")["id"]
        self.expire(old)
        listed = lambda state: [row["id"] for row in run_json(self.home, "act", "list", "--state", state)[1]["events"]]  # noqa: E731
        self.assertEqual((listed("proposed"), listed("expired")), ([new], [old]))

    def test_log_records_inbound_event_without_idem_key(self):
        code, data = run_json(self.home, "act", "log", "--kind", "reply", "--target", "email:9", "--summary", "hi")
        self.assertEqual(code, 0)
        row = self.event(data["id"])
        self.assertEqual(row["direction"], "in")
        self.assertEqual(row["state"], "logged")
        self.assertIsNone(row["idem_key"])


    def test_repropose_after_silent_expiry_gives_fresh_proposal(self):
        event_id = self.propose()["id"]
        self.expire(event_id)
        data = self.propose()
        self.assertFalse(data["existing"])
        self.assertEqual(data["state"], "proposed")
        self.assertNotEqual(data["id"], event_id)  # the old message's button stays dead
        self.assertEqual(self.event(event_id)["state"], "expired")

    def test_missing_never_auto_falls_back_to_safe_defaults(self):
        text = self.prefs_path.read_text()
        lines = [l for l in text.splitlines() if not l.startswith("never_auto")]
        self.prefs_path.write_text("\n".join(lines).replace('negotiate = "ask"', 'negotiate = "auto"') + "\n")
        data = self.propose(kind="negotiate", target="offer:1")
        self.assertEqual(data["state"], "proposed")

    def test_database_side_files_are_private(self):
        self.propose()
        for name in ("jh.db", "jh.db-wal", "jh.db-shm"):
            path = self.home / name
            if path.exists():
                self.assertEqual(path.stat().st_mode & 0o077, 0, name)

class ClickCheckTests(unittest.TestCase):
    """With `click_log` set, an approval needs a real button press from that approver in the bot's message log, so
    the bot cannot approve its own proposal by running `jh act approve` itself."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)
        self.log = Path(self.tmp.name) / "bot.sqlite"
        with closing(sqlite3.connect(self.log)) as conn:
            conn.execute("CREATE TABLE gw_events (id INTEGER PRIMARY KEY, channel TEXT, kind TEXT, at INTEGER, "
                         "person TEXT, from_me INTEGER, text TEXT, raw TEXT)")
            conn.commit()
        prefs = self.home / PREFERENCES
        text = prefs.read_text().replace("approvers = []", f'approvers = ["{APPROVER}"]')
        prefs.write_text(text.replace('click_log = ""', 'click_log = "../bot.sqlite"'))
        code, data = run_json(self.home, "act", "propose", "--kind", "profile_edit", "--target", "profile:headline")
        self.assertEqual(code, 0, data)
        self.event_id = data["id"]

    def press(self, person, data, from_me=0, at_ms=None):
        at_ms = at_ms if at_ms is not None else 99999999999999
        with closing(sqlite3.connect(self.log)) as conn:
            conn.execute("INSERT INTO gw_events (channel, kind, at, person, from_me, text, raw) VALUES (?, ?, ?, ?, ?, ?, ?)",
                         ("telegram", "interaction", at_ms, person, from_me, "clicked", json.dumps({"data": data})))
            conn.commit()

    def approve(self):
        return run_json(self.home, "act", "approve", str(self.event_id), "--by", APPROVER)

    def test_approval_without_a_press_is_refused(self):
        code, data = self.approve()
        self.assertEqual(code, 2, data)
        self.assertIn("no Approve press", data["error"])

    def test_approval_after_the_approvers_press_succeeds(self):
        self.press(APPROVER, f"jh:{self.event_id}:a")
        code, data = self.approve()
        self.assertEqual((code, data["state"]), (0, "approved"))

    def test_a_press_by_someone_else_or_on_another_button_does_not_count(self):
        self.press(OUTSIDER, f"jh:{self.event_id}:a")
        self.press(APPROVER, f"jh:{self.event_id}:r")
        self.press(APPROVER, f"jh:{self.event_id + 1}:a")
        self.press(APPROVER, f"jh:{self.event_id}:a", from_me=1)
        self.assertEqual(self.approve()[0], 2)

    def test_a_press_from_before_the_proposal_does_not_count(self):
        self.press(APPROVER, f"jh:{self.event_id}:a", at_ms=1000)
        self.assertEqual(self.approve()[0], 2)

    def test_a_missing_message_log_refuses(self):
        self.log.unlink()
        code, data = self.approve()
        self.assertEqual(code, 2, data)


if __name__ == "__main__":
    unittest.main()
