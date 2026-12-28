"""Tests for the last seven days in numbers (jh/week.py)."""

from datetime import timedelta

from jh import act, week
from jh import jobs_store as store
from jh.timeutil import iso
from tests.test_applications import NOW, AppCase, ago


class WeekTests(AppCase):
    def week(self):
        return week.week(self.home)

    def test_what_came_back_is_only_news_from_them_in_these_days(self):
        app, old = self.add(at=ago(days=30))["id"], self.add(company="Globex", at=ago(days=60))["id"]
        self.record(old, "rejected", at=ago(days=20))
        self.record(app, "seen", at=ago(days=6))
        self.record(app, "interview", at=ago(days=3), when=iso(NOW + timedelta(days=2)))
        self.add(company="Initech")  # sent today: not something that came back
        self.assertEqual([(item["company"], item["stage"]) for item in self.week()["back"]], [("Acme", "interview"), ("Acme", "seen")])

    def test_where_the_jobs_came_from(self):
        with self.conn:
            for number, source in enumerate(("naukri", "naukri", "hirist")):
                store.upsert_job(self.conn, f"https://jobs.example/{number}", f"Analyst {number}", "Acme", source)
            self.conn.execute("UPDATE jobs SET fit = 90 WHERE title = 'Analyst 0'")
            self.conn.execute("UPDATE jobs SET fit = 90, first_seen = ? WHERE title = 'Analyst 2'", (ago(days=9),))
        found = self.week()
        self.assertEqual((found["found"], found["fits"], found["sources"]), (2, 1, [{"source": "naukri", "found": 2, "fits": 1}]))

    def test_people_who_wrote_back(self):
        with self.conn:
            person = self.conn.execute("INSERT INTO contacts (name, created_at, updated_at) VALUES ('Mina Rao', ?, ?)", (ago(days=9), ago(days=9))).lastrowid
            act.log_event(self.conn, "reply", target=f"contact:{person}", summary="Sure!")
        found = self.week()
        self.assertEqual(([row["name"] for row in found["replies"]], list(found["answered_by"])), (["Mina Rao"], [str(person)]))

    def test_the_proposals_of_this_weeks_review_only(self):
        folder = self.home / "out" / "weekly"
        folder.mkdir(parents=True)
        text = "# Review\n\n## 8. Proposed changes\n1. Shall I look in Hyderabad too? Why: 9 of the 14 best jobs were there\n2. {{question}}? Why: {{numbers}}\n3. A line without a question\n\n## 9. Rest\n1. Not this?\n"
        (folder / f"review-{ago(days=20)[:10]}.md").write_text(text)
        self.assertEqual(self.week()["proposals"], [])
        (folder / f"review-{ago(days=1)[:10]}.md").write_text(text)
        self.assertEqual([(item["ask"], item["why"]) for item in self.week()["proposals"]], [("Shall I look in Hyderabad too?", "9 of the 14 best jobs were there")])
