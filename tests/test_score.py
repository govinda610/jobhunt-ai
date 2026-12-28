"""Tests for jh/score.py: the pure fit and ghost functions. Tables of cases; missing data never excludes."""

import re
import unittest
from datetime import datetime, timedelta, timezone

from jh import prefs, score

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
LONG = "x" * 250


def stamp(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def search(**changes):
    """What the scorer reads (prefs.scoring): the template's defaults with changes applied."""
    return {**prefs.scoring(prefs.DEFAULTS), **changes}


def job(**changes):
    """A jobs row as scoring sees it. Unknown values are None, as for a job from a bare `jh add`."""
    defaults = {
        "title": "Engineer", "company": "Acme", "company_tier": "discovered", "employer_type": None,
        "description": None, "location": None, "country": None, "remote": None, "exp_text": None,
        "posted_at": None, "first_seen": stamp(NOW), "comp_text": None, "comp_min": None, "comp_max": None,
        "comp_currency": None, "freshness": "unverified",
    }
    return {**defaults, **changes}


def rating_row(rating, reviews, source="ambitionbox"):
    return {"source": source, "rating": rating, "reviews": reviews, "breakdown": None, "wrong": 0}


def points(reasons, part):
    """The points a part earned, read from its reason: 'role 30/30: ...' gives 30."""
    for reason in reasons:
        found = re.match(rf"{part} (\d+)/\d+:", reason)
        if found:
            return int(found.group(1))
    raise AssertionError(f"no {part} reason in {reasons}")


class ExclusionTests(unittest.TestCase):
    """Only a gone posting, a job judged irrelevant and a company never to show are excluded; everything else only moves a job down."""
    CASES = [
        ("the posting is closed", job(freshness="closed"), search(), True),
        ("the posting is probably gone", job(freshness="likely_closed"), search(), True),
        ("judged irrelevant: work 0/5", job(work_fit=0, goal_fit=3), search(), True),
        ("work 1/5 is weak, not irrelevant", job(work_fit=1, goal_fit=1), search(), False),
        ("a dealbreaker word", job(title="Night shift analyst"), search(dealbreakers=["night shift"]), False),
        ("a company they never want to see", job(company_never=1), search(), True),
        ("company on the avoid list", job(company_tier="avoid"), search(), False),
        ("country outside the list, not remote", job(country="USA"), search(remote_ok=False), False),
        ("pay below the floor", job(comp_max=1200000, comp_currency="INR"), search(comp_floor=1500000), False),
        ("rated very low", job(company_ratings=[rating_row(1.2, 900)]), search(), False),
        ("minimum experience above the max", job(exp_text="8-12 Yrs"), search(max_years=5), False),
        ("nothing known", job(), search(dealbreakers=["x"], comp_floor=1500000, max_years=1), False),
    ]

    def test_exclusion_rules(self):
        for name, candidate, prefs, excluded in self.CASES:
            with self.subTest(name):
                fit_score, reasons = score.fit(candidate, prefs, NOW)
                self.assertEqual(reasons[0].startswith("excluded:"), excluded, reasons)
                if excluded:
                    self.assertEqual(fit_score, 0)


class PenaltyTests(unittest.TestCase):
    def assert_halved(self, candidate, prefs, plain_prefs, word):
        plain, _ = score.fit({**candidate, "company_tier": "discovered"}, plain_prefs, NOW)
        penalised, reasons = score.fit(candidate, prefs, NOW)
        self.assertLessEqual(abs(penalised - plain / 2), 1, reasons)
        self.assertTrue(any(reason.startswith(f"penalty: {word}") for reason in reasons), reasons)

    def test_a_dealbreaker_word_halves_the_fit(self):
        candidate = job(title="Night shift analyst")
        self.assert_halved(candidate, search(dealbreakers=["night shift"]), search(), "dealbreaker")

    def test_the_avoid_list_halves_the_fit(self):
        self.assert_halved(job(company_tier="avoid"), search(), search(), "company on the avoid list")


class PartTests(unittest.TestCase):
    def assert_points(self, cases, part):
        for name, candidate, prefs, expected in cases:
            with self.subTest(name):
                _, reasons = score.fit(candidate, prefs, NOW)
                self.assertEqual(points(reasons, part), expected, reasons)

    def test_role(self):
        self.assert_points([
            ("full match", job(title="Machine Learning Engineer II"), search(roles=["machine learning engineer"]), 15),
            ("two of three words", job(title="Machine Learning Lead"), search(roles=["machine learning engineer"]), 10),
            ("no words", job(title="Data Analyst"), search(roles=["machine learning engineer"]), 0),
            ("best of several roles", job(title="ML Engineer"), search(roles=["data scientist", "ml engineer"]), 15),
            ("no roles set is neutral", job(title="Data Analyst"), search(), 8),
        ], "role")

    def test_role_reason_names_the_role(self):
        _, reasons = score.fit(job(title="Machine Learning Engineer"), search(roles=["machine learning engineer"]), NOW)
        self.assertIn('role 15/15: matches "machine learning engineer"', reasons)

    def test_skills(self):
        self.assert_points([
            ("two of four", job(description="Python and TensorFlow daily"), search(skills=["python", "tensorflow", "kafka", "spark"]), 5),
            ("symbols match whole phrases", job(description="Strong C++ skills"), search(skills=["c++"]), 10),
            ("no partial words", job(description="xml parser"), search(skills=["ml"]), 0),
            ("no skills set is neutral", job(), search(), 5),
        ], "skills")

    def test_experience(self):
        self.assert_points([
            ("overlaps", job(exp_text="5-10 Yrs"), search(min_years=3, max_years=8), 5),
            ("within two years", job(exp_text="3-5 Years"), search(min_years=6, max_years=8), 3),
            ("far below the range", job(exp_text="1-2 Yrs"), search(min_years=6, max_years=8), 0),
            ("unknown is neutral", job(), search(min_years=3, max_years=8), 3),
        ], "experience")

    def test_location(self):
        abroad = search(locations=["Bengaluru"], places={"IN": 0.8, "NL": 0.5, "US": 0.2, "other": 0.1})
        self.assert_points([
            ("preferred city", job(location="Bengaluru, India"), search(locations=["Bengaluru"]), 15),
            ("another city at home", job(location="Pune"), search(locations=["Bengaluru"]), 12),
            ("remote open to home", job(location="Pune", remote=True), search(locations=["Bengaluru"]), 15),
            ("remote but remote is not ok", job(location="Pune", remote=True), search(locations=["Bengaluru"], remote_ok=False), 12),
            ("location unknown is neutral", job(), search(locations=["Bengaluru"]), 8),
            ("an EU country", job(location="Amsterdam, Netherlands"), abroad, 8),
            ("the US is lower than the EU", job(location="Mountain View"), abroad, 3),
            ("remote, but only from the US", job(location="Mountain View", remote=True), abroad, 3),
            ("remote from anywhere", job(location="Remote, worldwide", remote=True), abroad, 15),
            ("remote, where from not stated", job(location="Remote", remote=True), abroad, 12),
            ("the agent set the scope", job(location="Mountain View", remote=True, remote_scope="IN"), abroad, 15),
            ("a country not listed", job(location="Sydney"), abroad, 2),
            ("the agent set the country", job(location="Somewhere odd", country="NL"), abroad, 8),
        ], "location")

    def test_pay(self):
        self.assert_points([
            ("stated and above the floor", job(comp_max=3000000, comp_currency="INR"), search(comp_floor=1500000), 10),
            ("not stated", job(), search(comp_floor=1500000), 5),
            ("another currency with no rate is unknown", job(comp_max=3000, comp_currency="USD"), search(comp_floor=1500000), 5),
            ("another currency converted", job(comp_max=200000, comp_currency="USD"), search(comp_floor=1500000, fx={"USD": 85}), 10),
            ("below the floor earns nothing", job(comp_max=1200000, comp_currency="INR"), search(comp_floor=1500000), 0),
            ("remote has a floor of its own", job(comp_max=4000000, comp_currency="INR", remote=1), search(comp_floor=4500000, comp_floor_remote=4000000), 10),
            ("the same pay with an office to go to", job(comp_max=4000000, comp_currency="INR"), search(comp_floor=4500000, comp_floor_remote=4000000), 0),
            ("hybrid is not remote", job(comp_max=4000000, comp_currency="INR", remote=1, location="Pune (Hybrid)"), search(comp_floor=4500000, comp_floor_remote=4000000), 0),
            ("no floor for remote: the one floor", job(comp_max=4000000, comp_currency="INR", remote=1), search(comp_floor=4500000), 0),
            ("converted, below the floor", job(comp_max=10000, comp_currency="USD"), search(comp_floor=1500000, fx={"USD": 85}), 0),
        ], "pay")

    def test_company(self):
        judged = {"company_culture": 5, "company_outlook": 5}
        self.assert_points([
            ("nothing known is neutral", job(), search(), 8),
            ("well rated on many reviews, good culture and outlook",
             job(company_ratings=[rating_row(4.3, 500)], **judged), search(), 15),
            ("middling rating", job(company_ratings=[rating_row(3.0, 500)], **judged), search(), 12),
            ("a high rating on 3 reviews counts little", job(company_ratings=[rating_row(4.3, 3)]), search(), 9),
            ("a low rating moves it down, never out", job(company_ratings=[rating_row(1.7, 18)]), search(), 6),
            ("an agency counts less", job(employer_type="staffing"), search(), 5),
        ], "company")

    def test_target(self):
        self.assert_points([
            ("listed company, any case", job(company="acme"), search(companies=["Acme"]), 5),
            ("target tier", job(company_tier="target"), search(), 5),
            ("other company", job(), search(companies=["Globex"]), 0),
        ], "target")

    def test_work_and_goals(self):
        wanted = search(work=["fine-tuning", "reinforcement learning", "agents"])
        self.assert_points([
            ("judged", job(work_fit=4), wanted, 8),
            ("not judged: wanted work in the posting", job(description="Fine-tuning and reinforcement learning"), wanted, 7),
            ("not judged, nothing set", job(), search(), 5),
        ], "work")
        self.assert_points([("judged", job(goal_fit=5), search(), 10), ("not judged", job(), search(), 5)], "goals")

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
                        posted_at=stamp(NOW - timedelta(days=1)), work_fit=5, goal_fit=5,
                        company_ratings=[rating_row(4.5, 2000)], company_culture=5, company_outlook=5)
        prefs = search(roles=["machine learning engineer"], skills=["python", "tensorflow"], locations=["Bengaluru"],
                       min_years=3, max_years=8, comp_floor=1500000)
        fit_score, reasons = score.fit(candidate, prefs, NOW)
        self.assertEqual(fit_score, 100, reasons)

    def test_missing_data_is_neutral_and_never_excludes(self):
        fit_score, reasons = score.fit(job(), search(), NOW)
        self.assertEqual(fit_score, 50)
        self.assertEqual(len(reasons), 10)
        self.assertFalse(reasons[0].startswith("excluded:"))


class SynonymFitTests(unittest.TestCase):
    def test_abbreviated_title_matches_the_full_role(self):
        _, reasons = score.fit(job(title="Sr. ML Engineer"), search(roles=["senior machine learning engineer"]), NOW)
        self.assertEqual(points(reasons, "role"), 15, reasons)

    def test_abbreviated_skill_in_the_description_matches(self):
        _, reasons = score.fit(job(description="GenAI platform"), search(skills=["generative ai"]), NOW)
        self.assertEqual(points(reasons, "skills"), 10, reasons)

    def test_city_spellings_match(self):
        _, reasons = score.fit(job(location="Bangalore"), search(locations=["Bengaluru"]), NOW)
        self.assertEqual(points(reasons, "location"), 15, reasons)

    def test_dealbreaker_is_matched_on_canonical_text(self):
        _, reasons = score.fit(job(description="Generative AI role"), search(dealbreakers=["Gen-AI"]), NOW)
        self.assertTrue(any(reason.startswith("penalty: dealbreaker") for reason in reasons), reasons)

    def test_the_person_groups_are_used_when_passed(self):
        groups = [["agentic ai", "ai agents"]]
        candidate = job(description="We build AI agents")
        _, without = score.fit(candidate, search(skills=["agentic ai"]), NOW)
        _, with_groups = score.fit(candidate, search(skills=["agentic ai"]), NOW, groups=groups)
        self.assertEqual(points(without, "skills"), 0)
        self.assertEqual(points(with_groups, "skills"), 10)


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
