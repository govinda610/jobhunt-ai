"""Tests for where each application stands (jh/applications.py), the `jh app` commands on it, and what plain mails change by
themselves (jh/mailstatus.py)."""

import json
import tempfile
import unittest
from argparse import Namespace
from datetime import timedelta
from pathlib import Path
from unittest import mock

from jh import act, applications, cli, cmd_mail, db, mailstatus
from jh import jobs_store as store
from jh.shared import UsageError
from jh.timeutil import iso, parse, utc_now
from tests.test_mail import MailCase, mail

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SENT_PAGE = next(FIXTURES.rglob("linkedin-application.html")).read_text()


NOW = utc_now()  # one clock for a whole run: a second that passes in the middle of a test changes nothing


def ago(**how):
    return iso(NOW - timedelta(**how))


class AppCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        cli.cmd_init(Namespace(home=str(self.home)))
        self.conn = db.connect(self.home / db.DB_FILENAME)
        self.addCleanup(self.conn.close)

    def add(self, title="Data Analyst", company="Acme", **how):
        with self.conn:
            return applications.add(self.conn, company, title, **{"source": "person", "by": "person", **how})

    def record(self, app, stage, **how):
        with self.conn:
            return applications.record(self.conn, app, stage, **{"source": "agent", **how})

    def row(self, app):
        return next((row for row in applications.overview(self.conn) if row["id"] == app), None)

    def stage(self, app):
        return self.row(app)["stage"]


class StageTests(AppCase):
    def test_an_application_made_elsewhere_is_there_with_its_day_and_its_sender(self):
        app = self.add(at=ago(days=4))["id"]
        row = self.row(app)
        self.assertEqual((row["title"], row["company"], row["stage"], row["by"], row["sentAt"]), ("Data Analyst", "Acme", "applied", "person", ago(days=4)))
        self.assertEqual((row["last"]["stage"], row["last"]["from"]), ("applied", "person"))
        self.assertEqual(self.conn.execute("SELECT status FROM jobs").fetchone()[0], "applied")

    def test_the_same_application_twice_is_one_and_uses_the_job_that_was_found(self):
        with self.conn:
            job, _ = store.upsert_job(self.conn, "https://jobs.example.com/1", title="Data  analyst", company="Acme Pvt Ltd")
        first, second = self.add(), self.add(url="https://acme.example/apply?utm_source=x")
        self.assertEqual((first["job"], first["id"], second["id"], second["created"]), (job, second["id"], first["id"], False))
        other = self.add("Data Engineer")
        self.assertNotEqual(other["id"], first["id"])

    def test_each_change_keeps_its_day_and_where_it_is_known_from(self):
        app = self.add(at=ago(days=9))["id"]
        self.record(app, "interview", source="mail", at=ago(days=1), when="2027-03-04T10:30:00Z", note="round 1", mail={"id": "m1", "thread": "t1", "subject": "Interview", "from": "hr@acme.test"})
        row = self.row(app)
        self.assertEqual((row["stage"], row["last"]["from"], row["last"]["at"], row["last"]["note"]), ("interview", "mail", ago(days=1), "round 1"))
        self.assertEqual(row["next"], {"what": "interview", "at": "2027-03-04T10:30:00Z"})
        self.assertEqual((row["answeredAt"], row["interviewedAt"], bool(row["undo"])), (ago(days=1), ago(days=1), True))
        self.assertEqual(self.conn.execute("SELECT summary FROM events ORDER BY id DESC").fetchone()[0], "applied -> interview: round 1")

    def test_a_date_goes_where_the_stage_keeps_it(self):
        app = self.add()["id"]
        for stage, column in (("assessment", "assessment_due"), ("offer", "offer_expires"), ("screening", "interview_at")):
            self.record(app, stage, when="2027-03-04T00:00:00Z")
            self.assertEqual(self.conn.execute(f"SELECT {column} FROM applications").fetchone()[0], "2027-03-04T00:00:00Z")
        with self.assertRaises(UsageError):
            self.record(app, "rejected", when="2027-03-04T00:00:00Z")

    def test_being_seen_never_pushes_an_application_back(self):
        app = self.add()["id"]
        self.record(app, "seen", source="mail", at=ago(hours=2))
        self.assertEqual((self.stage(app), self.row(app)["seenAt"]), ("seen", ago(hours=2)))
        self.record(app, "interview")
        self.record(app, "applied", source="mail")
        self.record(app, "seen", source="mail")
        self.assertEqual(self.stage(app), "interview")
        self.record(app, "ghosted")
        self.record(app, "seen", source="mail")
        self.assertEqual(self.stage(app), "seen")

    def test_one_mail_counts_once(self):
        app = self.add()["id"]
        first = self.record(app, "screening", source="mail", mail={"id": "m1"})
        self.assertEqual(self.record(app, "screening", source="mail", mail={"id": "m1"})["event"], first["event"])

    def test_undo_puts_everything_back_and_the_same_mail_does_not_come_again(self):
        app = self.add()["id"]
        before = dict(self.conn.execute("SELECT * FROM applications").fetchone())
        wrong = self.record(app, "rejected", source="mail", mail={"id": "m1"})["event"]
        with self.conn:
            applications.undo(self.conn, wrong)
        self.assertEqual({**dict(self.conn.execute("SELECT * FROM applications").fetchone()), "updated_at": ""}, {**before, "updated_at": ""})
        self.assertIsNone(self.row(app)["answeredAt"])
        with self.assertRaises(act.Refused):
            self.record(app, "assessment", source="mail", mail={"id": "m1"})

    def test_only_the_last_change_can_be_undone(self):
        app = self.add()["id"]
        first = self.record(app, "screening")["event"]
        self.record(app, "interview")
        with self.assertRaises(act.Refused):
            applications.undo(self.conn, first)

    def test_undoing_a_find_takes_the_application_away_again(self):
        made = self.add(source="mail", mail={"id": "m1"})
        with self.conn:
            applications.undo(self.conn, made["event"])
        self.assertEqual(applications.overview(self.conn), [])
        self.assertEqual(self.conn.execute("SELECT status FROM jobs").fetchone()[0], "archived")
        self.assertIsNone(self.row(self.add("Tester")["id"])["last"].get("mail"))  # the next one starts clean

    def test_an_older_mail_does_not_overrule_the_person(self):
        app = self.add(at=ago(days=9))["id"]
        self.record(app, "withdrawn", source="person")
        with self.assertRaises(act.Refused):
            self.record(app, "interview", source="mail", at=ago(days=1), mail={"id": "m1"})
        self.record(app, "offer", source="mail", at=iso(utc_now() + timedelta(minutes=1)), mail={"id": "m2"})
        self.assertEqual(self.stage(app), "offer")

    def test_silence_is_suggested_then_past_and_a_date_to_come_is_not_silence(self):
        fresh, quiet, dead, talking = (self.add(title, at=ago(days=days))["id"] for title, days in (("A", 5), ("B", 25), ("C", 90), ("D", 30)))
        self.assertEqual([self.row(app)["quiet"] for app in (fresh, quiet, dead)], [None, "quiet", "past"])
        self.record(talking, "interview", at=ago(days=20), when=iso(utc_now() + timedelta(days=3)))
        self.assertIsNone(self.row(talking)["quiet"])
        self.record(talking, "interview", at=ago(days=19), when=ago(days=16))
        self.assertEqual((self.row(talking)["quiet"], self.row(talking)["next"]["what"]), ("quiet", "how_was_it"))
        self.record(quiet, "rejected")
        self.assertIsNone(self.row(quiet)["quiet"])

    def test_an_interview_called_off_leaves_no_time_behind(self):
        app = self.add()["id"]
        self.record(app, "interview", when="2027-03-04T10:30:00Z")
        self.record(app, "screening")
        self.assertIsNone(self.row(app)["next"])

    def test_a_day_without_an_hour_lasts_until_its_end(self):
        app = self.add()["id"]
        self.record(app, "interview", when=iso(utc_now())[:10] + "T00:00:00Z")
        self.assertEqual(self.row(app)["next"]["what"], "interview")

    def test_an_application_that_went_out_is_applied_at_once(self):
        with self.conn:
            job, _ = store.upsert_job(self.conn, "https://jobs.example.com/1", title="Data Analyst", company="Acme")
            event = act.propose_event(self.conn, {"modes": {}, "caps": {}, "never_auto": [], "approval_ttl_hours": 48}, "apply", f"job:{job}", "Apply", None, utc_now())["id"]
            self.conn.execute("UPDATE events SET state = 'approved', started_at = 'x' WHERE id = ?", (event,))
            act.done(self.conn, event)
        row = applications.overview(self.conn)[0]
        self.assertEqual((row["job"], row["stage"], row["by"], row["last"]["from"]), (job, "applied", "agent", "agent"))
        self.assertIsNotNone(row["sentAt"])

    def test_closing_leaves_nothing_due(self):
        app = self.add()["id"]
        self.record(app, "assessment", when=iso(utc_now() + timedelta(hours=5)))
        self.record(app, "rejected")
        self.assertIsNone(self.row(app)["next"])
        self.assertEqual(self.conn.execute("SELECT assessment_due, next_action_at FROM applications").fetchone()[:], (None, None))

    def test_a_note_is_kept_and_can_go_again(self):
        app = self.add()["id"]
        with self.conn:
            note = applications.note(self.conn, app, "Spoke to Farah")["event"]
        self.assertEqual([item["note"] for item in applications.history(self.conn, app) if item["kind"] == "app_note"], ["Spoke to Farah"])
        self.record(app, "screening")
        with self.conn:
            applications.undo(self.conn, note)
        self.assertEqual([item["kind"] for item in applications.history(self.conn, app)], ["app_stage", "app_stage"])


class MigrationTests(unittest.TestCase):
    def test_what_was_there_keeps_its_day_and_an_import_was_sent_by_the_person(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(db, "MIGRATIONS", db.MIGRATIONS[:9]):
            conn = db.connect(Path(folder) / "jh.db")
            db.migrate(conn)
            with conn:
                for n, source in ((1, "linkedin-history"), (2, "naukri"), (3, "naukri")):
                    conn.execute("INSERT INTO jobs (id, title, first_seen, last_seen, sources) VALUES (?, 'A', 'x', 'x', ?)", (n, source))
                    conn.execute("INSERT INTO applications (id, job_id, stage, created_at, updated_at) VALUES (?, ?, ?, ?, 'x')", (n, n, "preparing" if n == 3 else "rejected", f"2025-01-0{n}T00:00:00Z"))
                conn.execute("INSERT INTO events (created_at, direction, kind, target, state, summary) VALUES ('2025-02-02T00:00:00Z', 'in', 'app_stage', 'app:2', 'logged', 'preparing -> applied: portal')")
            mock.patch.stopall()
            with mock.patch.object(db, "MIGRATIONS", ALL):
                db.migrate(conn)
            rows = conn.execute("SELECT applied_at, sent_by FROM applications ORDER BY id").fetchall()
            self.assertEqual([tuple(row) for row in rows], [("2025-01-01T00:00:00Z", "person"), ("2025-02-02T00:00:00Z", "agent"), (None, None)])
            conn.close()


ALL = db.MIGRATIONS


class CommandTests(AppCase):
    def run_jh(self, *words):
        args = cli.build_parser().parse_args([*words, "--home", str(self.home)])
        return args.handler(args)

    def test_a_mail_about_an_application_jh_does_not_know_makes_it(self):
        with mock.patch.object(cmd_mail, "read", return_value={"id": "m9", "thread": "t9", "at": parse(ago(days=2)).timestamp() * 1000, "from": "hr@acme.test", "subject": "Your interview"}):
            made = self.run_jh("app", "add", "--company", "Acme", "--title", "Data Analyst", "--stage", "interview", "--when", "2027-03-04T10:30+05:30", "--mail", "m9")
        row = self.row(made["id"])
        self.assertEqual((row["stage"], row["by"], row["next"]["at"], row["last"]["from"], row["last"]["at"]), ("interview", "person", "2027-03-04T05:00:00Z", "mail", ago(days=2)))
        self.assertEqual(row["last"]["mail"], {"id": "m9", "thread": "t9", "subject": "Your interview", "from": "hr@acme.test"})
        self.assertEqual([app["company"] for app in self.run_jh("app", "list", "--company", "acme")["applications"]], ["Acme"])
        self.run_jh("app", "undo", str(row["undo"]))
        self.assertEqual(self.run_jh("app", "list")["applications"], [])

    def test_the_bot_says_seen_on_a_portal_and_puts_names_right(self):
        app = str(self.add("Job on acme.example", None, url="https://acme.example/7")["id"])
        self.run_jh("app", "stage", app, "seen", "--from", "portal")
        self.run_jh("app", "set", app, "title=Data Analyst", "company=Acme")
        row = self.row(int(app))
        self.assertEqual((row["stage"], row["last"]["from"], row["title"], row["company"]), ("seen", "portal", "Data Analyst", "Acme"))

    def test_a_when_that_is_no_time_is_refused(self):
        app = str(self.add()["id"])
        with self.assertRaises(UsageError):
            self.run_jh("app", "stage", app, "interview", "--when", "next Tuesday")

    def test_an_interview_in_the_next_two_days_is_due_and_a_closed_one_is_not(self):
        app, other = self.add()["id"], self.add("Tester")["id"]
        self.record(app, "interview", when=iso(utc_now() + timedelta(hours=20)))
        self.record(other, "interview", when=iso(utc_now() + timedelta(hours=20)))
        self.record(other, "withdrawn")
        self.assertEqual([row["application_id"] for row in self.run_jh("due")["interviews"]], [app])


def linkedin(subject, page=SENT_PAGE, **how):
    return mail("jobs-noreply@linkedin.com", subject, page, signer="linkedin.com", **how)


class PlainMailTests(MailCase):
    setUp = AppCase.setUp
    add, row, stage, record = AppCase.add, AppCase.row, AppCase.stage, AppCase.record

    def look(self, *mails, **how):
        self.gmail(*mails)
        with mock.patch.object(cmd_mail, "send_wake") as self.wake:
            return cmd_mail.cmd_mail(Namespace(**{"home": str(self.home), "days": 2, "wake": True, "again": False, **how}))

    def overview(self):
        return {(row["company"], row["title"]): row["stage"] for row in applications.overview(self.conn)}

    def test_linkedin_says_it_was_sent_and_the_application_is_there(self):
        found = self.look(linkedin("Asha, your application was sent to Acme Robotics"))
        self.assertEqual(self.overview(), {("Acme Robotics", "Senior Robotics Engineer"): "applied"})
        self.assertEqual((len(found["recorded"]), found["about_work"]), (1, []))
        self.wake.assert_not_called()
        self.assertEqual(self.conn.execute("SELECT canonical_url FROM jobs").fetchone()[0], "https://www.linkedin.com/jobs/view/3000001")
        self.look(linkedin("Asha, your application was sent to Acme Robotics"), again=True)
        self.assertEqual(len(self.overview()), 1)

    def test_linkedin_says_it_was_viewed(self):
        self.add("Senior Robotics Engineer", "Acme Robotics", at=ago(days=3))
        self.add("Robot Cook", "Acme Robotics", at=ago(days=3))
        self.look(linkedin("Your application was viewed by Acme Robotics"))
        self.assertEqual(self.overview(), {("Acme Robotics", "Senior Robotics Engineer"): "seen", ("Acme Robotics", "Robot Cook"): "applied"})

    def test_the_thank_you_of_an_application_system(self):
        self.look(mail("no-reply@us.greenhouse-mail.io", "Thank you for applying to Globex", "<p>Hi Asha, thanks for applying for the Growth Analyst role at Globex. Our team will read it.</p>", name="Globex"),
                  mail("no-reply@hire.lever.co", "Thank you for your application to Initech", "<p>We have received your application for the position of QA Lead.</p>", name="Initech", signer="lever.co"),
                  mail("no-reply@ashbyhq.com", "Thanks for applying to Umbrella!", "<p>Thanks! We got your application to the Lab Analyst position.</p>", name="Umbrella Hiring Team"),
                  mail("hooli@myworkday.com", "Thank you for applying", "<p>Your application for the Ops Analyst position was received.</p>", name="Hooli Careers"),
                  mail("indeedapply@indeed.com", "Indeed Application: Store Analyst", "<p>Application submitted</p><p>The following items were sent to Monsoon Retail. Good luck!</p>", name="Indeed Apply"))
        self.assertEqual(self.overview(), {(company, title): "applied" for company, title in (("Globex", "Growth Analyst"), ("Initech", "QA Lead"), ("Umbrella", "Lab Analyst"), ("Hooli", "Ops Analyst"), ("Monsoon Retail", "Store Analyst"))})

    def test_a_thank_you_for_the_one_application_there_needs_no_title(self):
        app = self.add("Data Analyst", "Globex", at=ago(days=1))["id"]
        self.look(mail("no-reply@us.greenhouse-mail.io", "Thank you for applying to Globex", "<p>We got it.</p>", name="Globex"))
        self.assertEqual((self.stage(app), self.row(app)["last"]["from"], len(self.overview())), ("applied", "mail", 1))

    def test_anything_less_plain_goes_to_the_bot(self):
        self.add("Data Analyst", "Globex", at=ago(days=1))
        page = "<p>Thanks for applying for the Data Analyst role at Globex.</p>"
        for message in (
            mail("no-reply@us.greenhouse-mail.io", "Thank you for applying to Globex", f"{page}<p>Unfortunately we chose other candidates.</p>", name="Globex"),
            mail("no-reply@us.greenhouse-mail.io", "Thank you for applying to Globex", f"{page}<p>Please complete the assessment by Friday.</p>", name="Globex"),
            mail("no-reply@us.greenhouse-mail.io", "Thank you for applying to Globex", page, name="Globex", signer="evil.test"),
            mail("no-reply@us.greenhouse-mail.io", "Thank you for applying to Globex", page, name="Initech"),
            mail("no-reply@us.greenhouse-mail.io", "Thank you for applying to Vandelay", "<p>We got your application.</p>", name="Vandelay"),
            mail("hr@globex.test", "Thank you for your application", page, name="Globex"),
            linkedin("Your application to Data Analyst at Globex", "<p>Unfortunately, we will not be moving forward.</p>"),
        ):
            with self.subTest(message["payload"]["headers"][0]["value"], text=message["snippet"]):
                found = self.look(message, again=True)
                self.assertEqual((found["recorded"], len(found["about_work"])), ([], 1))
                self.wake.assert_called_once()
        self.assertEqual(self.overview(), {("Globex", "Data Analyst"): "applied"})

    def test_what_the_person_undid_stays_undone(self):
        self.look(linkedin("Asha, your application was sent to Acme Robotics"))
        with self.conn:
            applications.undo(self.conn, applications.overview(self.conn)[0]["undo"])
        found = self.look(linkedin("Asha, your application was sent to Acme Robotics"), again=True)
        self.assertEqual((self.overview(), found["about_work"]), ({}, []))

    def test_odd_mails_break_nothing(self):
        for page in ("", "<p>", '<a href="https://www.linkedin.com/comm/jobs/view/">x</a>'):
            read = {"id": "1", "thread": "1", "name": "", "from": "jobs-noreply@linkedin.com", "subject": "your application was sent to ", "html": page, "text": "", "checked": "", "at": 0}
            self.assertIsNone(mailstatus.plain_news(read))

    def test_the_words_of_a_mail_are_only_ever_words(self):
        self.look(linkedin("Asha, your application was sent to <b>Acme'; DROP TABLE jobs", SENT_PAGE))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], len(self.overview()))
        self.assertTrue(json.dumps(applications.overview(self.conn)))


if __name__ == "__main__":
    unittest.main()
