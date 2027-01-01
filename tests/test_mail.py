"""Tests for `jh code` and `jh mail`, with Gmail's answers made up."""

import base64
import json
import tempfile
import time
import unittest
from argparse import Namespace
from datetime import timedelta
from pathlib import Path
from unittest import mock

from jh import cmd_doctor, cmd_mail, mailalerts, sources
from jh.shared import UsageError, open_db
from jh.timeutil import iso, utc_now

SIGNED = "mx.google.com; dkim=pass header.i=@{0} header.s=x; dkim=pass header.i=@sendgrid.info; spf=pass"


def mail(sender, subject, page="", signer=None, age=30, extra=(), name="Someone"):
    headers = [{"name": "From", "value": f"{name} <{sender}>"}, {"name": "Subject", "value": subject},
               {"name": "Authentication-Results", "value": SIGNED.format(signer or sender.split("@")[1])}, *({"name": "Authentication-Results", "value": value} for value in extra)]
    return {"internalDate": str(int((time.time() - age) * 1000)), "snippet": subject, "payload": {"mimeType": "text/html", "headers": headers, "body": {"data": base64.urlsafe_b64encode(page.encode()).decode()}}}


class MailCase(unittest.TestCase):
    def gmail(self, *mails):
        self.asked = []

        def answer(*verbs, params):
            self.asked.append(params)
            return {"messages": [{"id": str(number)} for number in range(len(mails))]} if "list" in verbs else mails[int(params["id"])]
        patch = mock.patch.object(mailalerts, "gws_json", answer)
        patch.start()
        self.addCleanup(patch.stop)

    def code(self, site, minutes=10):
        return cmd_mail.cmd_code(Namespace(site=site, minutes=minutes, wait=0))


class CodeTests(MailCase):
    def test_the_code_from_the_subject_or_the_text(self):
        for site, message, wanted in (
            ("indeed", mail("login@indeed.com", "Sign in to Indeed with code: 482913"), "482913"),
            ("https://www.glassdoor.co.in/x", mail("login@indeed.com", "Sign in to Indeed with code: 482913"), "482913"),
            ("linkedin", mail("security-noreply@linkedin.com", "Your code", "<p>Enter the 6-digit code below to verify your identity.</p><b>771204</b>"), "771204"),
            ("novartis.wd3.myworkdayjobs.com", mail("novartis@otp.workday.com", "Verify", "<style>.a123456{}</style><p>Use 20264 as your code, valid until 2026</p>"), "20264"),
            ("talent500.co", mail("careers@talent500.co", "Talent500 - Email Verification Code", "<p>Your verification code is <b>AB12CD</b>. &copy; 2026</p>"), "AB12CD"),
            ("jobs.micro1.ai", mail("support@micro1.io", "Your 6-digit verification code from micro1", "<p>Your one-time verification code is: 552310</p>"), "552310"),
        ):
            with self.subTest(site=site):
                self.gmail(message)
                self.assertEqual(self.code(site)["code"], wanted)

    def test_the_link_only_on_the_site_itself(self):
        page = '<a href="https://evil.test/verify">Verify</a><a href="https://careers.acme.co.in/help">Help</a><a href="https://careers.acme.co.in/activate?a=1&amp;b=2">Go on</a>'
        self.gmail(mail("jobs@acme.co.in", "Confirm your address", page))
        self.assertEqual(self.code("careers.acme.co.in")["link"], "https://careers.acme.co.in/activate?a=1&b=2")

    def test_a_forged_old_or_password_reset_mail_is_never_used(self):
        for message in (mail("login@indeed.com", "Sign in with code: 482913", signer="evil.test"), mail("login@indeed.com", "Sign in with code: 482913", signer="evil.test", extra=[SIGNED.format("indeed.com")]),
                        mail("login@indeed.com.evil.test", "code: 482913"), mail("login@notindeed.com", "code: 482913"), mail("login@indeed.com", "code: 482913", age=3600), mail("login@indeed.com", "Reset your password, code: 482913")):
            self.gmail(message)
            with self.assertRaises(UsageError):
                self.code("indeed")


class NewMailTests(MailCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        with mock.patch.dict("os.environ", {"JH_HOME": str(self.home)}):
            from jh import cli
            cli.cmd_init(Namespace(home=str(self.home)))

    def look(self, wake=True):
        return cmd_mail.cmd_mail(Namespace(home=str(self.home), days=2, wake=wake, again=False))

    def test_each_mail_about_work_wakes_the_bot_once(self):
        self.gmail(mail("hr@acme.test", "Interview invite: Data Scientist"), mail("no@ats.test", "Reminder: Complete your Job application for Engineer"), mail("bank@x.test", "Scheduled maintenance"))
        with mock.patch.object(cmd_mail, "send_wake") as wake:
            self.assertEqual([item["id"] for item in self.look()["about_work"]], ["0", "1"])
            self.assertEqual(self.look()["read"], 0)
        wake.assert_called_once()
        self.assertNotIn("Interview", wake.call_args[0][0])  # a stranger's words don't go into an instruction

    def test_a_wake_that_failed_is_tried_again(self):
        self.gmail(mail("hr@acme.test", "Interview invite"))
        with mock.patch.object(cmd_mail, "send_wake", side_effect=UsageError("down")), self.assertRaises(UsageError):
            self.look()
        with mock.patch.object(cmd_mail, "send_wake") as wake:
            self.look()
        wake.assert_called_once()

    def wrote_to(self, conn, number, name, connected="yes", kind="first-degree", **request):
        conn.execute("INSERT INTO contacts (id, name, kind, connected, created_at, updated_at) VALUES (?, ?, ?, ?, 'x', 'x')", (number, name, kind, connected))
        if request:
            row = {"created_at": "2027-01-01T00:00:00Z", "direction": "out", "kind": "referral_ask", "target": f"contact:{number}", "state": "done", "done_at": iso(utc_now() - timedelta(days=2)), "card": json.dumps({"who": name, "contact": number}), **request}
            conn.execute(f"INSERT INTO events ({', '.join(row)}) VALUES ({', '.join('?' for _ in row)})", tuple(row.values()))

    def test_an_answer_on_linkedin_is_recorded_and_wakes_the_bot(self):
        with open_db(self.home) as conn:
            self.wrote_to(conn, 1, "Ravi Menon", connected="pending", kind="alumni", summary="Ask Ravi")
        self.gmail(mail("messaging-digest-noreply@linkedin.com", "Ravi just messaged you", "Sure, send me your resume", signer="linkedin.com", name="Ravi Menon via LinkedIn"))
        with mock.patch.object(cmd_mail, "send_wake") as wake:
            self.assertEqual([one["contact"] for one in self.look()["wrote"]], [1])
        wake.assert_called_once()
        self.assertIn("Ravi Menon (contact 1) wrote, to your referral ask", wake.call_args[0][0])
        self.assertNotIn("resume", wake.call_args[0][0])
        with open_db(self.home) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM events WHERE kind = 'reply' AND target = 'contact:1'").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT connected FROM contacts WHERE id = 1").fetchone()[0], "yes")

    def test_an_answer_is_recorded_once_and_what_came_before_our_message_is_none(self):
        with open_db(self.home) as conn:
            self.wrote_to(conn, 1, "Ravi Menon", summary="Ask Ravi")
        late = mail("messaging-digest-noreply@linkedin.com", "Ravi just messaged you", "Sure", signer="linkedin.com", name="Ravi Menon via LinkedIn")
        early = mail("messaging-digest-noreply@linkedin.com", "Ravi just messaged you", "Hi", signer="linkedin.com", name="Ravi Menon via LinkedIn", age=5 * 86400)
        self.gmail(late, early)
        for _ in range(2):
            found = cmd_mail.cmd_mail(Namespace(home=str(self.home), days=9, wake=False, again=True))
        self.assertEqual(sorted(one["to_request"] is None for one in found["wrote"]), [False, True])
        with open_db(self.home) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM events WHERE kind = 'reply'").fetchone()[0], 1)

    def test_a_friends_chat_wakes_nobody_and_a_forged_one_counts_for_nothing(self):
        with open_db(self.home) as conn:
            self.wrote_to(conn, 1, "Ravi Menon", summary="Ask Ravi")
            self.wrote_to(conn, 2, "Old Friend")
        self.gmail(mail("messaging-digest-noreply@linkedin.com", "Old just messaged you", "Happy new year!", signer="linkedin.com", name="Old Friend via LinkedIn"),
                   mail("messaging-digest-noreply@linkedin.com", "Ravi just messaged you", "Sure", signer="evil.test", name="Ravi Menon via LinkedIn"))
        with mock.patch.object(cmd_mail, "send_wake") as wake:
            self.assertEqual([one["contact"] for one in self.look()["wrote"]], [2])
        wake.assert_not_called()

    def test_an_answer_by_mail_from_an_address_we_wrote_to(self):
        with open_db(self.home) as conn:
            self.wrote_to(conn, 1, "Ravi Menon", summary="Mail Ravi", kind="alumni", card=json.dumps({"who": "Ravi Menon", "contact": 1, "to": "Ravi@acme.test"}))
        self.gmail(mail("ravi@acme.test", "Re: hello", "Happy to help"))
        with mock.patch.object(cmd_mail, "send_wake") as wake:
            self.look()
        self.assertIn("Ravi Menon", wake.call_args[0][0])

    def test_a_site_that_signed_the_browser_out_is_a_finding_and_an_unknown_one_is_not(self):
        status = {"linkedin": "ready", "naukri": "needs_login", "indeed": "unknown", "glassdoor": "ready"}
        with mock.patch.object(sources, "run_command", side_effect=lambda argv, limit: (0, json.dumps({"status": status[json.loads(argv[-1])["source"][7:]]}), "")), open_db(self.home) as conn:
            self.assertEqual(cmd_doctor.sign_ins(conn, utc_now(), self.home), [])
            status.update(linkedin="needs_login", glassdoor="unknown")
            self.assertEqual([item["id"] for item in cmd_doctor.sign_ins(conn, utc_now(), self.home)], ["signed-out-linkedin"])
            (self.home / "profile" / "profile.md").write_text("Stay out of: LinkedIn\n")
            self.assertEqual(cmd_doctor.sign_ins(conn, utc_now(), self.home), [])


if __name__ == "__main__":
    unittest.main()
