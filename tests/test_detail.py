"""Tests for reading one posting from `ws jobs --url URL --follow` and one employer from `ws reviews employer NAME`:
wsparse.parse_detail, wsparse.judge_posting and wsparse.parse_reviews. Fixtures are real ws output (Dec 2026)."""

import unittest
from datetime import datetime, timezone
from pathlib import Path

from jh import wsparse

FIXTURES = Path(__file__).resolve().parent / "fixtures"
NOW = datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc)
ASHBY_URL = "https://jobs.ashbyhq.com/openai/e9a498f6-957c-4a46-921f-da7353baeef1"
HIRIST_URL = "https://www.hirist.com/j/nobroker-com-machine-learning-engineer-1689965"
NAUKRI_URL = "https://www.naukri.com/job-listings-151226025656"
DESCRIPTION = "Build the agent. " * 40

FOUND = f"""Data Scientist · Acme · Pune
url: https://www.foundit.in/job/1

{DESCRIPTION}

== company's own posting (found via the page's apply link) ==
Data Scientist · Acme · Pune, India
FullTime · hybrid
url: https://boards.greenhouse.io/acme/jobs/9

{DESCRIPTION}"""

UNREAD = f"""Data Scientist · Acme · Pune
url: https://www.foundit.in/job/1

{DESCRIPTION}

== company's own posting ==
https://careers.acme.com/jobs/9 (found via a web search). Not a system with an open API: read it with fetch_page."""

FAILED = UNREAD.replace(". Not a system with an open API: read it with fetch_page.", " — posting removed")


def fixture(name):
    return (FIXTURES / f"ws_detail_{name}.txt").read_text()


class ParseDetailTests(unittest.TestCase):
    def test_ashby_posting(self):
        detail = wsparse.parse_detail(fixture("ashby"), NOW)
        self.assertEqual(detail["title"], "Principal Applied AI Engineer, ChatSRE")
        self.assertEqual(detail["company"], "openai")
        self.assertEqual(detail["location"], "Mountain View")
        self.assertTrue(detail["remote"])
        self.assertEqual((detail["comp_min"], detail["comp_max"], detail["comp_currency"]), (385000, 425000, "USD"))
        self.assertEqual(detail["posted_at"], "2026-12-18T00:00:00Z")
        self.assertTrue(detail["description"].startswith("About the Team"))
        self.assertGreater(len(detail["description"]), 3000)
        self.assertIsNone(detail["own"])

    def test_hirist_posting_with_no_own_posting(self):
        detail = wsparse.parse_detail(fixture("hirist"), NOW)
        self.assertEqual(detail["company"], "NoBroker.com")
        self.assertEqual(detail["location"], "Bangalore")
        self.assertEqual(detail["exp_text"], "5-7 yrs")
        self.assertIn("Responsibilities", detail["description"])
        self.assertNotIn("company's own posting", detail["description"])
        self.assertEqual(detail["own"]["status"], "not_found")

    def test_naukri_lacs_pay_and_experience(self):
        detail = wsparse.parse_detail(fixture("naukri"), NOW)
        self.assertEqual(detail["company"], "Multi Recruit")
        self.assertEqual(detail["exp_text"], "4 - 9 years")
        self.assertEqual((detail["comp_min"], detail["comp_max"], detail["comp_currency"]), (2750000, 4000000, "INR"))
        self.assertEqual(detail["posted_at"], "2026-12-16T00:00:00Z")

    def test_own_posting_found_and_read(self):
        own = wsparse.parse_detail(FOUND, NOW)["own"]
        self.assertEqual(own["status"], "found")
        self.assertEqual(own["url"], "https://boards.greenhouse.io/acme/jobs/9")
        self.assertEqual(own["location"], "Pune, India")
        self.assertGreater(len(own["description"]), 500)

    def test_own_posting_found_but_not_read(self):
        own = wsparse.parse_detail(UNREAD, NOW)["own"]
        self.assertEqual((own["status"], own["url"]), ("unread", "https://careers.acme.com/jobs/9"))

    def test_own_posting_found_but_the_read_failed(self):
        own = wsparse.parse_detail(FAILED, NOW)["own"]
        self.assertEqual((own["status"], own["url"]), ("error", "https://careers.acme.com/jobs/9"))


class JudgePostingTests(unittest.TestCase):
    CASES = [
        ("ats page itself", fixture("ashby"), ASHBY_URL, "verified_open", "employer"),
        ("own posting read", FOUND, "https://www.foundit.in/job/1", "verified_open", "employer"),
        ("board page, no own posting", fixture("hirist"), HIRIST_URL, "verified_open", "board"),
        ("naukri page, no own posting", fixture("naukri"), NAUKRI_URL, "verified_open", "board"),
        ("own posting not read yet", UNREAD, "https://www.foundit.in/job/1", "unverified", "employer"),
        ("own posting read failed", FAILED, "https://www.foundit.in/job/1", "unverified", "employer"),
        ("closed", "Data Scientist · Acme\nurl: x\n\nThis job is no longer accepting applications", HIRIST_URL,
         "closed", None),
    ]

    def test_cases(self):
        for name, text, url, freshness, where in self.CASES:
            with self.subTest(name):
                judged = wsparse.judge_posting(text, 0, url)
                self.assertEqual((judged["freshness"], judged["where"]), (freshness, where), judged["reason"])

    def test_failed_call_is_unverified(self):
        self.assertEqual(wsparse.judge_posting("", 1, HIRIST_URL)["freshness"], "unverified")


class ParseReviewsTests(unittest.TestCase):
    TRAVASH = """sources: glassdoor: failed (ValueError: Glassdoor showed its 'Humans only' bot check), ambitionbox: ok (1)

== ambitionbox ==
Travash Software Solutions
  2.7/5 | 10+ employee reviews | Travash Software Solutions is rated 2.7/5, based on 10+ employee reviews on AmbitionBox.
  - positive: Very nice company.
  https://www.ambitionbox.com/reviews/travash-software-solutions-reviews
"""

    def test_ambitionbox_rating(self):
        rating = wsparse.parse_reviews(self.TRAVASH, "Travash Software Solutions")
        self.assertEqual(rating, {"rating": 2.7, "rating_reviews": 10, "rating_source": "ambitionbox"})

    def test_thousands_of_reviews(self):
        text = self.TRAVASH.replace("Travash Software Solutions", "NoBroker.com").replace("2.7/5 | 10+", "3.0/5 | 3,100+")
        self.assertEqual(wsparse.parse_reviews(text, "NoBroker")["rating_reviews"], 3100)

    def test_a_different_company_is_not_taken(self):
        self.assertIsNone(wsparse.parse_reviews(self.TRAVASH, "Travel Solutions Inc"))

    def test_no_result(self):
        self.assertIsNone(wsparse.parse_reviews("sources: ambitionbox: ok (0)\n", "Acme"))

    OPTUM = """sources: glassdoor: ok (1), ambitionbox: ok (1)

== glassdoor ==
Optum Global Solutions Colombia
  3.8/5 | 14 ratings | via agent Chrome
  - positive (4/5): Good salary and flexibility

== ambitionbox ==
Optum Global Solutions
  3.9/5 | 2,000+ employee reviews | Optum Global Solutions is rated 3.9/5.
"""

    def test_the_exact_name_beats_an_arm_elsewhere(self):
        rating = wsparse.parse_reviews(self.OPTUM, "Optum Global Solutions")
        self.assertEqual(rating, {"rating": 3.9, "rating_reviews": 2000, "rating_source": "ambitionbox"})

    def test_among_close_names_the_most_reviewed_wins(self):
        text = self.OPTUM.replace("ambitionbox ==\nOptum Global Solutions", "ambitionbox ==\nOptum Global Solutions India")
        self.assertEqual(wsparse.parse_reviews(text, "Optum Global Solutions")["rating_reviews"], 2000)


if __name__ == "__main__":
    unittest.main()
