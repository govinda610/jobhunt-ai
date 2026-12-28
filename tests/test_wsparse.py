"""Tests for jh/wsparse.py: the text `ws jobs` prints, and the freshness judgement of `ws jobs --url --follow`."""

import unittest
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jh import wsparse

REPO = Path(__file__).resolve().parent.parent
FIXTURE = REPO / "tests" / "fixtures" / "ws_jobs_sample.txt"
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
URL = "https://example.com/job/1"


def stamp(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def job_line(title, company, *fields, url=URL):
    return " · ".join([title, company, *fields, url])


def parse_one(line):
    return wsparse.parse_ws_output(f"== test ==\n{line}\n", now=NOW)["jobs"][0]


class FixtureTests(unittest.TestCase):
    def setUp(self):
        self.result = wsparse.parse_ws_output(FIXTURE.read_text(), now=NOW)
        self.by_title = {job["title"]: job for job in self.result["jobs"]}

    def test_counts_jobs_per_source_without_warnings(self):
        counts = Counter(job["source"] for job in self.result["jobs"])
        self.assertEqual(counts, Counter({"naukri": 3, "foundit": 3, "ats": 2, "linkedin": 2, "indeed": 2}))
        self.assertEqual(self.result["warnings"], [])

    def test_naukri_job_fields(self):
        job = self.by_title["Ai Ml Engineer"]
        self.assertEqual(job["company"], "Optum")
        self.assertEqual(job["location"], "Hybrid - Hyderabad, Pune, Bengaluru")
        self.assertEqual(job["exp_text"], "5-10 Yrs")
        self.assertEqual(job["posted_at"], stamp(NOW))
        self.assertEqual(job["skills"][:2], ["Artificial Intelligence", "Anomaly Detection"])
        self.assertEqual(job["comp_text"], "")
        self.assertTrue(job["url"].startswith("https://www.naukri.com/job-listings-ai-ml-engineer-optum"))

    def test_foundit_job_has_type_and_relative_date(self):
        job = self.by_title["Machine Learning Engineer II, Enki"]
        self.assertEqual(job["type"], "Full time")
        self.assertEqual(job["exp_text"], "3-5 Years")
        self.assertEqual(job["location"], "Bengaluru, India")
        self.assertEqual(job["posted_at"], stamp(NOW - timedelta(minutes=33)))

    def test_linkedin_and_workday_dates(self):
        self.assertEqual(self.by_title["Machine Learning Engineer"]["posted_at"], stamp(NOW - timedelta(days=2)))
        workday = self.by_title["Staff, Machine Learning Engineer"]
        self.assertEqual(workday["posted_at"], stamp(NOW - timedelta(days=6)))
        self.assertEqual(workday["location"], "IN KA BANGALORE Home Office PTPP1")

    def test_indeed_just_posted_is_now(self):
        job = self.by_title["Principal ML Engineer"]
        self.assertEqual(job["posted_at"], stamp(NOW))
        self.assertEqual(job["location"], "Gurugram, Haryana")


class LineTests(unittest.TestCase):
    def test_an_absolute_posting_date_is_the_posted_time(self):
        job = parse_one(job_line("ML Engineer", "Acme", "Bengaluru, Karnataka, India", "2026-12-08"))
        self.assertEqual(job["posted_at"], "2026-12-08T00:00:00Z")
        self.assertEqual(job["location"], "Bengaluru, Karnataka, India")

    def test_login_line_becomes_a_warning(self):
        result = wsparse.parse_ws_output("== naukri ==\nLOGIN NEEDED: sign in to naukri\n", now=NOW)
        self.assertEqual(result, {"jobs": [], "warnings": ["LOGIN NEEDED: sign in to naukri"]})

    def test_ws_error_line_becomes_a_warning(self):
        result = wsparse.parse_ws_output("ws: quota exceeded\n", now=NOW)
        self.assertEqual(result["warnings"], ["ws: quota exceeded"])

    def test_line_without_url_is_skipped_with_a_warning(self):
        result = wsparse.parse_ws_output("== naukri ==\nData Engineer · Acme · Pune\n", now=NOW)
        self.assertEqual(result["jobs"], [])
        self.assertEqual(len(result["warnings"]), 1)

    def test_garbage_never_raises(self):
        result = wsparse.parse_ws_output("hello world\n\n·\n", now=NOW)
        self.assertEqual(result["jobs"], [])
        self.assertEqual(len(result["warnings"]), 2)

    def test_empty_text_is_empty(self):
        self.assertEqual(wsparse.parse_ws_output("", now=NOW), {"jobs": [], "warnings": []})

    def test_job_before_any_header_has_no_source(self):
        bare = wsparse.parse_ws_output(job_line("Data Engineer", "Acme", "Pune") + "\n", now=NOW)
        self.assertIsNone(bare["jobs"][0]["source"])

    def test_remote_is_recognised_from_location(self):
        job = parse_one(job_line("Data Engineer", "Acme", "Remote", "2 days ago"))
        self.assertTrue(job["remote"])
        self.assertEqual(job["location"], "Remote")

    def test_hybrid_is_not_remote(self):
        self.assertNotIn("remote", parse_one(job_line("Data Engineer", "Acme", "Pune (Hybrid)")))

    def test_rupee_lpa_pay_is_per_year_in_rupees(self):
        job = parse_one(job_line("Data Engineer", "Acme", "Pune", "₹25-30 LPA"))
        self.assertEqual((job["comp_text"], job["comp_min"], job["comp_max"], job["comp_currency"]),
                         ("₹25-30 LPA", 2500000.0, 3000000.0, "INR"))

    def test_dollar_k_pay(self):
        job = parse_one(job_line("Data Engineer", "Acme", "Remote", "$120k - $150k"))
        self.assertEqual((job["comp_min"], job["comp_max"], job["comp_currency"]), (120000.0, 150000.0, "USD"))

    def test_not_disclosed_pay_is_empty(self):
        self.assertEqual(parse_one(job_line("Data Engineer", "Acme", "Not disclosed"))["comp_text"], "")

    def test_relative_dates(self):
        cases = [
            ("Just Now", timedelta(0)),
            ("Few Hours Ago", -timedelta(hours=3)),
            ("Posted Today", timedelta(0)),
            ("Posted 6 Days Ago", -timedelta(days=6)),
            ("21 minutes ago", -timedelta(minutes=21)),
            ("2 days ago", -timedelta(days=2)),
            ("1 week ago", -timedelta(weeks=1)),
        ]
        for text, delta in cases:
            with self.subTest(text):
                self.assertEqual(parse_one(job_line("Engineer", "Acme", text))["posted_at"], stamp(NOW + delta))


class FreshnessTests(unittest.TestCase):
    PLAIN = "https://example.com/job/1"
    ATS = "https://acme.wd1.myworkdayjobs.com/careers/job/1"
    LONG = "x" * 400

    def test_judge_freshness_cases(self):
        cases = [
            ("anything at all", 1, self.PLAIN, "unverified"),
            ("this job is closed", 0, self.PLAIN, "closed"),
            ("Sorry, this position has been filled.", 0, self.PLAIN, "closed"),
            ("404 page not found", 0, self.PLAIN, "closed"),
            ("The role is no longer accepting applications", 0, self.PLAIN, "closed"),
            ("This listing has expired", 0, self.PLAIN, "closed"),
            ("Engineer\nurl: x\n\nd\n\n== company's own posting (found via the apply link) ==\nEngineer\nurl: y\n\n"
             + "d" * 300, 0, self.PLAIN, "verified_open"),
            ("Engineer\nurl: x\n\nd\n\n== company's own posting ==\nnot found: no matching job", 0, self.PLAIN,
             "unverified"),
            ("Engineer\nurl: x\n\nd\n\n== company's own posting ==\nhttps://c.example/9 (found via a search). Not a "
             "system with an open API: read it", 0, self.PLAIN, "unverified"),
            ("== company's own posting (found via x) ==\nno longer accepting", 0, self.PLAIN, "closed"),
            (self.LONG, 0, "https://boards.greenhouse.io/acme/jobs/1", "verified_open"),
            (self.LONG, 0, "https://jobs.lever.co/acme/1", "verified_open"),
            ("x" * 299, 0, self.ATS, "unverified"),
            ("x" * 300, 0, self.ATS, "verified_open"),
            (self.LONG, 0, "https://www.google.com/about/careers/applications/jobs/results/1-forward-deployed", "verified_open"),
            (self.LONG, 0, "https://careers.google.com/jobs/results/1", "verified_open"),
            ("x" * 299, 0, "https://careers.google.com/jobs/results/1", "unverified"),
            (self.LONG, 0, "https://evil-google.com/about/careers/jobs/1", "unverified"),
            (self.LONG, 0, self.PLAIN, "unverified"),
            (self.LONG, 0, "https://notlever.co/acme/1", "unverified"),
            (self.LONG, 0, "https://lever.co.evil.example/1", "unverified"),
            ("x" * 600, 0, "https://www.naukri.com/job-listings-1", "verified_open"),
            ("x" * 600, 0, "https://www.linkedin.com/jobs/view/1/", "verified_open"),
            ("x" * 599, 0, "https://www.naukri.com/job-listings-1", "unverified"),
            ("x" * 600, 0, "https://naukri.com.evil.example/1", "unverified"),
            ("x" * 600 + " LOGIN NEEDED: sign in", 0, "https://www.naukri.com/job-listings-1", "unverified"),
        ]
        for output, code, url, expected in cases:
            with self.subTest(output[:30], url=url):
                freshness, reason = wsparse.judge_freshness(output, code, url)
                self.assertEqual(freshness, expected)
                self.assertTrue(reason)


if __name__ == "__main__":
    unittest.main()
