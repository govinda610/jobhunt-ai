"""Tests for what keeps the app quick with many jobs: the migration that adds labels and indexes, and the kept piles."""

import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from jh import db, vetting
from jh.shared import open_db
from jh.timeutil import iso, utc_now
from kabootar import workspace

BEFORE = db.MIGRATIONS.index(db.years_as_labels)


class Workspace(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        (self.home / "profile").mkdir()
        (self.home / "profile" / "preferences.toml").write_text('[search]\nroles = ["analyst"]\n')
        workspace.look_again()
        self.addCleanup(workspace.look_again)

    def job(self, conn, title, text="", fit=70):
        now = iso(utc_now())
        return conn.execute("INSERT INTO jobs (canonical_url, title, location, description, first_seen, last_seen, fit) VALUES (?, ?, 'Pune', ?, ?, ?, ?)", (f"https://a.example/{title}", title, text, now, now, fit)).lastrowid


class MigrationTests(Workspace):
    def test_old_jobs_get_their_years_and_two_programs_can_upgrade_at_once(self):
        with mock.patch.object(db, "MIGRATIONS", db.MIGRATIONS[:BEFORE]), open_db(self.home) as conn:
            for n in range(300):
                self.job(conn, f"Analyst {n}", "At least 4 years of experience with SQL." if n % 2 else "We have been here for 20 years.")
        failed = []

        def upgrade():
            try:
                with open_db(self.home):
                    pass
            except Exception as error:  # noqa: BLE001 - any failure is the finding
                failed.append(error)

        together = [threading.Thread(target=upgrade) for _ in range(6)]
        for one in together:
            one.start()
        for one in together:
            one.join()
        self.assertEqual(failed, [])
        with open_db(self.home) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], len(db.MIGRATIONS))
            self.assertEqual([tuple(row) for row in conn.execute("SELECT exp_text, COUNT(*) FROM jobs GROUP BY 1")], [(None, 150), ("4+ years", 150)])


class KeptPilesTests(Workspace):
    def titles(self):
        return sorted(job["title"] for job in workspace.jobs(self.home, [])["jobs"])

    def test_made_once_until_something_changes(self):
        with open_db(self.home) as conn:
            first = self.job(conn, "One")
        self.assertEqual(self.titles(), ["One"])
        with mock.patch.object(vetting, "jobs_with_gaps", side_effect=AssertionError("made again")):
            self.assertEqual(self.titles(), ["One"])
            self.assertEqual(len(workspace.find(self.home, "one")["jobs"]), 1)
        with open_db(self.home) as conn:
            self.job(conn, "Two")
        self.assertEqual(self.titles(), ["One", "Two"])
        with open_db(self.home) as conn:
            conn.execute("UPDATE jobs SET status = 'archived' WHERE id = ?", (first,))
        self.assertEqual(self.titles(), ["Two"])

    def test_a_saved_job_shows_as_saved_at_once(self):
        with open_db(self.home) as conn:
            job = self.job(conn, "One")
        self.titles()
        for act, saved in (("save", True), ("unsave", False)):
            workspace.mark_job(self.home, job, act)
            self.assertEqual([row["saved"] for row in workspace.jobs(self.home, [])["jobs"]], [saved])

    def test_new_settings_score_the_jobs_and_change_the_stamp(self):
        with open_db(self.home) as conn:
            self.job(conn, "Analyst", fit=1)
        self.titles()
        stamp, fit = workspace.jobs_stamp(self.home), workspace.jobs(self.home, [])["jobs"][0]["fit"]
        (self.home / "profile" / "preferences.toml").write_text('[search]\nroles = ["plumber"]\n')
        self.assertLess(workspace.jobs(self.home, [])["jobs"][0]["fit"], fit)
        self.assertNotEqual(workspace.jobs_stamp(self.home), stamp)

    def test_a_job_that_was_checked_but_has_no_text_is_still_listed(self):
        with open_db(self.home) as conn:
            conn.execute("UPDATE jobs SET vetted_at = first_seen, description = NULL WHERE id = ?", (self.job(conn, "Analyst"),))
        self.assertIn("the full posting read (jh vet)", vetting.jobs_with_gaps(self.home, utc_now(), brief=True)[0]["missing"])

    def test_a_list_reads_no_description(self):
        with open_db(self.home) as conn:
            self.job(conn, "One", "words " * 100)
            rows = vetting.jobs_with_company(conn, "1", brief=True)
        self.assertNotIn("description", rows[0])
        self.assertEqual(rows[0]["words"], 0)  # not read yet


if __name__ == "__main__":
    unittest.main()
