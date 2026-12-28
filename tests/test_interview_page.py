"""Tests for the page of an interview (kabootar/interview.py) and for saying in the app how it went."""

from datetime import timedelta

from jh.shared import UsageError
from jh.timeutil import iso
from kabootar import asks, interview, workspace
from tests.test_applications import NOW, AppCase, ago

BRIEF = """# Prep brief: round 1, Acme, Data Analyst

## 1. The round
- Date and time: {{date}}
- Interviewers: Meera Pillai

## 3. What the role needs, and our evidence
| Must-have | Our evidence (master CV) | Gap to name |
|---|---|---|
| SQL | Four years | none |

## 4. Likely questions (reported, not certain)
1. A window function (reported Glassdoor)

## 7. Three questions to ask them
1. What is a good first month?

## 8. Checklist
- [ ] Try the link

## Their dress code
Shirt.
"""


class InterviewPageTests(AppCase):
    def setUp(self):
        super().setUp()
        self.app = self.add(at=ago(days=9))["id"]

    def test_the_brief_in_the_order_that_helps_on_the_way(self):
        self.record(self.app, "interview", when=iso(NOW + timedelta(hours=20)), note="With Meera")
        self.assertEqual(interview.interview(self.home, self.app)["parts"], [])
        path = self.home / "out" / f"app-{self.app}" / "prep-round-1.md"
        path.parent.mkdir(parents=True)
        path.write_text(BRIEF)
        page = interview.interview(self.home, self.app)
        self.assertEqual([part["part"] for part in page["parts"]], ["round", "asked", "ask", "needs", "check", "other"])
        self.assertEqual((page["parts"][0]["lines"], page["parts"][3]["rows"], page["parts"][4]["lines"]), (["Interviewers: Meera Pillai"], [["SQL", "Four years", "none"]], ["Try the link"]))
        self.assertEqual((page["note"], page["round"]), ("With Meera", 1))

    def test_how_it_went_moves_the_application_and_is_there_for_the_next_round(self):
        self.record(self.app, "interview", at=ago(days=4), when=ago(hours=5))
        said = workspace.change_application(self.home, {"act": "went", "id": self.app, "went": "well", "next": "round", "when": iso(NOW + timedelta(days=3)), "said": "They asked about joins."})
        self.assertEqual(said["applied"][0]["next"]["what"], "interview")
        page = interview.interview(self.home, self.app)
        self.assertEqual((page["round"], page["earlier"][0]["went"], page["earlier"][0]["said"]), (2, "well", "They asked about joins."))
        workspace.change_application(self.home, {"act": "undo", "event": said["event"]})
        self.assertEqual((interview.interview(self.home, self.app)["round"], self.row(self.app)["next"]["what"]), (1, "how_was_it"))

    def test_the_bot_is_told_which_application(self):
        self.assertIn(f"application {self.app}, Data Analyst at Acme", asks.note(self.home, "brief", self.app))
        with self.assertRaises((LookupError, UsageError)):
            asks.note(self.home, "brief", 999)
