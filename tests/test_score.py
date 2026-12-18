"""Tests for jh/score.py: the pure fit and ghost functions. Tables of cases; missing data never excludes."""

import re
import unittest
from datetime import datetime, timedelta, timezone

from jh import score

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
LONG = "x" * 250


def stamp(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def search(**changes):
    """A [search] table as prefs.load returns it: the template's defaults with changes applied."""
    defaults = {
        "roles": [], "companies": [], "skills": [], "locations": [], "countries": ["India"], "remote_ok": True,
        "min_years": 0, "max_years": 99, "comp_floor": 0, "comp_currency": "INR", "dealbreakers": [],
        "brief_jobs": 5, "fit_bar": 60, "ghost_ceiling": 70,
    }
    return {**defaults, **changes}


def job(**changes):
    """A jobs row as scoring sees it. Unknown values are None, as for a job from a bare `jh add`."""
    defaults = {
        "title": "Engineer", "company": "Acme", "company_tier": "discovered", "employer_type": None,
        "description": None, "location": None, "country": None, "remote": None, "exp_text": None,
        "posted_at": None, "first_seen": stamp(NOW), "comp_text": None, "comp_min": None, "comp_max": None,
        "comp_currency": None, "freshness": "unverified",
    }
    return {**defaults, **changes}


def points(reasons, part):
    """The points a part earned, read from its reason: 'role 30/30: ...' gives 30."""
    for reason in reasons:
        found = re.match(rf"{part} (\d+)/\d+:", reason)
        if found:
            return int(found.group(1))
    raise AssertionError(f"no {part} reason in {reasons}")


class ExclusionTests(unittest.TestCase):
    CASES = [
        ("dealbreaker in title", job(title="Night shift analyst"), search(dealbreakers=["night shift"]), True),
        ("dealbreaker in description", job(description="Rotational night shift"), search(dealbreakers=["night shift"]), True),
        ("dealbreaker matches whole words only", job(title="Javascript developer"), search(dealbreakers=["java"]), False),
        ("company on the avoid list", job(company_tier="avoid"), search(), True),
        ("target company is not excluded", job(company_tier="target"), search(), False),
        ("country outside the list, not remote, remote not ok", job(country="USA"), search(remote_ok=False), True),
        ("country inside the list, remote not ok", job(country="India"), search(remote_ok=False), False),
        ("country outside the list, remote ok", job(country="USA"), search(remote_ok=True), False),
        ("country outside the list, but the job is remote", job(country="USA", remote=True), search(remote_ok=False), False),
        ("pay below floor in the same currency", job(comp_max=1200000, comp_currency="INR"), search(comp_floor=1500000), True),
        ("pay below floor in another currency is not compared", job(comp_max=50000, comp_currency="USD"), search(comp_floor=1500000), False),
        ("pay not stated", job(), search(comp_floor=1500000), False),
        ("minimum experience above the max", job(exp_text="8-12 Yrs"), search(max_years=5), True),
        ("minimum experience equal to the max", job(exp_text="5-10 Yrs"), search(max_years=5), False),
        ("nothing known is never excluded", job(), search(dealbreakers=["x"], comp_floor=1500000, max_years=1), False),
    ]

    def test_exclusion_rules(self):
        for name, candidate, prefs, excluded in self.CASES:
            with self.subTest(name):
                fit_score, reasons = score.fit(candidate, prefs, NOW)
                self.assertEqual(reasons[0].startswith("excluded:"), excluded, reasons)
                if excluded:
                    self.assertEqual(fit_score, 0)


class PartTests(unittest.TestCase):
    def assert_points(self, cases, part):
        for name, candidate, prefs, expected in cases:
            with self.subTest(name):
                _, reasons = score.fit(candidate, prefs, NOW)
                self.assertEqual(points(reasons, part), expected, reasons)

    def test_role(self):
        self.assert_points([
            ("full match", job(title="Machine Learning Engineer II"), search(roles=["machine learning engineer"]), 30),
            ("two of three words", job(title="Machine Learning Lead"), search(roles=["machine learning engineer"]), 20),
            ("no words", job(title="Data Analyst"), search(roles=["machine learning engineer"]), 0),
            ("best of several roles", job(title="ML Engineer"), search(roles=["data scientist", "ml engineer"]), 30),
            ("no roles set is neutral", job(title="Data Analyst"), search(), 15),
        ], "role")

    def test_role_reason_names_the_role(self):
        _, reasons = score.fit(job(title="Machine Learning Engineer"), search(roles=["machine learning engineer"]), NOW)
        self.assertIn('role 30/30: matches "machine learning engineer"', reasons)

    def test_skills(self):
        self.assert_points([
            ("two of four", job(description="Python and TensorFlow daily"), search(skills=["python", "tensorflow", "kafka", "spark"]), 13),
            ("symbols match whole phrases", job(description="Strong C++ skills"), search(skills=["c++"]), 25),
            ("no partial words", job(description="xml parser"), search(skills=["ml"]), 0),
            ("no skills set is neutral", job(), search(), 13),
        ], "skills")

    def test_experience(self):
        self.assert_points([
            ("overlaps", job(exp_text="5-10 Yrs"), search(min_years=3, max_years=8), 10),
            ("within two years", job(exp_text="3-5 Years"), search(min_years=6, max_years=8), 5),
            ("far below the range", job(exp_text="1-2 Yrs"), search(min_years=6, max_years=8), 0),
            ("unknown is neutral", job(), search(min_years=3, max_years=8), 5),
        ], "experience")

    def test_location(self):
        self.assert_points([
            ("preferred city", job(location="Bengaluru, India"), search(locations=["Bengaluru"]), 10),
            ("other place", job(location="Pune"), search(locations=["Bengaluru"]), 2),
            ("remote and remote is ok", job(location="Pune", remote=True), search(locations=["Bengaluru"]), 10),
            ("remote but remote is not ok", job(location="Pune", remote=True), search(locations=["Bengaluru"], remote_ok=False), 2),
            ("location unknown is neutral", job(), search(locations=["Bengaluru"]), 5),
        ], "location")

    def test_pay(self):
        self.assert_points([
            ("stated and above the floor", job(comp_max=3000000, comp_currency="INR"), search(comp_floor=1500000), 10),
            ("not stated", job(), search(comp_floor=1500000), 5),
            ("stated in another currency is unknown", job(comp_max=3000, comp_currency="USD"), search(comp_floor=1500000), 5),
        ], "pay")

    def test_company(self):
        self.assert_points([
            ("listed company, any case", job(company="acme"), search(companies=["Acme"]), 10),
            ("target tier", job(company_tier="target"), search(), 10),
            ("other company", job(), search(companies=["Globex"]), 5),
        ], "company")

    def test_recency(self):
        self.assert_points([
            ("posted a day ago", job(posted_at=stamp(NOW - timedelta(days=1))), search(), 5),
            ("posted five days ago", job(posted_at=stamp(NOW - timedelta(days=5))), search(), 4),
            ("posted three weeks ago", job(posted_at=stamp(NOW - timedelta(days=21))), search(), 2),
            ("posted two months ago", job(posted_at=stamp(NOW - timedelta(days=60))), search(), 1),
            ("posting date unknown", job(), search(), 3),
        ], "recency")


class FitTests(unittest.TestCase):
    def test_a_strong_match_scores_100(self):
        candidate = job(title="Machine Learning Engineer", company_tier="target", description="Python, TensorFlow",
                        location="Bengaluru", exp_text="5-7 Yrs", comp_max=3000000, comp_currency="INR",
                        posted_at=stamp(NOW - timedelta(days=1)))
        prefs = search(roles=["machine learning engineer"], skills=["python", "tensorflow"], locations=["Bengaluru"],
                       min_years=3, max_years=8, comp_floor=1500000)
        fit_score, reasons = score.fit(candidate, prefs, NOW)
        self.assertEqual(fit_score, 100, reasons)

    def test_missing_data_is_neutral_and_never_excludes(self):
        fit_score, reasons = score.fit(job(), search(), NOW)
        self.assertEqual(fit_score, 51)
        self.assertEqual(len(reasons), 7)
        self.assertFalse(reasons[0].startswith("excluded:"))


class SynonymFitTests(unittest.TestCase):
    def test_abbreviated_title_matches_the_full_role(self):
        _, reasons = score.fit(job(title="Sr. ML Engineer"), search(roles=["senior machine learning engineer"]), NOW)
        self.assertEqual(points(reasons, "role"), 30, reasons)

    def test_abbreviated_skill_in_the_description_matches(self):
        _, reasons = score.fit(job(description="GenAI platform"), search(skills=["generative ai"]), NOW)
        self.assertEqual(points(reasons, "skills"), 25, reasons)

    def test_city_spellings_match(self):
        _, reasons = score.fit(job(location="Bangalore"), search(locations=["Bengaluru"]), NOW)
        self.assertEqual(points(reasons, "location"), 10, reasons)

    def test_dealbreaker_is_matched_on_canonical_text(self):
        fit_score, reasons = score.fit(job(description="Generative AI role"), search(dealbreakers=["Gen-AI"]), NOW)
        self.assertEqual(fit_score, 0)
        self.assertTrue(reasons[0].startswith("excluded:"), reasons)

    def test_the_person_groups_are_used_when_passed(self):
        groups = [["agentic ai", "ai agents"]]
        candidate = job(description="We build AI agents")
        _, without = score.fit(candidate, search(skills=["agentic ai"]), NOW)
        _, with_groups = score.fit(candidate, search(skills=["agentic ai"]), NOW, groups=groups)
        self.assertEqual(points(without, "skills"), 0)
        self.assertEqual(points(with_groups, "skills"), 25)


class GhostTests(unittest.TestCase):
    CASES = [
        ("fresh with a full description", job(description=LONG, comp_max=3000000), 0),
        ("posted 50 days ago", job(description=LONG, comp_max=1, posted_at=stamp(NOW - timedelta(days=50))), 20),
        ("posted 61 days ago scores 30 instead", job(description=LONG, comp_max=1, posted_at=stamp(NOW - timedelta(days=61))), 30),
        ("old by first seen when no posting date", job(description=LONG, comp_max=1, first_seen=stamp(NOW - timedelta(days=50))), 20),
        ("likely closed", job(description=LONG, comp_max=1, freshness="likely_closed"), 30),
        ("closed", job(description=LONG, comp_max=1, freshness="closed"), 40),
        ("short description", job(description="Short", comp_max=1), 10),
        ("walk-in in title", job(title="Walk-in drive for Java", description=LONG, comp_max=1), 15),
        ("earn in title", job(title="Earn big from home", description=LONG, comp_max=1), 15),
        ("consultancy", job(employer_type="consultancy", description=LONG, comp_max=1), 15),
        ("staffing", job(employer_type="staffing", description=LONG, comp_max=1), 15),
        ("product company", job(employer_type="product", description=LONG, comp_max=1), 0),
        ("registration fee is a scam signal", job(description=LONG + " registration fee", comp_max=1), 50),
        ("refundable in title is a scam signal", job(title="Refundable kit job", description=LONG, comp_max=1), 50),
        ("no pay and no description", job(), 20),
        ("everything at once is capped at 100", job(freshness="closed", title="Walk-in hiring", employer_type="staffing",
                                                    description="registration fee", posted_at=stamp(NOW - timedelta(days=61))), 100),
    ]

    def test_ghost_table(self):
        for name, candidate, expected in self.CASES:
            with self.subTest(name):
                ghost_score, reasons = score.ghost(candidate, NOW)
                self.assertEqual(ghost_score, expected, reasons)

    def test_scam_signal_is_named(self):
        _, reasons = score.ghost(job(description=LONG + " security deposit", comp_max=1), NOW)
        self.assertTrue(any(reason.startswith("scam signal") for reason in reasons), reasons)


if __name__ == "__main__":
    unittest.main()
