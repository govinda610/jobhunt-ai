"""Tests for the rounds of an interview (jh/rounds.py): which one is next, its brief, how it went, and the evening check for a missing brief."""

import json
import os
import time
from datetime import timedelta
from unittest import mock

from jh import applications, cmd_due, jobs_store, rounds
from jh.shared import UsageError
from jh.timeutil import iso
from tests.test_applications import NOW, AppCase, ago


def ahead(**how):
    return iso(NOW + timedelta(**how))


class RoundCase(AppCase):
    def setUp(self):
        super().setUp()
        self.app = self.add(at=ago(days=20))["id"]

    def now(self):
        app = jobs_store.get_row(self.conn, "applications", self.app, "application")
        return rounds.current(self.home, app, applications.history(self.conn, self.app))

    def write(self, name, days_ago=0):
        path = self.home / self.now()["folder"] / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# Brief\n")
        os.utime(path, (time.time() - days_ago * 86400,) * 2)
        return str(path.relative_to(self.home))

    def went(self, *how, **more):
        with self.conn:
            return rounds.debrief(self.conn, self.home, self.app, *how, **more)


class CurrentTests(RoundCase):
    def test_the_first_round_and_its_brief(self):
        self.record(self.app, "interview", when=ahead(hours=20))
        self.assertEqual(self.now(), {"number": 1, "folder": f"out/app-{self.app}", "brief": None})
        brief = self.write("prep-round-1.md")
        self.assertEqual(self.now()["brief"], brief)

    def test_a_brief_for_an_earlier_talk_is_not_for_the_next_one(self):
        self.record(self.app, "interview", at=ago(days=9), when=ago(days=5))
        self.write("prep-round-1.md", days_ago=6)
        self.assertEqual(self.now()["number"], 1)  # held, not talked about yet
        self.assertIsNotNone(self.now()["brief"])
        self.record(self.app, "interview", when=ahead(hours=20))
        self.assertEqual((self.now()["number"], self.now()["brief"]), (2, None))

    def test_a_brief_counted_differently_but_written_since_the_last_talk_is_the_one(self):
        self.record(self.app, "screening", at=ago(days=9), when=ago(days=5))
        self.record(self.app, "interview", at=ago(days=3), when=ahead(hours=20))
        brief = self.write("prep-round-1.md", days_ago=1)
        self.assertEqual(self.now()["brief"], brief)

    def test_a_time_that_was_moved_is_one_talk(self):
        self.record(self.app, "interview", at=ago(days=9), when=ago(days=5))
        self.record(self.app, "interview", at=ago(days=7), when=ago(days=2))
        self.assertEqual(rounds.talks_held(applications.history(self.conn, self.app), NOW), [ago(days=2)])

    def test_the_folder_that_was_noted_and_never_one_outside(self):
        for noted, expected in (("out/acme-analyst", "out/acme-analyst"), ("out/acme-analyst/resume.pdf", "out/acme-analyst"), ("../elsewhere", f"out/app-{self.app}"), ("out", f"out/app-{self.app}")):
            with self.conn:
                self.conn.execute("UPDATE applications SET archive_path = ?", (noted,))
            self.assertEqual(self.now()["folder"], expected, noted)


class DebriefTests(RoundCase):
    def setUp(self):
        super().setUp()
        self.record(self.app, "interview", at=ago(days=5), when=ago(hours=20))

    def test_waiting_for_their_answer_brings_a_day_to_ask(self):
        self.assertEqual(self.row(self.app)["next"]["what"], "how_was_it")
        said = self.went("well", "wait", said="Good talk.\nThey liked the dashboard story.", asked="A window function")
        self.assertEqual((said["round"], said["file"]), (1, f"out/app-{self.app}/debrief-round-1.md"))
        text = (self.home / said["file"]).read_text()
        for words in ("It went well", "A window function", "They liked the dashboard story.", "they will answer"):
            self.assertIn(words, text)
        row = self.row(self.app)
        self.assertEqual((row["stage"], row["next"]["what"], row["last"]["talk"]["went"], row["last"]["note"]), ("interview", "follow_up", "well", "Good talk. They liked the dashboard story."))
        self.assertEqual(self.now()["number"], 2)

    def test_the_day_they_promised_is_the_day_to_ask(self):
        self.went("mixed", "wait", when=ahead(days=3))
        self.assertEqual(self.row(self.app)["next"], {"what": "follow_up", "at": ahead(days=3)})

    def test_another_round_a_test_an_offer_and_a_no(self):
        for after, when, stage, what in (("round", ahead(days=4), "interview", "interview"), ("test", ahead(days=2), "assessment", "assessment"), ("offer", ahead(days=6), "offer", "offer"), ("no", None, "rejected", None)):
            said = self.went("well", after, when=when)
            row = self.row(self.app)
            self.assertEqual((row["stage"], row["next"] and row["next"]["what"]), (stage, what))
            with self.conn:
                rounds.take_back(self.home, applications.undo(self.conn, said["event"]))
            self.assertEqual((self.row(self.app)["next"]["what"], self.now()["number"]), ("how_was_it", 1), after)
        self.assertEqual(len([*(self.home / "out" / f"app-{self.app}").glob("taken-back-*")]), 4, "no words are lost")

    def test_a_next_round_without_a_day_is_asked_about(self):
        self.went("well", "round")
        self.assertEqual(self.row(self.app)["next"]["what"], "follow_up")

    def test_only_known_words(self):
        with self.assertRaises(UsageError):
            self.went("great", "wait")


class EveningTests(RoundCase):
    def test_an_interview_tomorrow_without_a_brief_wakes_the_bot_once_it_is_missing(self):
        self.record(self.app, "interview", when=ahead(hours=18))
        with mock.patch.object(cmd_due, "run_wake") as wake:
            args = mock.Mock(home=str(self.home), briefs=True, wake=True)
            self.assertEqual(cmd_due.cmd_due(args)["count"], 1)
            self.assertIn(f"application {self.app}, Data Analyst at Acme", wake.call_args[0][0])
            self.write("prep-round-1.md")
            self.assertEqual(json.loads(json.dumps(cmd_due.cmd_due(args)))["count"], 0)
            self.assertEqual(wake.call_count, 1)

    def test_one_next_week_can_wait(self):
        self.record(self.app, "interview", when=ahead(days=6))
        self.assertEqual(cmd_due.briefs(self.home, NOW), [])
