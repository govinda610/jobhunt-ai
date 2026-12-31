"""Tests for `jh verify`: one job, `--due` and `--sample N`, with a fake `ws` that answers per URL. Runs through the
real CLI. The fake's answers come from files in a temp folder: `follow-<last path segment>` is the page text and
`follow-<last path segment>.code` (optional) is the exit code."""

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
OPEN_PAGE = ("Role\nurl: https://example.com/1\n\nAbout the role\n\n"
             "== company's own posting (found via the page's apply link) ==\n"
             "Role \u00b7 Acme\nurl: https://boards.greenhouse.io/acme/jobs/1\n\n" + "We build things. " * 30)
FORMAT = "%Y-%m-%dT%H:%M:%SZ"

FAKE_WS = """#!/bin/sh
name=$(basename "$3")
echo "$*" >> "$FAKE_WS_DIR/calls"
if [ -f "$FAKE_WS_DIR/follow-$name.code" ]; then exit "$(cat "$FAKE_WS_DIR/follow-$name.code")"; fi
cat "$FAKE_WS_DIR/follow-$name"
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


class VerifyTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)
        self.fake_dir = Path(self.tmp.name) / "fake"
        self.fake_dir.mkdir()
        ws = Path(self.tmp.name) / "fake_ws.sh"
        ws.write_text(FAKE_WS)
        self.env = {"JH_WS": f"sh {ws}", "FAKE_WS_DIR": str(self.fake_dir)}

    def call(self, *args):
        return run_json(self.home, *args, env=self.env)

    def ok(self, *args):
        code, data = self.call(*args)
        self.assertEqual(code, 0, data)
        return data

    def follow(self, name, text, code=None):
        (self.fake_dir / f"follow-{name}").write_text(text)
        if code is not None:
            (self.fake_dir / f"follow-{name}.code").write_text(str(code))

    def add(self, name, host="https://acme.example/jobs/"):
        return self.ok("add", host + name, "--title", f"Role {name}", "--company", "Acme")["id"]

    def query(self, sql, params=()):
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(sql, params).fetchall()]

    def row(self, sql, params=()):
        return self.query(sql, params)[0]

    def seed(self, sql, params=()):
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            conn.execute(sql, params)
            conn.commit()

    def freshness(self, job_id):
        return self.row("SELECT freshness FROM jobs WHERE id = ?", (job_id,))["freshness"]


class SingleJobTests(VerifyTestCase):
    def test_company_own_posting_is_verified_open(self):
        job = self.add("open-1")
        self.follow("open-1", OPEN_PAGE)
        data = self.ok("verify", str(job))
        self.assertEqual(data["freshness"], "verified_open")
        row = self.row("SELECT freshness, verified_at FROM jobs WHERE id = ?", (job,))
        self.assertEqual(row["freshness"], "verified_open")
        self.assertIsNotNone(row["verified_at"])

    def test_each_closed_phrase_marks_the_job_closed(self):
        phrases = ["no longer accepting", "no longer available", "position has been filled", "job is closed",
                   "this job has been closed", "no longer open", "page not found", "404", "expired"]
        for index, phrase in enumerate(phrases):
            name = f"closed-{index}"
            job = self.add(name)
            self.follow(name, f"Sorry, {phrase}.")
            with self.subTest(phrase):
                self.assertEqual(self.ok("verify", str(job))["freshness"], "closed")
                self.assertEqual(self.freshness(job), "closed")

    def test_failed_check_stores_nothing(self):
        job = self.add("broken")
        self.follow("broken", OPEN_PAGE, code=1)
        data = self.ok("verify", str(job))
        self.assertEqual(data["freshness"], "unverified")
        row = self.row("SELECT freshness, verified_at FROM jobs WHERE id = ?", (job,))
        self.assertEqual((row["freshness"], row["verified_at"]), ("unverified", None))

    def test_a_gone_posting_that_fails_the_read_is_stored_as_closed(self):
        job = self.add("gone")
        self.follow("gone", OPEN_PAGE)
        self.ok("verify", str(job))
        # ws exits non-zero and says why when the posting left the company's board
        (self.fake_dir / "follow-gone.code").write_text("1")
        ws = Path(self.tmp.name) / "fake_ws.sh"
        ws.write_text(FAKE_WS.replace('exit "$(cat', 'cat "$FAKE_WS_DIR/follow-$name"; exit "$(cat'))
        self.follow("gone", "job search failed: this posting is no longer on the company's board", code=1)
        self.assertEqual(self.ok("verify", str(job))["freshness"], "closed")
        self.assertEqual(self.freshness(job), "closed")

    def test_unclear_page_is_checked_and_stays_unverified(self):
        job = self.add("vague")
        self.follow("vague", "hello")
        self.assertEqual(self.ok("verify", str(job))["freshness"], "unverified")
        self.assertIsNotNone(self.row("SELECT verified_at FROM jobs WHERE id = ?", (job,))["verified_at"])

    def test_long_applicant_tracking_page_is_verified_open(self):
        job = self.add("x-1", host="https://acme.wd1.myworkdayjobs.com/careers/job/")
        self.follow("x-1", "x" * 400)
        self.assertEqual(self.ok("verify", str(job))["freshness"], "verified_open")

    def test_a_board_page_with_its_description_is_open_after_one_quick_read(self):
        job = self.add("job-listings-12345", host="https://www.naukri.com/")
        self.follow("job-listings-12345", "Senior ML Engineer. " + "Build models. " * 60)
        self.assertEqual(self.ok("verify", str(job))["freshness"], "verified_open")
        calls = (self.fake_dir / "calls").read_text().splitlines()
        self.assertEqual(len(calls), 1)
        self.assertNotIn("--follow", calls[0])

    def test_an_unclear_page_gets_the_slower_follow_check(self):
        job = self.add("vague-2")
        self.follow("vague-2", "hello")
        self.ok("verify", str(job))
        calls = (self.fake_dir / "calls").read_text().splitlines()
        self.assertEqual(len(calls), 2)
        self.assertIn("--follow", calls[1])

    def test_unknown_job_is_a_usage_error(self):
        self.assertEqual(self.call("verify", "999")[0], 1)

    def test_verify_needs_exactly_one_target(self):
        self.assertEqual(self.call("verify")[0], 1)
        self.assertEqual(self.call("verify", "1", "--due")[0], 1)


class ClosingTests(VerifyTestCase):
    def test_closing_an_open_application_logs_job_closed(self):
        job = self.add("app-1")
        application = self.ok("app", "new", str(job))["id"]
        self.ok("app", "stage", str(application), "interview")
        self.follow("app-1", "This job is closed.")
        self.ok("verify", str(job))
        events = self.query("SELECT kind, target, state FROM events WHERE kind = 'job_closed'")
        self.assertEqual(events, [{"kind": "job_closed", "target": f"job:{job}", "state": "logged"}])

    def test_closing_a_rejected_application_logs_nothing(self):
        job = self.add("app-2")
        application = self.ok("app", "new", str(job))["id"]
        self.ok("app", "stage", str(application), "rejected")
        self.follow("app-2", "This job is closed.")
        self.ok("verify", str(job))
        self.assertEqual(self.query("SELECT id FROM events WHERE kind = 'job_closed'"), [])


class DueTests(VerifyTestCase):
    def test_due_checks_active_jobs_not_verified_in_the_last_day(self):
        now = datetime.now(timezone.utc)
        due_new = self.add("due-new")
        due_stale = self.add("due-stale")
        recent = self.add("due-recent")
        idle = self.add("due-idle")
        self.ok("mark", str(due_new), "shortlisted")
        self.ok("mark", str(due_stale), "applied")
        self.ok("mark", str(recent), "shortlisted")
        self.seed("UPDATE jobs SET verified_at = ? WHERE id = ?", ((now - timedelta(days=2)).strftime(FORMAT), due_stale))
        self.seed("UPDATE jobs SET verified_at = ? WHERE id = ?", (now.strftime(FORMAT), recent))
        for name in ("due-new", "due-stale", "due-recent", "due-idle"):
            self.follow(name, OPEN_PAGE)
        data = self.ok("verify", "--due")
        self.assertEqual(data["checked"], 2)
        self.assertEqual({result["id"] for result in data["results"]}, {due_new, due_stale})
        self.assertEqual(self.freshness(idle), "unverified")

    def test_a_due_job_with_no_url_at_all_is_skipped_not_crashed(self):
        # a job collected from mail with neither its own nor the board's URL must not break `verify --due`
        job = self.add("no-url-job")
        self.ok("mark", str(job), "applied")
        self.seed("UPDATE jobs SET employer_url = NULL, canonical_url = NULL WHERE id = ?", (job,))
        code, data = self.call("verify", "--due")
        self.assertEqual(code, 0)
        result = next(r for r in data["results"] if r["id"] == job)
        self.assertEqual(result["freshness"], "unverified")
        self.assertIn("no url", result["reason"])
        self.assertEqual(self.freshness(job), "unverified")
        calls = (self.fake_dir / "calls")
        if calls.exists():
            self.assertNotIn("no-url-job", calls.read_text())


class SampleTests(VerifyTestCase):
    def make_open_jobs(self, count, closed_names=()):
        ids = []
        for index in range(count):
            name = f"sample-{index}"
            job = self.add(name)
            self.seed("UPDATE jobs SET freshness = 'verified_open' WHERE id = ?", (job,))
            self.follow(name, "This job is closed." if name in closed_names else OPEN_PAGE)
            ids.append(job)
        return ids

    def test_nine_of_ten_still_open_is_the_floor_and_passes(self):
        self.make_open_jobs(10, closed_names={"sample-9"})
        code, data = self.call("verify", "--sample", "10")
        self.assertEqual(code, 0)
        self.assertEqual((data["checked"], data["still_open"], data["open_rate"]), (10, 9, 0.9))

    def test_eight_of_ten_still_open_exits_2(self):
        self.make_open_jobs(10, closed_names={"sample-8", "sample-9"})
        code, data = self.call("verify", "--sample", "10")
        self.assertEqual(code, 2)
        self.assertEqual((data["still_open"], data["open_rate"]), (8, 0.8))

    def test_no_open_jobs_to_sample_is_not_a_failure(self):
        code, data = self.call("verify", "--sample", "5")
        self.assertEqual(code, 0)
        self.assertEqual((data["checked"], data["open_rate"]), (0, None))


class StaleTests(VerifyTestCase):
    """`verify --stale`: jobs a person may still see, not checked in 72 hours, best fit first."""

    def stamp(self, hours_ago):
        return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).strftime(FORMAT)

    def make(self, name, fit, status="new", freshness="unverified", verified_hours_ago=None):
        job = self.add(name)
        verified = None if verified_hours_ago is None else self.stamp(verified_hours_ago)
        self.seed("UPDATE jobs SET fit = ?, status = ?, freshness = ?, verified_at = ? WHERE id = ?",
                  (fit, status, freshness, verified, job))
        self.follow(name, OPEN_PAGE)
        return job

    def test_checks_only_jobs_a_person_may_still_see_best_fit_first(self):
        shortlisted = self.make("s", 90, status="shortlisted")
        new = self.make("n", 80)
        never_checked = self.make("u", 70)
        checked_long_ago = self.make("o", 65, verified_hours_ago=100)
        self.make("below", 59)
        self.make("applied", 75, status="applied")
        self.make("closed", 85, freshness="closed")
        self.make("fresh", 72, verified_hours_ago=1)
        data = self.ok("verify", "--stale")
        self.assertEqual([result["id"] for result in data["results"]], [shortlisted, new, never_checked, checked_long_ago])
        self.assertIsNotNone(self.row("SELECT verified_at FROM jobs WHERE id = ?", (new,))["verified_at"])

    def test_limit_caps_how_many_are_checked(self):
        best = self.make("best", 95)
        self.make("second", 90)
        self.make("third", 85)
        data = self.ok("verify", "--stale", "--limit", "1")
        self.assertEqual((data["checked"], [result["id"] for result in data["results"]]), (1, [best]))

    def test_stale_is_one_target_among_the_others(self):
        self.assertEqual(self.call("verify", "--stale", "--due")[0], 1)
        self.assertEqual(self.call("verify", "--stale", "1")[0], 1)


if __name__ == "__main__":
    unittest.main()
