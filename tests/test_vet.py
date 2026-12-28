"""Tests for vetting: `jh vet` (read the whole posting, check it is open and where, rate the company), `jh judge`,
`jh set`, `jh company set` judgments, `jh list --ready/--todo`, the apply gate, and rescoring when preferences change.
Runs through the real CLI with a fake `ws` that answers from files: `follow-<last URL segment>` for `jobs --url`,
`reviews-<name with _ for spaces>` for `reviews employer`, `fetch-<last URL segment>` for `fetch`."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from jh import cmd_vet, sources

REPO = Path(__file__).resolve().parent.parent
FIXTURES = REPO / "tests" / "fixtures"
HIRIST_URL = "https://www.hirist.com/j/nobroker-com-machine-learning-engineer-1689965"
FOREIGN_URL = "https://www.foundit.in/job/data-scientist-acme-1"
AGENCY_URL = "https://www.naukri.com/job-listings-151226025656"

FAKE_WS = """#!/bin/sh
echo "$*" >> "$FAKE_WS_DIR/calls"
case "$1" in
  jobs) f="$FAKE_WS_DIR/follow-$(basename "$3")" ;;
  reviews) f="$FAKE_WS_DIR/reviews-$(echo "$3" | tr ' ' '_')" ;;
  fetch) f="$FAKE_WS_DIR/fetch-$(basename "$2")" ;;
esac
[ -f "$f" ] || exit 1
cat "$f"
"""

FAKE_WAKE = """#!/bin/sh
log="$1"
shift
printf '%s\\n' "$@" >> "$log"
"""


def reviews(name, rating, count):
    return (f"sources: ambitionbox: ok (1)\n\n== ambitionbox ==\n{name}\n  {rating}/5 | {count}+ employee reviews | "
            f"{name} is rated {rating}/5.\n  https://www.ambitionbox.com/reviews/x\n")


NO_REVIEWS = "sources: glassdoor: no matching result, ambitionbox: no matching result\n"
UNREAD_OWN = ("Data Scientist · Acme · Pune\nurl: " + FOREIGN_URL + "\n\n" + "We build models. " * 40 +
              "\n\n== company's own posting ==\nhttps://careers.acme.example/jobs/77 (found via a web search). Not a "
              "system with an open API: read it with fetch_page, or open it with the browser tool.")


def run_jh(*args, home=None, env=None):
    base = {key: value for key, value in os.environ.items() if not key.startswith("JH_")}
    base["JH_HOME"] = str(home)
    base.update(env or {})
    return subprocess.run([sys.executable, "-m", "jh.cli", *args], cwd=REPO, env=base, capture_output=True, text=True)


class VetTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)
        self.fake = Path(self.tmp.name) / "fake"
        self.fake.mkdir()
        (Path(self.tmp.name) / "ws.sh").write_text(FAKE_WS)
        (Path(self.tmp.name) / "wake.sh").write_text(FAKE_WAKE)
        self.wake_log = Path(self.tmp.name) / "wake.log"
        self.env = {"JH_WS": f"sh {Path(self.tmp.name) / 'ws.sh'}", "FAKE_WS_DIR": str(self.fake),
                    "JH_WAKE_CMD": f"sh {Path(self.tmp.name) / 'wake.sh'} {self.wake_log}"}
        prefs = self.home / "profile" / "preferences.toml"
        prefs.write_text(prefs.read_text().replace("roles = []", 'roles = ["machine learning engineer", "data scientist"]')
                         .replace("approvers = []", 'approvers = ["telegram:1"]'))

    def call(self, *args):
        result = run_jh(*args, "--json", home=self.home, env=self.env)
        return result.returncode, json.loads(result.stdout) if result.stdout.strip() else result.stderr

    def ok(self, *args):
        code, data = self.call(*args)
        self.assertEqual(code, 0, data)
        return data

    def answer(self, name, text):
        (self.fake / name).write_text(text)

    def calls(self):
        path = self.fake / "calls"
        return path.read_text().splitlines() if path.exists() else []

    def row(self, sql, params=()):
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            conn.row_factory = sqlite3.Row
            return dict(conn.execute(sql, params).fetchone())

    def add_hirist_job(self, rating=3.8):
        self.answer("follow-nobroker-com-machine-learning-engineer-1689965", (FIXTURES / "ws_detail_hirist.txt").read_text())
        self.answer("reviews-NoBroker.com", reviews("NoBroker", rating, "3,100"))
        return self.ok("add", HIRIST_URL, "--title", "Machine Learning Engineer", "--company", "NoBroker.com",
                       "--source", "hirist")["id"]


class VetTests(VetTestCase):
    def test_vet_stores_the_whole_posting_where_it_was_seen_and_the_rating(self):
        job_id = self.add_hirist_job()
        result = self.ok("vet", str(job_id))
        self.assertEqual((result["freshness"], result["where"]), ("verified_open", "board"))
        job = self.row("SELECT * FROM jobs WHERE id = ?", (job_id,))
        self.assertIn("Responsibilities", job["description"])
        self.assertEqual((job["exp_text"], job["location"], job["verified_where"]), ("5-7 yrs", "Bangalore", "board"))
        self.assertIsNotNone(job["vetted_at"])
        company = self.row("SELECT * FROM companies WHERE name = 'NoBroker.com'")
        self.assertEqual((company["rating"], company["rating_reviews"], company["rating_source"]), (3.8, 3100, "ambitionbox"))
        self.assertIn("rated 3.8 (ambitionbox 3.8 (3100))", job["reasons"])

    def test_a_low_rating_moves_the_job_down_and_keeps_it(self):
        good = self.ok("show", str(self.vetted(self.add_hirist_job(rating=4.2))))["fit"]
        with sqlite3.connect(self.home / "jh.db") as conn:
            conn.execute("DELETE FROM company_ratings")
            conn.execute("UPDATE companies SET rated_at = NULL")
        self.answer("reviews-NoBroker.com", reviews("NoBroker", 2.1, "3,100"))
        low = self.ok("show", str(self.vetted(1)))
        self.assertLess(low["fit"], good)
        self.assertGreater(low["fit"], 0)
        self.assertFalse(any(gap.startswith("excluded") for gap in low["missing"]))

    def vetted(self, job_id):
        self.ok("vet", str(job_id))
        return job_id

    def test_ratings_from_several_sources_count_one_to_one_and_a_wrong_one_can_be_dropped(self):
        job_id = self.vetted(self.add_hirist_job(rating=4.0))
        self.ok("company", "rating", "NoBroker.com", "glassdoor", "--rating", "2.0", "--reviews", "400",
                "--url", "https://www.glassdoor.co.in/Reviews/x")
        listed = self.ok("company", "rating", "NoBroker.com")
        self.assertEqual([row["source"] for row in listed["sources"]], ["ambitionbox", "glassdoor"])
        self.assertAlmostEqual(listed["rating"], 3.0, places=1)
        both = self.ok("show", str(job_id))["fit"]
        self.ok("company", "rating", "NoBroker.com", "glassdoor", "--wrong", "a different NoBroker")
        self.assertAlmostEqual(self.ok("company", "rating", "NoBroker.com")["rating"], 4.0, places=1)
        self.assertGreater(self.ok("show", str(job_id))["fit"], both)
        self.ok("vet", str(job_id))  # a later lookup keeps the mark
        self.assertEqual(self.row("SELECT wrong, note FROM company_ratings WHERE source = 'glassdoor'"),
                         {"wrong": 1, "note": "a different NoBroker"})

    def test_an_unrated_company_is_looked_up_once(self):
        self.answer("follow-nobroker-com-machine-learning-engineer-1689965", (FIXTURES / "ws_detail_hirist.txt").read_text())
        self.answer("reviews-NoBroker.com", NO_REVIEWS)
        job_id = self.ok("add", HIRIST_URL, "--title", "ML Engineer", "--company", "NoBroker.com")["id"]
        self.ok("vet", str(job_id))
        self.ok("vet", str(job_id))
        self.assertEqual(sum(1 for call in self.calls() if call.startswith("reviews")), 1)
        company = self.row("SELECT rating, rated_at FROM companies WHERE name = 'NoBroker.com'")
        self.assertIsNone(company["rating"])
        self.assertIsNotNone(company["rated_at"])
        self.assertIn("company 8/15: unrated", self.row("SELECT reasons FROM jobs")["reasons"])

    def test_an_agency_name_marks_the_company_as_staffing(self):
        self.answer("follow-job-listings-151226025656", (FIXTURES / "ws_detail_naukri.txt").read_text())
        self.answer("reviews-Multi_Recruit", NO_REVIEWS)
        job_id = self.ok("add", AGENCY_URL, "--title", "Sr AI Engineer", "--company", "Multi Recruit")["id"]
        self.ok("vet", str(job_id))
        self.assertEqual(self.row("SELECT employer_type FROM companies")["employer_type"], "staffing")
        self.assertIn("an agency", self.row("SELECT reasons FROM jobs WHERE id = ?", (job_id,))["reasons"])

    def test_an_own_posting_with_no_api_is_read_with_fetch(self):
        self.answer("follow-data-scientist-acme-1", UNREAD_OWN)
        self.answer("fetch-77", "Data Scientist at Acme. " * 40)
        self.answer("reviews-Acme", reviews("Acme", 4.1, "120"))
        job_id = self.ok("add", FOREIGN_URL, "--title", "Data Scientist", "--company", "Acme")["id"]
        result = self.ok("vet", str(job_id))
        self.assertEqual((result["freshness"], result["where"]), ("verified_open", "employer"))
        job = self.row("SELECT employer_url, verified_where FROM jobs")
        self.assertEqual((job["employer_url"], job["verified_where"]), ("https://careers.acme.example/jobs/77", "employer"))

    def test_a_failed_read_stores_nothing_about_the_posting(self):
        job_id = self.ok("add", HIRIST_URL, "--title", "ML Engineer", "--company", "NoBroker.com")["id"]
        self.ok("vet", str(job_id))
        job = self.row("SELECT vetted_at, freshness FROM jobs")
        self.assertEqual((job["vetted_at"], job["freshness"]), (None, "unverified"))

    def test_a_restart_of_the_search_server_is_waited_out(self):
        answers = iter([(1, "", "ws: cannot reach the search server at x"), (1, "ws: cannot reach the search server", ""), (0, "a job", "")])
        with mock.patch.object(sources, "run_once", lambda argv, limit: next(answers)), mock.patch.object(sources.time, "sleep") as slept:
            self.assertEqual(sources.run_command(["ws"]), (0, "a job", ""))
        self.assertEqual(slept.call_count, 2)

    def test_pages_that_need_the_browser_are_read_one_at_a_time(self):
        ids = [self.ok("add", url, "--title", title, "--company", "Acme")["id"] for url, title in ((AGENCY_URL, "Data Scientist"), ("https://www.hirist.com/j/a-1", "ML Engineer"))]
        self.assertEqual(cmd_vet.by_reader(self.home, ids), ([ids[1]], [ids[0]]))

    def test_one_failing_job_does_not_end_the_run(self):
        ids = [self.ok("add", f"https://www.hirist.com/j/some-{n}", "--title", "Data Scientist", "--company", f"Acme {n}")["id"] for n in range(3)]

        def read(home, job_id, now):
            if job_id == ids[0]:
                raise sqlite3.OperationalError("database is locked")
            return {"id": job_id}

        args = SimpleNamespace(job_id=None, due=10, home=str(self.home), minutes=5, workers=3, wake_if=None)
        with mock.patch.object(cmd_vet, "read_job", read):
            result = cmd_vet.cmd_vet(args)
        self.assertEqual((result["vetted"], len(result["failed"])), (2, 1))
        with mock.patch.object(cmd_vet, "read_job", side_effect=OSError("disk full")), self.assertRaisesRegex(RuntimeError, "3 jobs failed"):
            cmd_vet.cmd_vet(args)

    def test_due_vets_unvetted_jobs_best_first_and_wakes_for_judgment(self):
        low = self.ok("add", "https://www.hirist.com/j/low-1", "--title", "Accountant", "--company", "Acme")["id"]
        high = self.add_hirist_job()
        result = self.ok("vet", "--due", "1", "--wake-if", "1")
        self.assertEqual([item["id"] for item in result["results"]], [high])
        self.assertNotEqual(high, low)
        self.assertIn("waiting for your judgment", self.wake_log.read_text())


class ReadyTests(VetTestCase):
    def vetted_job(self):
        job_id = self.add_hirist_job()
        self.ok("vet", str(job_id))
        return job_id

    def test_a_vetted_job_waits_for_judgment_then_is_ready(self):
        job_id = self.vetted_job()
        self.assertEqual(self.ok("list", "--ready")["jobs"], [])
        todo = self.ok("list", "--todo", "--min-fit", "0")["jobs"]
        self.assertEqual([job["id"] for job in todo], [job_id])
        self.assertEqual(len(todo[0]["missing"]), 2)
        self.ok("company", "set", "NoBroker.com", "culture=4", "outlook=3", "intel_note=steady; long hours in sales")
        self.ok("judge", str(job_id), "--work", "4", "--goals", "3", "--note", "agents and fine-tuning, security domain")
        ready = self.ok("list", "--ready")["jobs"]
        self.assertEqual([job["id"] for job in ready], [job_id])
        self.assertEqual(ready[0]["where"], "board")
        self.assertIn("judged 4/5", self.row("SELECT reasons FROM jobs")["reasons"])
        self.assertIsNotNone(self.row("SELECT intel_at FROM companies")["intel_at"])

    def test_judgments_are_0_to_5(self):
        job_id = self.vetted_job()
        self.assertEqual(self.call("judge", str(job_id), "--work", "6", "--goals", "3")[0], 1)
        self.assertEqual(self.call("company", "set", "NoBroker.com", "culture=9")[0], 1)

    def test_apply_needs_a_ready_job_unless_forced(self):
        job_id = self.vetted_job()
        code, data = self.call("act", "propose", "--kind", "apply", "--target", f"job:{job_id}")
        self.assertEqual(code, 2)
        self.assertIn("not ready", data["error"])
        forced = self.ok("act", "propose", "--kind", "apply", "--target", f"job:{job_id}", "--force", "the person asked")
        self.assertTrue(forced["needs_approval"])

    def test_set_corrects_a_job_and_rescores_it(self):
        job_id = self.ok("add", "https://www.hirist.com/j/x-2", "--title", "Data Scientist", "--company", "OpenAI",
                         "--location", "Mountain View", "--remote", "1")["id"]
        before = self.ok("show", str(job_id))["fit"]
        self.ok("set", str(job_id), "remote_scope=IN")
        after = self.ok("show", str(job_id))
        self.assertGreater(after["fit"], before)
        self.assertEqual(after["remote_scope"], "IN")
        self.assertEqual(self.call("set", str(job_id), "fit=99")[0], 1)

    def test_changing_the_preferences_rescores_every_job(self):
        job_id = self.vetted_job()
        before = self.ok("show", str(job_id))["fit"]
        prefs = self.home / "profile" / "preferences.toml"
        prefs.write_text(prefs.read_text().replace("location = 15 ", "location = 60 "))
        self.assertNotEqual(self.ok("show", str(job_id))["fit"], before)


if __name__ == "__main__":
    unittest.main()
