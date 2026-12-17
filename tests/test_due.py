"""Tests for `jh due` and its wake, run through the real CLI with seeded rows."""

import json
import os
import shlex
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
STAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

RECORD_WAKE = """import json, sys
with open(sys.argv[1], "a") as log:
    log.write(json.dumps(sys.argv[2:]) + "\\n")
"""
FAIL_WAKE = "import sys\nsys.exit(3)\n"


def run_jh(*args, home=None, env=None):
    """Run the jh CLI as a subprocess. JH_HOME is set only when `home` is given; `env` adds variables."""
    base = {key: value for key, value in os.environ.items() if key not in ("JH_HOME", "JH_WAKE_CMD")}
    if home is not None:
        base["JH_HOME"] = str(home)
    base.update(env or {})
    return subprocess.run(
        [sys.executable, "-m", "jh.cli", *args],
        cwd=REPO,
        env=base,
        capture_output=True,
        text=True,
    )


def run_json(home, *args, env=None):
    """Run a command with --json; return (exit code, parsed stdout)."""
    result = run_jh(*args, "--json", home=home, env=env)
    return result.returncode, json.loads(result.stdout)


def stamp(hours):
    """A UTC timestamp `hours` from now, in the format jh stores."""
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).strftime(STAMP_FORMAT)


class DueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)
        self.company_id = self.insert("companies", {"name": "Acme", "created_at": stamp(0), "updated_at": stamp(0)})

    def insert(self, table, columns):
        names = ", ".join(columns)
        marks = ", ".join("?" for _ in columns)
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            cursor = conn.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(columns.values()))
            conn.commit()
            return cursor.lastrowid

    def job(self, title):
        return self.insert(
            "jobs",
            {
                "company_id": self.company_id,
                "canonical_url": f"https://jobs.example/{title}",
                "title": title,
                "first_seen": stamp(0),
                "last_seen": stamp(0),
            },
        )

    def application(self, title, stage, **dates):
        job_id = self.job(title)
        self.insert("applications", {"job_id": job_id, "stage": stage, "created_at": stamp(0), "updated_at": stamp(0), **dates})

    def event(self, target, state, expires_in_hours):
        self.insert(
            "events",
            {
                "created_at": stamp(0),
                "direction": "out",
                "kind": "apply",
                "target": target,
                "state": state,
                "expires_at": stamp(expires_in_hours),
            },
        )

    def gig(self, client, status, due):
        self.insert(
            "gigs",
            {"url": f"https://gigs.example/{client}", "client": client, "status": status, "due": due, "created_at": stamp(0), "updated_at": stamp(0)},
        )

    def seed_one_of_each_due_item(self):
        self.application("follow-up job", "applied", next_action_at=stamp(-1))
        self.application("assessment job", "interview", assessment_due=stamp(10))
        self.application("offer job", "offer", offer_expires=stamp(24))
        self.event("job:proposal", "proposed", 2)
        self.gig("Overdue Client", "invoiced", stamp(-24))

    def due(self, env=None):
        code, data = run_json(self.home, "due", env=env)
        self.assertEqual(code, 0, data)
        return data

    def test_empty_workspace_has_nothing_due(self):
        data = self.due()
        self.assertEqual(data["count"], 0)
        self.assertEqual(data["follow_ups"], [])

    def test_each_list_collects_its_rows_and_ignores_the_rest(self):
        self.seed_one_of_each_due_item()
        self.application("closed job", "rejected", next_action_at=stamp(-1))
        self.application("future follow-up", "applied", next_action_at=stamp(5))
        self.application("late assessment", "interview", assessment_due=stamp(72))
        self.application("far offer", "offer", offer_expires=stamp(120))
        self.event("job:later", "proposed", 24)
        self.event("job:approved", "approved", 1)
        self.gig("Future Client", "invoiced", stamp(200))
        self.gig("Paid Client", "paid", stamp(-24))

        data = self.due()

        self.assertEqual([row["title"] for row in data["follow_ups"]], ["follow-up job"])
        self.assertEqual([row["title"] for row in data["assessments"]], ["assessment job"])
        self.assertEqual([row["title"] for row in data["offers"]], ["offer job"])
        self.assertEqual([row["target"] for row in data["proposals"]], ["job:proposal"])
        self.assertEqual([row["client"] for row in data["overdue_invoices"]], ["Overdue Client"])
        self.assertEqual(data["count"], 5)

    def test_wake_runs_once_with_summary(self):
        self.application("follow-up job", "applied", next_action_at=stamp(-1))
        self.application("assessment job", "interview", assessment_due=stamp(10))
        self.gig("Overdue Client", "invoiced", stamp(-24))
        log = Path(self.tmp.name) / "wake.log"
        recorder = Path(self.tmp.name) / "record_wake.py"
        recorder.write_text(RECORD_WAKE)
        wake_command = shlex.join([sys.executable, str(recorder), str(log)])

        code, data = run_json(self.home, "due", "--wake", env={"JH_WAKE_CMD": wake_command})
        self.assertEqual((code, data["count"]), (0, 3))

        lines = log.read_text().splitlines()
        self.assertEqual(lines, [json.dumps(["3 items due: 1 follow-up, 1 assessment, 1 overdue invoice"])])

    def test_wake_does_nothing_when_nothing_is_due(self):
        log = Path(self.tmp.name) / "wake.log"
        recorder = Path(self.tmp.name) / "record_wake.py"
        recorder.write_text(RECORD_WAKE)
        env = {"JH_WAKE_CMD": shlex.join([sys.executable, str(recorder), str(log)])}
        code, data = run_json(self.home, "due", "--wake", env=env)
        self.assertEqual((code, data["count"]), (0, 0))
        self.assertFalse(log.exists())

    def test_without_wake_flag_nothing_runs(self):
        self.seed_one_of_each_due_item()
        log = Path(self.tmp.name) / "wake.log"
        recorder = Path(self.tmp.name) / "record_wake.py"
        recorder.write_text(RECORD_WAKE)
        self.due(env={"JH_WAKE_CMD": shlex.join([sys.executable, str(recorder), str(log)])})
        self.assertFalse(log.exists())

    def test_failing_wake_command_exits_1(self):
        self.seed_one_of_each_due_item()
        failing = Path(self.tmp.name) / "fail_wake.py"
        failing.write_text(FAIL_WAKE)
        code, _ = run_json(self.home, "due", "--wake", env={"JH_WAKE_CMD": shlex.join([sys.executable, str(failing)])})
        self.assertEqual(code, 1)

    def test_missing_wake_command_exits_1(self):
        self.seed_one_of_each_due_item()
        code, _ = run_json(self.home, "due", "--wake", env={"JH_WAKE_CMD": "/nonexistent/jh-wake"})
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
