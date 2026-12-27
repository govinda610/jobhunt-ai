"""Tests for companies, jobs and applications (`jh company`, `jh add`, `jh list`, `jh show`, `jh mark`, `jh label`,
`jh app`) and the company cooldown in `jh act propose`. Everything runs through the real CLI."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FORMAT = "%Y-%m-%dT%H:%M:%SZ"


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


def utc(text):
    return datetime.strptime(text, FORMAT).replace(tzinfo=timezone.utc)


class WorkspaceTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)

    def call(self, *args):
        return run_json(self.home, *args)

    def ok(self, *args):
        code, data = run_json(self.home, *args)
        self.assertEqual(code, 0, data)
        return data

    def add_job(self, url, *flags, title=None, company="Acme"):
        """Add a job; the title defaults to the URL so that each test job is distinct."""
        return self.ok("add", url, "--title", title or url, "--company", company, *flags)["id"]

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

    def assertDaysFromNow(self, text, days):
        expected = datetime.now(timezone.utc) + timedelta(days=days)
        self.assertLess(abs((utc(text) - expected).total_seconds()), 120, text)


class CompanyTests(WorkspaceTestCase):
    def test_add_twice_updates_the_same_company(self):
        first = self.ok("company", "add", "Acme", "--tier", "target")
        second = self.ok("company", "add", "ACME", "--tier", "watching")
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(second["id"], first["id"])
        self.assertEqual(self.row("SELECT tier FROM companies WHERE id = ?", (first["id"],))["tier"], "watching")

    def test_tier_must_be_a_known_tier(self):
        code, _ = self.call("company", "add", "Acme", "--tier", "gold")
        self.assertEqual(code, 1)

    def test_list_filters_by_tier(self):
        self.ok("company", "add", "Acme", "--tier", "target")
        self.ok("company", "add", "Globex", "--tier", "avoid")
        listed = self.ok("company", "list", "--tier", "target")["companies"]
        self.assertEqual([company["name"] for company in listed], ["Acme"])

    def test_set_changes_fields_and_rejects_unknown_keys(self):
        self.ok("company", "add", "Acme")
        self.ok("company", "set", "Acme", "tier=avoid", "notes=slow hiring")
        row = self.row("SELECT tier, notes FROM companies WHERE name = 'Acme'")
        self.assertEqual((row["tier"], row["notes"]), ("avoid", "slow hiring"))
        code, _ = self.call("company", "set", "Acme", "bogus=1")
        self.assertEqual(code, 1)

    def test_show_reports_job_contact_and_application_counts(self):
        job = self.add_job("https://acme.example/jobs/1")
        self.ok("app", "new", str(job))
        shown = self.ok("company", "show", "Acme")
        self.assertEqual((shown["jobs"], shown["contacts"], shown["applications"]), (1, 0, 1))
        self.assertEqual(shown["tier"], "discovered")


class AddJobTests(WorkspaceTestCase):
    def test_same_url_again_returns_the_same_job_and_adds_the_source(self):
        first = self.ok("add", "https://jobs.acme.example/role/1?utm_source=x", "--title", "Data Engineer",
                        "--company", "Acme", "--source", "linkedin")
        second = self.ok("add", "https://JOBS.acme.example/role/1/", "--title", "Data Engineer",
                         "--company", "Acme", "--source", "naukri")
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(second["id"], first["id"])
        self.assertEqual(self.row("SELECT sources FROM jobs WHERE id = ?", (first["id"],))["sources"], "linkedin,naukri")

    def test_same_job_from_another_source_is_matched_by_content_hash(self):
        first = self.ok("add", "https://boards.example/acme/123", "--title", "Data Engineer", "--company", "Acme",
                        "--location", "Remote", "--source", "linkedin")
        second = self.ok("add", "https://naukri.example/job/999", "--title", "  data   ENGINEER ", "--company", "acme",
                         "--location", "remote", "--source", "naukri")
        self.assertEqual((second["id"], second["created"]), (first["id"], False))
        row = self.row("SELECT canonical_url, sources FROM jobs WHERE id = ?", (first["id"],))
        self.assertEqual(row["canonical_url"], "https://boards.example/acme/123")
        self.assertEqual(row["sources"], "linkedin,naukri")

    def test_different_location_is_a_different_job(self):
        remote = self.ok("add", "https://x.example/1", "--title", "Data Engineer", "--company", "Acme",
                         "--location", "Remote")
        pune = self.ok("add", "https://x.example/2", "--title", "Data Engineer", "--company", "Acme",
                       "--location", "Pune")
        self.assertTrue(pune["created"])
        self.assertNotEqual(pune["id"], remote["id"])

    def test_new_job_needs_a_title(self):
        code, _ = self.call("add", "https://x.example/9", "--company", "Acme")
        self.assertEqual(code, 1)


    def test_remote_flag_takes_0_or_1(self):
        code, _ = self.call("add", "https://x.example/9", "--title", "T", "--remote", "2")
        self.assertEqual(code, 1)

    def test_optional_fields_are_stored_with_normalized_dates(self):
        description = Path(self.tmp.name) / "jd.txt"
        description.write_text("Build data pipelines")
        job = self.add_job("https://x.example/5", "--remote", "1", "--posted-at", "2026-03-01",
                           "--description-file", str(description))
        shown = self.ok("show", str(job))
        self.assertEqual((shown["remote"], shown["posted_at"], shown["description"]),
                         (1, "2026-03-01T00:00:00Z", "Build data pipelines"))

    def test_missing_description_file_is_a_usage_error(self):
        code, _ = self.call("add", "https://x.example/6", "--title", "T", "--description-file", "/no/such/jd.txt")
        self.assertEqual(code, 1)


class ListTests(WorkspaceTestCase):
    def make(self, title, company, fit, first_seen):
        job = self.add_job(f"https://jobs.example/{title.lower()}", title=title, company=company)
        self.seed("UPDATE jobs SET fit = ?, first_seen = ? WHERE id = ?", (fit, first_seen, job))
        return job

    def listed_ids(self, *flags):
        return [job["id"] for job in self.ok("list", *flags)["jobs"]]

    def test_orders_by_fit_then_newest_with_unscored_last(self):
        a = self.make("A", "Acme", 80, "2026-01-01T00:00:00Z")
        b = self.make("B", "Acme", 90, "2026-01-02T00:00:00Z")
        c = self.make("C", "Globex", None, "2026-01-03T00:00:00Z")
        d = self.make("D", "Acme", 80, "2026-01-05T00:00:00Z")
        self.assertEqual(self.listed_ids(), [b, d, a, c])

    def test_filters_by_fit_company_status_and_freshness(self):
        a = self.make("A", "Acme", 80, "2026-01-01T00:00:00Z")
        b = self.make("B", "Acme", 90, "2026-01-02T00:00:00Z")
        c = self.make("C", "Globex", None, "2026-01-03T00:00:00Z")
        self.ok("mark", str(a), "shortlisted")
        self.seed("UPDATE jobs SET freshness = 'closed' WHERE id = ?", (c,))
        self.assertEqual(self.listed_ids("--min-fit", "85"), [b])
        self.assertEqual(self.listed_ids("--company", "acme"), [b, a])
        self.assertEqual(self.listed_ids("--status", "shortlisted"), [a])
        self.assertEqual(self.listed_ids("--freshness", "closed"), [c])

    def test_limit_defaults_to_twenty(self):
        for number in range(21):
            self.add_job(f"https://x.example/{number}")
        self.assertEqual(len(self.ok("list")["jobs"]), 20)
        self.assertEqual(len(self.ok("list", "--limit", "3")["jobs"]), 3)

    def test_each_item_has_the_listed_fields(self):
        self.add_job("https://x.example/7", "--location", "Remote")
        item = self.ok("list")["jobs"][0]
        self.assertEqual(set(item), {"id", "title", "company", "location", "fit", "ghost", "freshness", "status", "url"})


class JobStatusTests(WorkspaceTestCase):
    def test_mark_sets_status_and_logs_an_inbound_event(self):
        job = self.add_job("https://x.example/1")
        self.ok("mark", str(job), "shortlisted")
        self.assertEqual(self.row("SELECT status FROM jobs WHERE id = ?", (job,))["status"], "shortlisted")
        event = self.row("SELECT direction, state, target, summary FROM events WHERE kind = 'job_status'")
        self.assertEqual(event, {"direction": "in", "state": "logged", "target": f"job:{job}",
                                 "summary": "new -> shortlisted"})

    def test_mark_rejects_unknown_status(self):
        job = self.add_job("https://x.example/2")
        code, _ = self.call("mark", str(job), "hired")
        self.assertEqual(code, 1)

    def test_label_takes_plus_one_minus_one_or_zero(self):
        job = self.add_job("https://x.example/3")
        def stored_label():
            return self.row("SELECT label FROM jobs WHERE id = ?", (job,))["label"]

        self.ok("label", str(job), "+1")
        self.assertEqual(stored_label(), 1)
        self.ok("label", str(job), "-1")
        self.assertEqual(stored_label(), -1)
        self.ok("label", str(job), "0")
        self.assertEqual(stored_label(), 0)
        self.assertEqual(len(self.query("SELECT id FROM events WHERE kind = 'job_label'")), 3)

    def test_show_includes_company_name_and_application(self):
        job = self.add_job("https://x.example/4")
        self.assertIsNone(self.ok("show", str(job))["application"])
        self.ok("app", "new", str(job))
        shown = self.ok("show", str(job))
        self.assertEqual((shown["company"], shown["application"]["stage"]), ("Acme", "preparing"))

    def test_show_unknown_job_exits_1(self):
        code, _ = self.call("show", "999")
        self.assertEqual(code, 1)


class ApplicationTests(WorkspaceTestCase):
    def test_app_new_is_one_per_job_and_marks_the_job_applying(self):
        job = self.add_job("https://x.example/1")
        first = self.ok("app", "new", str(job), "--channel", "linkedin", "--variant", "v2")
        second = self.ok("app", "new", str(job))
        self.assertTrue(first["created"])
        self.assertEqual((second["id"], second["created"]), (first["id"], False))
        self.assertEqual(self.row("SELECT status FROM jobs WHERE id = ?", (job,))["status"], "applying")
        stored = self.row("SELECT channel, resume_variant, stage FROM applications WHERE id = ?", (first["id"],))
        self.assertEqual(stored, {"channel": "linkedin", "resume_variant": "v2", "stage": "preparing"})

    def test_app_new_for_unknown_job_exits_1(self):
        code, _ = self.call("app", "new", "999")
        self.assertEqual(code, 1)

    def test_applied_sets_a_three_day_follow_up_and_the_job_status(self):
        job = self.add_job("https://x.example/2")
        app = self.ok("app", "new", str(job))["id"]
        self.ok("app", "stage", str(app), "applied")
        row = self.row("SELECT stage, next_action_at FROM applications WHERE id = ?", (app,))
        self.assertEqual(row["stage"], "applied")
        self.assertDaysFromNow(row["next_action_at"], 3)
        self.assertEqual(self.row("SELECT status FROM jobs WHERE id = ?", (job,))["status"], "applied")

    def test_rejected_does_not_put_the_company_in_cooldown(self):
        job = self.add_job("https://x.example/3")
        app = self.ok("app", "new", str(job))["id"]
        self.ok("app", "stage", str(app), "rejected")
        company = self.row("SELECT status, cooldown_until FROM companies WHERE name = 'Acme'")
        self.assertEqual(company, {"status": "cold", "cooldown_until": None})

    def test_every_stage_change_logs_an_app_stage_event(self):
        job = self.add_job("https://x.example/4")
        app = self.ok("app", "new", str(job))["id"]
        self.ok("app", "stage", str(app), "screening", "--note", "recruiter call")
        self.ok("app", "stage", str(app), "interview")
        events = self.query("SELECT direction, state, summary FROM events WHERE kind = 'app_stage' ORDER BY id")
        self.assertEqual([event["summary"] for event in events],
                         ["preparing -> screening: recruiter call", "screening -> interview"])
        self.assertEqual({(event["direction"], event["state"]) for event in events}, {("in", "logged")})

    def test_stage_must_be_a_known_stage(self):
        job = self.add_job("https://x.example/5")
        app = self.ok("app", "new", str(job))["id"]
        code, _ = self.call("app", "stage", str(app), "hired")
        self.assertEqual(code, 1)


    def test_app_list_filters_by_stage(self):
        first = self.ok("app", "new", str(self.add_job("https://x.example/6")))["id"]
        second = self.ok("app", "new", str(self.add_job("https://x.example/7")))["id"]
        self.ok("app", "stage", str(second), "interview")
        listed = self.ok("app", "list", "--stage", "interview")["applications"]
        self.assertEqual([app["id"] for app in listed], [second])
        self.assertEqual(len(self.ok("app", "list")["applications"]), 2)
        self.assertNotIn(first, [app["id"] for app in listed])

    def test_app_set_stores_dates_as_utc_timestamps(self):
        app = self.ok("app", "new", str(self.add_job("https://x.example/8")))["id"]
        self.ok("app", "set", str(app), "assessment_due=2026-01-05", "next_action_at=2026-02-01T09:30:00Z",
                "channel=referral")
        row = self.row("SELECT assessment_due, next_action_at, channel FROM applications WHERE id = ?", (app,))
        self.assertEqual(row, {"assessment_due": "2026-01-05T00:00:00Z", "next_action_at": "2026-02-01T09:30:00Z",
                               "channel": "referral"})

    def test_app_set_rejects_bad_dates_and_unknown_keys(self):
        app = self.ok("app", "new", str(self.add_job("https://x.example/9")))["id"]
        bad_date, _ = self.call("app", "set", str(app), "offer_expires=next tuesday")
        unknown_key, _ = self.call("app", "set", str(app), "salary=1")
        self.assertEqual((bad_date, unknown_key), (1, 1))


class CooldownTests(WorkspaceTestCase):
    def setUp(self):
        super().setUp()
        self.rejected_job = self.add_job("https://acme.example/1")
        self.other_job = self.add_job("https://acme.example/2")

    def propose(self, kind, job):
        # These jobs are never vetted: --force skips the readiness gate (tests/test_vet.py) so the cooldown rules show.
        return self.call("act", "propose", "--kind", kind, "--target", f"job:{job}", "--force", "cooldown test")

    def reject_at_acme(self):
        app = self.ok("app", "new", str(self.rejected_job))["id"]
        self.ok("app", "stage", str(app), "rejected")

    def test_a_past_rejection_does_not_refuse_a_new_application(self):
        self.reject_at_acme()
        code, data = self.propose("apply", self.other_job)
        self.assertEqual(code, 0)
        self.assertEqual([entry["title"] for entry in data["history"]], ["https://acme.example/1"])

    def test_history_covers_the_whole_group_and_is_empty_without_earlier_applications(self):
        self.ok("company", "add", "Acme Tech")
        self.ok("company", "link", "Acme Tech", "Acme")
        sibling = self.add_job("https://acme.example/3", company="Acme Tech")
        self.assertEqual(self.propose("apply", sibling)[1]["history"], [])
        self.reject_at_acme()
        history = self.propose("apply", sibling)[1]["history"]
        self.assertEqual([entry["company"] for entry in history], ["Acme"])

    def test_explicit_cooldown_refuses_apply_at_that_company(self):
        self.ok("company", "set", "Acme", "cooldown_until=2999-01-01")
        code, data = self.propose("apply", self.other_job)
        self.assertEqual(code, 2)
        self.assertIn("company Acme is in cooldown until", data["error"])

    def test_explicit_cooldown_on_the_group_root_refuses_apply_at_a_child(self):
        self.ok("company", "add", "Acme Tech")
        self.ok("company", "link", "Acme Tech", "Acme")
        child_job = self.add_job("https://acme.example/3", company="Acme Tech")
        self.ok("company", "set", "Acme", "cooldown_until=2999-01-01")
        code, data = self.propose("apply", child_job)
        self.assertEqual(code, 2)
        self.assertIn("company Acme is in cooldown until", data["error"])

    def test_cooldown_does_not_block_other_kinds(self):
        self.ok("company", "set", "Acme", "cooldown_until=2999-01-01")
        code, _ = self.propose("profile_edit", self.other_job)
        self.assertEqual(code, 0)

    def test_apply_is_allowed_once_the_cooldown_has_passed(self):
        self.ok("company", "set", "Acme", "cooldown_until=2000-01-01")
        code, _ = self.propose("apply", self.other_job)
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
