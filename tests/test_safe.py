"""The person's safe: what the bot may ask of their Google account, what it is shown, and how an approved mail goes out.
No program is ever started here: `subprocess.run` and the approval service are always stood in for."""

import base64
import email
import json
import tempfile
import time
import unittest
from email import policy
from pathlib import Path
from unittest import mock

from jh import mailcodes
from jh.shared import UsageError
from kabootar import mailbox, safe


def encoded(text):
    return base64.urlsafe_b64encode(text.encode()).decode()


def message(subject, text, sender="jobs@acme.test", **more):
    return {"id": "18c0ffee18c0ffee", "threadId": "18c0ffee18c0ffee", "labelIds": ["INBOX"], "snippet": text[:80],
            "payload": {"mimeType": "text/plain", "headers": [{"name": "From", "value": sender}, {"name": "Subject", "value": subject}], "body": {"data": encoded(text)}}, **more}


class Google:
    """Stands in for gws: remembers what it was asked."""

    def __init__(self, *answers):
        self.answers, self.asked, self.mail = list(answers), [], None

    def __call__(self, argv, **more):
        self.asked.append(argv[1:])
        if "--upload" in argv:
            self.mail = email.message_from_bytes((Path(more["cwd"]) / argv[argv.index("--upload") + 1]).read_bytes(), policy=policy.default)
        answer = self.answers.pop(0)
        return mock.Mock(returncode=0, stdout=answer if isinstance(answer, str) else json.dumps(answer), stderr="")


class LookTests(unittest.TestCase):
    def google(self, *answers):
        google = Google(*answers)
        patch = mock.patch.object(mailbox.subprocess, "run", google)
        patch.start()
        self.addCleanup(patch.stop)
        return google

    def test_nothing_that_sends_or_changes_is_run(self):
        google = self.google()
        for argv in (["gmail", "+send", "--to", "a@b.c"], ["gmail", "+reply", "--message-id", "1", "--draft"], ["gmail", "users", "messages", "send"], ["gmail", "users", "drafts", "create"], ["gmail", "users", "messages", "modify"],
                     ["gmail", "users", "settings", "filters", "create"], ["calendar", "+insert", "--summary", "x", "--attendee", "a@b.c"], ["calendar", "+insert", "--attendee=a@b.c"], ["calendar", "events", "insert"],
                     ["drive", "files", "create"], ["drive", "permissions", "create"], ["auth", "login"], ["auth", "export"], ["gmail", "users", "messages", "list", "--upload", "/etc/passwd"], ["gmail", "+read", "--id"], []):
            with self.assertRaises(UsageError, msg=argv):
                mailbox.look(argv)
        self.assertEqual(google.asked, [])

    def test_reading_and_their_own_calendar_go_through(self):
        google = self.google("hello", "ok")
        self.assertEqual(mailbox.look(["gmail", "+triage", "--query=newer_than:1d", "--max", "5"])["out"].strip(), "hello")
        self.assertEqual(mailbox.look(["calendar", "+insert", "--summary", "Interview", "--start", "a", "--end", "b"])["code"], 0)
        self.assertEqual(google.asked[0], ["gmail", "+triage", "--query", "newer_than:1d", "--max", "5"])

    def test_codes_links_and_resets_are_not_shown_and_everything_else_is(self):
        for subject, text in (("Your 6-digit verification code from micro1", "Your code is 482913"), ("Hello", "Use 482913 as your one-time password."), ("Reset your password", "Click https://acme.test/x/abcdefghijklmnopqrstuvwx"),
                              ("Verify your candidate account", "Go to https://acme.test/activate/abcdefghijklmnopqrstuvwx"), ("Your single-use code", "7712")):
            self.google(message(subject, text))
            seen = mailbox.look(["gmail", "users", "messages", "get", "--params", "{}"])["out"]
            shown = json.loads(seen)["payload"]["body"]["data"]
            self.assertEqual(base64.urlsafe_b64decode(shown).decode(), mailcodes.HIDDEN, subject)
            for secret in ("482913", "7712", "abcdefghij"):
                self.assertNotIn(secret, seen)
        plain = message("Interview on Tuesday", "Shall we talk on 5 January at 1530? Salary 4500000. Join: https://meet.example/abc-defg-hij")
        self.google(plain)
        self.assertEqual(json.loads(mailbox.look(["gmail", "users", "messages", "get", "--params", "{}"])["out"]), plain)

    def test_a_long_mail_loses_only_its_code(self):
        text = "We loved your application. " * 80 + "Your access code: 482913. See you on Tuesday."
        self.google(message("Your test", text))
        shown = base64.urlsafe_b64decode(json.loads(mailbox.look(["gmail", "users", "messages", "get", "--params", "{}"])["out"])["payload"]["body"]["data"]).decode()
        self.assertIn("Your access code: [code hidden]. See you on Tuesday.", shown)

    def test_no_shape_of_the_answer_hides_a_code_from_the_check(self):
        google = self.google("{}")
        mailbox.look(["gmail", "users", "messages", "get", "--params", "{}", "--format", "yaml"])
        self.assertEqual(google.asked[0][-2:], ["--format", "json"])
        with self.assertRaises(UsageError):
            mailbox.look(["gmail", "users", "messages", "get", "--params", '{"format": "RAW"}'])

    def test_only_papers_of_a_working_life_leave_the_drive(self):
        self.google({"name": "Tax return 2025.pdf"})
        with self.assertRaises(UsageError):
            mailbox.look(["drive", "files", "download", "--params", '{"fileId": "1"}', "--output", "x"])

    def test_a_code_for_a_job_site_and_never_for_a_bank_or_google(self):
        told = []
        with mock.patch.object(mailbox.cmd_mail, "find_code", lambda *asked: {"code": "1"}):
            for site in ("accounts.google.com", "github.com", "netbanking.hdfcbank.com", "login.microsoftonline.com", "incometax.gov.in", "uidai.gov.in"):
                with self.assertRaises(UsageError, msg=site):
                    mailbox.code(site, 10, 0, told.append)
            self.assertEqual(mailbox.code("acme.wd5.myworkdayjobs.com", 10, 0, told.append)["code"], "1")
            self.assertEqual(told, [])
            mailbox.code("careers.unheard-of.example", 10, 0, told.append)
        self.assertEqual(told, ["careers.unheard-of.example"])


class SendTests(unittest.TestCase):
    CARD = {"to": "ada@acme.test", "subject": "Hello"}

    def carry(self, google, target="email:ada@acme.test", words="Hi Ada", **more):
        with mock.patch.object(mailbox.subprocess, "run", google), mock.patch.object(safe.remote, "call", lambda op, **fields: {"body": words}):
            return safe.carry_out({"id": 7, "how": "mail", "card": self.CARD, "target": target, "body": "an older text", **more})

    def test_the_approved_words_and_files_go_to_the_approved_address(self):
        google = Google({"id": "1"}, {"labelIds": ["SENT"], "internalDate": str(int(time.time() * 1000))})
        said = self.carry(google, files=[{"name": "cv.pdf", "content": base64.b64encode(b"%PDF").decode()}])
        self.assertIn("in your Sent folder", said["sent"])
        self.assertEqual((google.mail["To"], google.mail["Subject"], google.mail.get_body().get_content().strip()), ("ada@acme.test", "Hello", "Hi Ada"))
        self.assertEqual([(part.get_filename(), part.get_content()) for part in google.mail.iter_attachments()], [("cv.pdf", b"%PDF")])

    def test_an_answer_stays_in_its_thread(self):
        google = Google({"messages": [{"payload": {"headers": [{"name": "Message-ID", "value": "<a@b>"}, {"name": "Subject", "value": "Your interview"}]}}]}, {"id": "1"}, {"labelIds": ["SENT"], "internalDate": "0"})
        self.carry(google, target="thread:18c0ffee18c0ffee")
        self.assertEqual((google.mail["In-Reply-To"], google.mail["Subject"]), ("<a@b>", "Re: Your interview"))
        self.assertIn('{"threadId": "18c0ffee18c0ffee"}', google.asked[1])

    def test_it_stays_here_when_they_answered_themselves(self):
        google = Google({"messages": [{"labelIds": ["SENT"], "internalDate": str(int(time.time() * 1000)), "payload": {"headers": []}}]})
        self.assertIn("yourself", self.carry(google, target="thread:18c0ffee18c0ffee", asked="2026-01-01T00:00:00Z")["problem"])

    def test_no_yes_no_mail(self):
        google = Google()
        with mock.patch.object(mailbox.subprocess, "run", google), mock.patch.object(safe.remote, "call", mock.Mock(side_effect=safe.remote.GateError("no yes"))):
            self.assertEqual(safe.carry_out({"id": 7, "how": "mail", "card": self.CARD, "target": "", "body": "x"}), {"problem": "no yes"})
        self.assertEqual(google.asked, [])


class DoorTests(unittest.TestCase):
    def test_the_bot_is_answered_only_what_is_meant_for_it(self):
        door = object.__new__(safe.Answer)
        door.request, door.server = None, mock.Mock(friends=("kabootar", "asha"))
        for caller, open_ in (("kabootar", {*safe.ROUTES, "backup", "watch"}), ("asha", {"gws", "code", "print", "backup"}), ("somebody", set())):
            with mock.patch.object(safe, "peer_user", lambda link, caller=caller: caller):
                self.assertEqual({name for name in (*safe.ROUTES, "backup", "watch") if door.may(name)}, open_)

    def test_a_browser_that_does_not_answer_counts_as_stopped(self):
        with mock.patch.object(safe, "driving", lambda: None):
            self.assertTrue(safe.held())

    def test_old_backups_go_only_when_they_are_old(self):
        day = lambda ago: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - ago * 86400))  # noqa: E731
        files = [{"id": str(n), "name": f"b{n}", "createdTime": day(ago)} for n, ago in enumerate((*[0] * 20, 90))]
        google = Google({"files": [{"id": "f"}]}, {"id": "new"}, {"files": files}, {})
        with tempfile.NamedTemporaryFile(suffix=".gz") as file, mock.patch.object(mailbox.subprocess, "run", google):
            self.assertEqual(mailbox.keep_copy(Path(file.name), "jobhuntai-2026-12-31.tar.gz")["dropped"], ["b20"])
            with self.assertRaises(UsageError):
                mailbox.keep_copy(Path(file.name), "../x")


if __name__ == "__main__":
    unittest.main()
