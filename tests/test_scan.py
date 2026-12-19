"""Tests for `jh scan` and `jh score`: fetch the active sources, store and score new jobs, verify them, wake once, and
hold a lock. Everything runs through the real CLI; `ws` and the wake command are small shell fakes."""

import fcntl
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
import sqlite3

REPO = Path(__file__).resolve().parent.parent
OPEN_PAGE = ("Role\nurl: https://example.com/1\n\nAbout the role\n\n"
             "== company's own posting (found via the page's apply link) ==\n"
             "Role \u00b7 Acme\nurl: https://boards.greenhouse.io/acme/jobs/1\n\n" + "We build things. " * 30)
FIXTURE = REPO / "tests" / "fixtures" / "ws_jobs_sample.txt"
NAUKRI_URL = "https://www.naukri.com/job-listings-ai-ml-engineer-optum-hyderabad-pune-bengaluru-5-to-10-years-171226038977"

FAKE_WS = """#!/bin/sh
case "$*" in
  *--url*) cat "$FAKE_WS_DIR/follow-$(basename "$3")" ;;
  *FAIL*) echo "ws: source broke" >&2; exit 1 ;;
  *LOGIN*) echo "LOGIN NEEDED: sign in to naukri in the agent Chrome" ;;
  *) cat "@FIXTURE@" ;;
esac
"""

FAKE_WAKE = """#!/bin/sh
log="$1"
shift
echo CALL >> "$log"
printf '%s\\n' "$@" >> "$log"
"""


def run_jh(*args, home=None, env=None):
    """Run the jh CLI as a subprocess. Every JH_* variable from the shell is dropped, so only `env` sets them."""
    base = {key: value for key, value in os.environ.items() if not key.startswith("JH_")}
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


class ScanTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)
        self.fake_dir = Path(self.tmp.name) / "fake"
        self.fake_dir.mkdir()
        ws = Path(self.tmp.name) / "fake_ws.sh"
        ws.write_text(FAKE_WS.replace("@FIXTURE@", str(FIXTURE)))
        wake = Path(self.tmp.name) / "fake_wake.sh"
        wake.write_text(FAKE_WAKE)
        self.wake_log = Path(self.tmp.name) / "wake.log"
        self.env = {
            "JH_WS": f"sh {ws}",
            "FAKE_WS_DIR": str(self.fake_dir),
            "JH_WAKE_CMD": f"sh {wake} {self.wake_log}",
        }
        self.ok("source", "add", "good", "--kind", "ws", "--args", 'jobs "machine learning engineer"')

    def call(self, *args):
        return run_json(self.home, *args, env=self.env)

    def ok(self, *args):
        code, data = self.call(*args)
        self.assertEqual(code, 0, data)
        return data

    def scan(self, *flags):
        return self.ok("scan", *flags)

    def query(self, sql, params=()):
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(sql, params).fetchall()]

    def row(self, sql, params=()):
        return self.query(sql, params)[0]

    def job_count(self):
        return self.row("SELECT COUNT(*) AS n FROM jobs")["n"]

    def write_preferences(self, search_lines):
        (self.home / "profile" / "preferences.toml").write_text("[search]\n" + search_lines)

    def state(self):
        return json.loads((self.home / "profile" / "sources.state.json").read_text())


class ScanStorageTests(ScanTestCase):
    @staticmethod
    def fixture_urls():
        return [line.rsplit(" · ", 1)[1] for line in FIXTURE.read_text().splitlines() if " · http" in line]

    def test_new_jobs_are_stored_and_a_second_scan_adds_none(self):
        first = self.scan("--no-verify")
        self.assertEqual(first["sources"], {"good": {"found": 12, "new": 12}})
        self.assertEqual(self.job_count(), 12)
        second = self.scan("--no-verify")
        self.assertEqual(second["sources"], {"good": {"found": 12, "new": 0}})
        self.assertEqual(self.job_count(), 12)

    def test_new_jobs_are_scored_and_the_reasons_are_stored(self):
        self.scan("--no-verify")
        job = self.row("SELECT fit, ghost, reasons FROM jobs WHERE title = 'Ai Ml Engineer'")
        self.assertIsNotNone(job["fit"])
        self.assertIsNotNone(job["ghost"])
        self.assertTrue(json.loads(job["reasons"])["fit"])

    def test_verification_runs_for_new_jobs_that_clear_the_bar(self):
        self.write_preferences('roles = ["ai ml engineer"]\nfit_bar = 55\n')
        (self.fake_dir / f"follow-{NAUKRI_URL.rsplit('/', 1)[1]}").write_text(OPEN_PAGE)
        self.scan()
        job = self.row("SELECT freshness, verified_at FROM jobs WHERE canonical_url = ?", (NAUKRI_URL,))
        self.assertEqual(job["freshness"], "verified_open")
        self.assertIsNotNone(job["verified_at"])

    def test_jobs_below_the_bar_are_not_verified(self):
        # Checking a page is slow; a scan of many new jobs must not spend it on jobs nobody will see.
        self.write_preferences('roles = ["ai ml engineer"]\nfit_bar = 55\n')
        for job in ScanStorageTests.fixture_urls():
            (self.fake_dir / f"follow-{job.rstrip('/').rsplit('/', 1)[1]}").write_text(OPEN_PAGE)
        self.scan()
        checked = {job["id"] for job in self.query("SELECT id FROM jobs WHERE verified_at IS NOT NULL")}
        above = {job["id"] for job in self.query("SELECT id FROM jobs WHERE fit >= 55")}
        self.assertTrue(checked)
        self.assertEqual(checked, above)
        self.assertLess(len(checked), self.job_count())

    def test_jobs_a_stopped_scan_left_unscored_are_scored_by_the_next(self):
        self.ok("add", "https://example.com/jobs/1", "--title", "Ai Ml Engineer", "--company", "Acme")
        self.write_preferences('roles = ["ai ml engineer"]\nfit_bar = 55\n')
        data = self.scan("--no-verify")
        left_over = self.row("SELECT id, fit FROM jobs WHERE canonical_url = 'https://example.com/jobs/1'")
        self.assertIsNotNone(left_over["fit"])
        self.assertIn(left_over["id"], [job["id"] for job in data["above_bar"]])

    def test_no_verify_leaves_jobs_unverified(self):
        self.scan("--no-verify")
        job = self.row("SELECT freshness, verified_at FROM jobs LIMIT 1")
        self.assertEqual((job["freshness"], job["verified_at"]), ("unverified", None))


class ScanSourceTests(ScanTestCase):
    def test_a_dead_source_is_recorded_and_does_not_stop_the_others(self):
        self.ok("source", "add", "dead", "--kind", "ws", "--args", 'jobs "FAIL"')
        data = self.scan("--no-verify")
        self.assertEqual(data["sources"], {"good": {"found": 12, "new": 12}})
        self.assertEqual([failure["name"] for failure in data["failed"]], ["dead"])
        self.assertIsNotNone(self.state()["dead"]["last_error"])
        self.assertIsNone(self.state()["good"]["last_error"])

    def test_login_needed_fails_the_source_and_stores_nothing(self):
        self.ok("source", "add", "login", "--kind", "ws", "--args", 'jobs "LOGIN"')
        data = self.scan("--no-verify", "--source", "login")
        self.assertEqual(data["sources"], {})
        self.assertIn("LOGIN NEEDED", data["failed"][0]["error"])
        self.assertEqual(self.job_count(), 0)

    def test_source_flag_runs_only_that_source(self):
        self.ok("source", "add", "other", "--kind", "ws", "--args", 'jobs "ml"')
        data = self.scan("--no-verify", "--source", "good")
        self.assertEqual(list(data["sources"]), ["good"])

    def test_unknown_source_name_is_a_usage_error(self):
        self.assertEqual(self.call("scan", "--source", "nope")[0], 1)

    def test_retired_sources_are_not_scanned(self):
        self.ok("source", "retire", "good")
        data = self.scan("--no-verify")
        self.assertEqual(data["sources"], {})


class ScanModeTests(ScanTestCase):
    def test_dry_run_counts_but_writes_nothing(self):
        data = self.scan("--dry-run")
        self.assertEqual(data["sources"], {"good": {"found": 12}})
        self.assertEqual(self.job_count(), 0)
        self.assertFalse((self.home / "profile" / "sources.state.json").exists())

    def test_wake_runs_exactly_once_when_enough_jobs_clear_the_bar(self):
        self.write_preferences("fit_bar = 0\n")
        data = self.scan("--no-verify", "--wake-if", "1")
        lines = self.wake_log.read_text().splitlines()
        self.assertEqual(lines.count("CALL"), 1)
        self.assertEqual(lines[-1], "12 new jobs above the bar: Ai Ml Engineer, Software Engineer, LLM Engineer - Manager")
        self.assertEqual(len(data["above_bar"]), 12)

    def test_wake_does_not_run_below_the_threshold(self):
        self.scan("--no-verify", "--wake-if", "999")
        self.assertFalse(self.wake_log.exists())

    def test_a_scan_that_finds_the_lock_held_exits_cleanly(self):
        with open(self.home / "scan.lock", "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            data = self.scan("--no-verify")
        self.assertEqual(data["skipped"], "already running")
        self.assertNotIn("sources", data)
        self.assertEqual(self.job_count(), 0)
        self.assertEqual(self.scan("--no-verify")["sources"]["good"]["new"], 12)


class ScoreCommandTests(ScanTestCase):
    def test_score_fills_unscored_jobs_and_scores_a_named_job(self):
        self.ok("add", "https://acme.example/jobs/1", "--title", "Data Engineer", "--company", "Acme")
        data = self.ok("score", "--unscored")
        self.assertEqual(data["scored"], 1)
        self.assertIsNotNone(data["results"][0]["fit"])
        job_id = str(data["results"][0]["id"])
        self.assertEqual(self.ok("score", job_id)["scored"], 1)

    def test_score_all_rescores_after_the_person_adds_a_synonym(self):
        description = Path(self.tmp.name) / "description.txt"
        description.write_text("We build AI agents")
        self.ok("add", "https://acme.example/jobs/2", "--title", "Data Engineer", "--company", "Acme",
                "--description-file", str(description))
        self.write_preferences('skills = ["agentic ai"]\n')
        self.assertEqual(self.ok("score", "--all")["scored"], 1)
        self.assertIn("skills 0/10", self.row("SELECT reasons FROM jobs")["reasons"])
        (self.home / "profile" / "synonyms.toml").write_text('groups = [["agentic ai", "ai agents"]]\n')
        self.ok("score", "--all")
        self.assertIn("skills 10/10", self.row("SELECT reasons FROM jobs")["reasons"])

    def test_score_needs_exactly_one_of_a_job_unscored_or_all(self):
        self.assertEqual(self.call("score")[0], 1)
        self.assertEqual(self.call("score", "1", "--unscored")[0], 1)
        self.assertEqual(self.call("score", "--all", "--unscored")[0], 1)

    def test_score_of_an_unknown_job_is_a_usage_error(self):
        self.assertEqual(self.call("score", "999")[0], 1)


if __name__ == "__main__":
    unittest.main()
