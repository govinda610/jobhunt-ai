"""Unit tests for jh/jobs_store.py: URL normalisation and the guard on which job fields a caller may set."""

import tempfile
import unittest
from pathlib import Path

from jh import db
from jh.jobs_store import normalize_url, upsert_job
from jh.shared import UsageError


class NormalizeUrlTests(unittest.TestCase):
    def test_lowercases_scheme_and_host_but_keeps_path_case(self):
        self.assertEqual(normalize_url("HTTPS://Jobs.Example.COM/Careers/Role-1"),
                         "https://jobs.example.com/Careers/Role-1")

    def test_drops_fragment_and_tracking_params(self):
        url = "https://x.com/job/1?utm_source=a&ref=b&gh_src=c&lipi=d&utm_medium=e&id=5&eBP=f#apply"
        self.assertEqual(normalize_url(url), "https://x.com/job/1?id=5")

    def test_keeps_a_fragment_that_is_the_page_address(self):
        self.assertEqual(normalize_url("https://careers.x.com/#/job/101?utm_source=a"), "https://careers.x.com/#/job/101?utm_source=a")
        self.assertNotEqual(normalize_url("https://careers.x.com/#!/job/1"), normalize_url("https://careers.x.com/#!/job/2"))

    def test_sorts_remaining_params(self):
        self.assertEqual(normalize_url("https://x.com/j?b=2&a=1"), "https://x.com/j?a=1&b=2")

    def test_strips_one_trailing_slash_but_not_the_root_path(self):
        self.assertEqual(normalize_url("https://x.com/job/1/"), "https://x.com/job/1")
        self.assertEqual(normalize_url("https://x.com/"), "https://x.com/")


class UpsertJobGuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.conn = db.connect(Path(tmp.name) / "jh.db")
        self.addCleanup(self.conn.close)
        db.migrate(self.conn)

    def test_a_role_reposted_after_it_closed_is_a_new_job(self):
        first, _ = upsert_job(self.conn, "https://boards.x/acme/1", title="Data Engineer", company="Acme", location="Pune")
        self.assertEqual(upsert_job(self.conn, "https://other.x/9", title="Data Engineer", company="Acme", location="Pune"), (first, False))
        self.conn.execute("UPDATE jobs SET freshness = 'closed' WHERE id = ?", (first,))
        again, created = upsert_job(self.conn, "https://boards.x/acme/2", title="Data Engineer", company="Acme", location="Pune")
        self.assertTrue(created)
        self.assertNotEqual(again, first)

    def test_unknown_job_field_is_a_usage_error(self):
        with self.assertRaises(UsageError):
            upsert_job(self.conn, "https://x.example/1", title="Data Engineer", fingerprint="abc")

    def test_bookkeeping_columns_cannot_be_set_by_a_caller(self):
        with self.assertRaises(UsageError):
            upsert_job(self.conn, "https://x.example/1", title="Data Engineer", content_hash="abc")


if __name__ == "__main__":
    unittest.main()
