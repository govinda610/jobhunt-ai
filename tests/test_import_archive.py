"""`jh import linkedin-archive DIR`: the synthetic archive in tests/fixtures/linkedin_archive (invented people,
companies and URLs) imported into a temp workspace through the real CLI, plus unit checks of the parsers."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import tomllib
import unittest
from contextlib import closing
from pathlib import Path

from jh import cmd_import

REPO = Path(__file__).resolve().parent.parent
ARCHIVE = REPO / "tests" / "fixtures" / "linkedin_archive"


def run_jh(*args, home):
    env = {key: value for key, value in os.environ.items() if key != "JH_HOME"}
    env["JH_HOME"] = str(home)
    return subprocess.run([sys.executable, "-m", "jh.cli", *args, "--json"], cwd=REPO, env=env,
                          capture_output=True, text=True)


class ParserTests(unittest.TestCase):
    def test_every_export_date_format_becomes_utc_z(self):
        self.assertEqual(cmd_import.parse_utc("2026-12-15 11:43:55 UTC"), "2026-12-15T11:43:55Z")
        self.assertEqual(cmd_import.parse_utc("4/14/22, 9:32 AM"), "2022-04-14T09:32:00Z")
        self.assertEqual(cmd_import.parse_utc("11/2/23, 4:05 PM"), "2023-11-02T16:05:00Z")
        self.assertEqual(cmd_import.parse_utc("01 Mar 2021"), "2021-03-01T00:00:00Z")
        self.assertEqual(cmd_import.parse_utc("2026-12-15T11:43:55Z"), "2026-12-15T11:43:55Z")
        self.assertEqual(cmd_import.parse_utc("2026-12-15 17:13:55+05:30"), "2026-12-15T11:43:55Z")
        self.assertIsNone(cmd_import.parse_utc("someday"))

    def test_profile_keys_match_across_spellings(self):
        self.assertEqual(cmd_import.profile_key("http://WWW.Fixture-Social.test/in/someone/?trk=x"),
                         "https://fixture-social.test/in/someone")
        self.assertIsNone(cmd_import.profile_key(None))

    def test_strength_follows_message_count(self):
        self.assertEqual([cmd_import.strength_for(count) for count in (1, 2, 3, 9, 10, 29, 30)],
                         [4, 4, 5, 5, 6, 6, 7])

    def test_recruiter_kind_needs_a_recruiting_title(self):
        self.assertEqual(cmd_import.recruiter_kind("Senior Recruiter", "Quillfield Staffing"), "recruiter-agency")
        self.assertEqual(cmd_import.recruiter_kind("Talent Partner", "Hollowmere Systems"), "recruiter-inhouse")
        self.assertEqual(cmd_import.recruiter_kind("HR Business Partner", None), "recruiter-inhouse")
        self.assertIsNone(cmd_import.recruiter_kind("Data Engineer", "Quillfield Staffing"))
        self.assertIsNone(cmd_import.recruiter_kind(None, None))

    def test_question_answers_splits_pairs_and_skips_blanks(self):
        self.assertEqual(cmd_import.question_answers("Notice?:30 days | broken | Empty?: "), [("Notice?", "30 days")])


class ArchiveImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)

    def import_archive(self, folder=ARCHIVE):
        result = run_jh("import", "linkedin-archive", str(folder), home=self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def query(self, sql, params=()):
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(sql, params).fetchall()]

    def contact(self, name):
        return self.query("SELECT c.*, co.name AS company FROM contacts c"
                          " LEFT JOIN companies co ON co.id = c.company_id WHERE c.name = ?", (name,))[0]

    def counts(self):
        return [self.query(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]
                for table in ("companies", "jobs", "applications", "contacts")]

    def test_counts_for_each_part(self):
        data = self.import_archive()
        self.assertEqual(data["connections"], {"new": 3, "updated": 0, "skipped": 0})
        self.assertEqual(data["messages"], {"new": 1, "updated": 3, "recruiters": 2, "unnamed": 0})
        self.assertEqual(data["applications"], {"new": 2, "skipped": 1})
        self.assertEqual(data["saved_jobs"], {"new": 1, "skipped": 0})
        self.assertEqual(data["companies_watched"], 3)
        self.assertEqual(data["answers"], 5)
        self.assertEqual((data["invitations_sent"], data["invitations_received"]), (2, 1))
        self.assertEqual(data["missing"], [])
        self.assertEqual(data["suggestions"], {
            "roles": ["Data Engineer", "ML Engineer"],
            "locations": ["Bengaluru", "Pune", "Remote"],
            "keywords": ["data engineer", "python"],
        })

    def test_message_history_sets_strength_last_contact_and_kind(self):
        self.import_archive()
        tomas = self.contact("Tomas Invented")
        self.assertEqual((tomas["strength"], tomas["last_contact"], tomas["kind"]),
                         (4, "2026-12-16T09:00:00Z", "recruiter-agency"))
        nia = self.contact("Nia Placeholder")
        self.assertEqual((nia["strength"], nia["last_contact"], nia["kind"]),
                         (5, "2026-10-03T10:00:00Z", "first-degree"))
        self.assertEqual(self.contact("Lena Hiringstub")["kind"], "recruiter-inhouse")

    def test_unknown_sender_becomes_a_stranger_and_the_user_is_not_a_contact(self):
        self.import_archive()
        ravi = self.contact("Ravi Fixture")
        self.assertEqual((ravi["kind"], ravi["strength"], ravi["last_contact"], ravi["company_id"]),
                         ("stranger", 4, "2026-11-02T08:15:00Z", None))
        self.assertEqual(ravi["profile_url"], "https://www.fixture-social.test/in/ravi-fixture")
        self.assertEqual(self.query("SELECT COUNT(*) AS n FROM contacts WHERE name = 'Avery Owner'")[0]["n"], 0)

    def test_message_text_is_never_stored(self):
        self.import_archive()
        self.assertNotIn(b"Invented note text", (self.home / "jh.db").read_bytes())

    def test_applications_keep_date_resume_and_channel(self):
        self.import_archive()
        app = self.query("SELECT a.*, j.title, j.status, j.sources FROM applications a"
                         " JOIN jobs j ON j.id = a.job_id WHERE j.title = 'Data Analyst'")[0]
        self.assertEqual((app["stage"], app["channel"], app["resume_variant"], app["created_at"],
                          app["next_action_at"]),
                         ("applied", "linkedin", "fixture-cv-analytics.pdf", "2022-04-14T09:32:00Z", None))
        self.assertEqual((app["status"], app["sources"]), ("applied", "linkedin-history,linkedin-saved"))

    def test_saved_jobs_are_labelled_once_and_merge_with_applied_jobs(self):
        self.import_archive()
        labels = {row["canonical_url"]: row["label"] for row in self.query("SELECT canonical_url, label FROM jobs")}
        self.assertEqual(labels, {
            "https://jobs.fixture-board.test/postings/101": 1,
            "https://jobs.fixture-board.test/postings/202": None,
            "https://jobs.fixture-board.test/postings/303": 1,
        })

    def test_an_existing_label_is_kept(self):
        self.import_archive()
        job_303 = self.query("SELECT id FROM jobs WHERE canonical_url LIKE '%/303'")[0]["id"]
        self.assertEqual(run_jh("label", str(job_303), "0", home=self.home).returncode, 0)
        self.import_archive()
        self.assertEqual(self.query("SELECT label FROM jobs WHERE id = ?", (job_303,))[0]["label"], 0)

    def test_follows_watch_only_discovered_companies(self):
        added = run_jh("company", "add", "Quillfield Staffing", "--tier", "target", home=self.home)
        self.assertEqual(added.returncode, 0)
        data = self.import_archive()
        self.assertEqual(data["companies_watched"], 2)
        tiers = {row["name"]: row["tier"] for row in self.query("SELECT name, tier FROM companies")}
        self.assertEqual(tiers["Quillfield Staffing"], "target")
        self.assertEqual(tiers["Tessellate Robotics"], "watching")

    def test_answers_file_keeps_the_newest_answer_and_is_private(self):
        self.import_archive()
        path = self.home / "profile" / "answers.linkedin.toml"
        answers = tomllib.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(answers, {
            "Are you open to relocation?": "No",
            "Notice period?": "30 days",
            "Work authorisation?": "Yes",
            "Preferred shift?": "Day",
            "Expected salary band?": "Invented band",
        })
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_second_import_adds_nothing(self):
        self.import_archive()
        rows_before = self.counts()
        data = self.import_archive()
        self.assertEqual(data["connections"]["new"], 0)
        self.assertEqual(data["messages"], {"new": 0, "updated": 0, "recruiters": 0, "unnamed": 0})
        self.assertEqual((data["applications"]["new"], data["saved_jobs"]["new"], data["companies_watched"]), (0, 0, 0))
        self.assertEqual(self.counts(), rows_before)

    def test_a_missing_part_is_skipped_and_reported(self):
        folder = Path(self.tmp.name) / "archive"
        folder.mkdir()
        shutil.copy(ARCHIVE / "messages.csv", folder)
        data = self.import_archive(folder)
        self.assertIn("Connections.csv", data["missing"])
        self.assertNotIn("messages.csv", data["missing"])
        self.assertNotIn("connections", data)
        self.assertEqual(data["messages"]["new"], 4)

    def test_a_folder_that_does_not_exist_exits_1(self):
        result = run_jh("import", "linkedin-archive", str(Path(self.tmp.name) / "nowhere"), home=self.home)
        self.assertEqual(result.returncode, 1)


if __name__ == "__main__":
    unittest.main()
