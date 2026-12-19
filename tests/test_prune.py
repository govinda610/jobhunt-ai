"""Tests for `jh prune`: which jobs go, which stay and why (kept_reasons), --days and --dry-run. Runs through the real
CLI in a temp workspace; prune makes no ws calls."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3

REPO = Path(__file__).resolve().parent.parent
FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def run_jh(*args, home=None):
    """Run the jh CLI as a subprocess. Every JH_* variable from the shell is dropped."""
    base = {key: value for key, value in os.environ.items() if not key.startswith("JH_")}
    if home is not None:
        base["JH_HOME"] = str(home)
    return subprocess.run(
        [sys.executable, "-m", "jh.cli", *args],
        cwd=REPO,
        env=base,
        capture_output=True,
        text=True,
    )


class PruneTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)

    def call(self, *args):
        result = run_jh(*args, "--json", home=self.home)
        return result.returncode, json.loads(result.stdout)

    def ok(self, *args):
        code, data = self.call(*args)
        self.assertEqual(code, 0, data)
        return data

    def seed(self, sql, params=()):
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            conn.execute(sql, params)
            conn.commit()

    def count(self, table):
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def make(self, name, status="new", freshness="unverified", unseen_days=0, label=None, application=False):
        """A job last seen `unseen_days` ago. Returns its id."""
        now = datetime.now(timezone.utc)
        job = self.ok("add", f"https://acme.example/jobs/{name}", "--title", f"Role {name}", "--company", "Acme")["id"]
        last_seen = (now - timedelta(days=unseen_days)).strftime(FORMAT)
        self.seed("UPDATE jobs SET status = ?, freshness = ?, last_seen = ?, label = ? WHERE id = ?",
                  (status, freshness, last_seen, label, job))
        if application:
            self.seed("INSERT INTO applications (job_id, stage, created_at, updated_at) VALUES (?, 'applied', ?, ?)",
                      (job, last_seen, last_seen))
        return job


class PruneRuleTests(PruneTestCase):
    def test_deletes_dead_or_long_unseen_jobs_nobody_needs_and_keeps_the_rest(self):
        for name, kwargs in [
            ("closed", dict(freshness="closed")),
            ("likely-closed", dict(freshness="likely_closed", unseen_days=1)),
            ("old-skipped", dict(status="skipped", unseen_days=45)),
            ("old-archived", dict(status="archived", unseen_days=31)),
            ("old-new", dict(unseen_days=31)),
            ("recent-new", dict(unseen_days=5)),
            ("old-but-open", dict(freshness="verified_open", unseen_days=60)),
            ("skipped-but-open", dict(status="skipped", freshness="verified_open", unseen_days=60)),
            ("shortlisted", dict(status="shortlisted", unseen_days=90)),
            ("applying", dict(status="applying", unseen_days=90)),
            ("applied", dict(status="applied", unseen_days=90)),
            ("skipped-with-application", dict(status="skipped", unseen_days=90, application=True)),
            ("labelled-up", dict(unseen_days=90, label=1)),
            ("labelled-down", dict(unseen_days=90, label=-1)),
        ]:
            self.make(name, **kwargs)
        data = self.ok("prune")
        self.assertEqual(data["deleted"], 5)
        self.assertEqual(data["kept_reasons"], {
            "recent": 1, "shortlisted": 1, "applying": 1, "applied": 1, "application": 1, "labelled": 2, "open": 2,
        })
        self.assertEqual(self.count("jobs"), 9)

    def test_days_moves_the_line(self):
        self.make("older", unseen_days=45)
        self.assertEqual(self.ok("prune", "--days", "60")["kept_reasons"], {"recent": 1})
        self.assertEqual(self.ok("prune")["deleted"], 1)

    def test_events_are_kept_as_the_log(self):
        job = self.make("gone", freshness="closed")
        self.seed("INSERT INTO events (created_at, direction, kind, target, state) VALUES (?, 'out', 'job_label', ?, 'logged')",
                  (datetime.now(timezone.utc).strftime(FORMAT), f"job:{job}"))
        self.ok("prune")
        self.assertEqual(self.count("events"), 1)


class PruneDryRunTests(PruneTestCase):
    def test_dry_run_counts_and_deletes_nothing(self):
        self.make("gone", freshness="closed")
        self.make("kept", status="shortlisted", unseen_days=90)
        data = self.ok("prune", "--dry-run")
        self.assertEqual((data["deleted"], data["dry_run"]), (1, True))
        self.assertEqual(self.count("jobs"), 2)


if __name__ == "__main__":
    unittest.main()
