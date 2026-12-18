"""Tests for `jh alerts`: the job-alert parsers in jh/mailalerts.py, and the command end to end through a fake `gws`.

The fake serves `messages list` and `messages get` from synthetic mails (tests/fixtures/alerts), so no real Gmail, no
network. The scan test runs `jh alerts` as a script source and checks the jobs it stores."""

import base64
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from jh import mailalerts, timeutil, wsparse
from jh.shared import UsageError

REPO = Path(__file__).resolve().parent.parent
FIXTURES = REPO / "tests" / "fixtures" / "alerts"
JOB_FIELDS = ("board", "title", "company", "location", "experience", "comp", "url")

# (mail id, From header, subject, fixture file or None for a mail with no HTML part)
MAILS = [
    ("hirist-feed", "Hirist <info@jobfeed.hirist.com>", "Roles picked for you", "hirist-feed.html"),
    ("hirist-picks", "info@hirist.com", "Picks for you", "hirist-picks.html"),
    ("naukri-one", "Naukri <naukrialerts@naukri.com>", "Platform Engineer at Hooli Research", "naukri-one-job.html"),
    ("naukri-early", "toptier@naukri.com", "Early roles", "naukri-early.html"),
    ("naukri-marketing", "jobalert@naukri.com", "Recruiters are searching", "naukri-marketing.html"),
    ("linkedin", "LinkedIn <jobs-noreply@linkedin.com>", "Application update", "linkedin-application.html"),
    ("indeed", "donotreply@match.indeed.com", "Data Scientist @ Umbrella Data", "indeed-match.html"),
    ("foundit", "jobmessenger@monsterindia.com", "Picks this week", "foundit-list.html"),
    ("unknown", "Digest <digest@example.org>", "Weekly digest", "unknown-sender.html"),
    ("text-only", "info@hirist.com", "Plain text mail", None),
    ("linkedin-alert", "LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>", "Job alert", "linkedin-alert.html"),
    ("linkedin-inmail", "Synthetic Person <inmail-hit-reply@linkedin.com>", "Opportunity", "linkedin-inmail.html"),
    ("naukri-recruiter", "Hiring Desk <c3ludGhldGljQG5hdWtyaS5jb20=@naukri.com>", "Job | Computer Vision",
     "naukri-recruiter.html"),
]
JOBS_IN_ALL_MAILS = 16
MESSAGES = len(MAILS)

FAKE_GWS = """import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_GWS_LOG"], "a") as log:
    log.write(json.dumps(args) + "\\n")
if os.environ.get("FAKE_GWS_QUOTA_FAILS"):
    counter = os.environ["FAKE_GWS_QUOTA_FAILS"]
    left = int(open(counter).read())
    if left > 0:
        open(counter, "w").write(str(left - 1))
        print("error[api]: Quota exceeded for quota metric 'Total Query Cost' and limit 'Units per minute per user'")
        sys.exit(1)
if os.environ.get("FAKE_GWS_FAIL"):
    print("gws: auth expired", file=sys.stderr)
    sys.exit(3)
mailbox = json.load(open(os.environ["FAKE_GWS_MAILBOX"]))
print("Using keyring backend: keyring")
if "list" in args:
    # Two messages per page, as Gmail pages a long listing with nextPageToken.
    params = json.loads(args[args.index("--params") + 1])
    start = int(params.get("pageToken", 0))
    page = {"messages": [{"id": mail["id"], "threadId": mail["id"]} for mail in mailbox[start:start + 2]]}
    if start + 2 < len(mailbox):
        page["nextPageToken"] = str(start + 2)
    print(json.dumps(page))
else:
    params = json.loads(args[args.index("--params") + 1])
    mail = next(mail for mail in mailbox if mail["id"] == params["id"])
    print(json.dumps(mail["message"]))
"""


def load(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def encoded(text):
    """base64url without padding, as the Gmail API returns body data."""
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


def gmail_message(mail_id, sender, subject, html):
    parts = [{"mimeType": "text/plain", "body": {"data": encoded("Plain text version")}}]
    if html is not None:
        parts.append({"mimeType": "text/html", "body": {"data": encoded(html)}})
    payload = {
        "mimeType": "multipart/alternative",
        "headers": [{"name": "From", "value": sender}, {"name": "Subject", "value": subject}],
        "parts": parts,
    }
    return {"id": mail_id, "payload": payload}


def job(board, title, company, location, experience, comp, url):
    return {"board": board, "title": title, "company": company, "location": location,
            "experience": experience, "comp": comp, "url": url}


def fake_gmail(root):
    """Write the fake gws and the mailbox under `root`. Returns the environment that points jh at them, and the log
    where the fake records every call."""
    fake = root / "fake_gws.py"
    fake.write_text(FAKE_GWS)
    mailbox = [{"id": mail_id, "message": gmail_message(mail_id, sender, subject, load(name) if name else None)}
               for mail_id, sender, subject, name in MAILS]
    (root / "mailbox.json").write_text(json.dumps(mailbox))
    log = root / "gws.log"
    env = {"JH_GWS": f"{sys.executable} {fake}", "JH_GMAIL_READS_PER_SECOND": "1000", "FAKE_GWS_MAILBOX": str(root / "mailbox.json"),
           "FAKE_GWS_LOG": str(log)}
    return env, log


def run_jh(*args, home=None, env=None):
    """Run the jh CLI as a subprocess. Every JH_* variable from the shell is dropped, so only `env` sets them."""
    base = {key: value for key, value in os.environ.items() if not key.startswith("JH_")}
    if home is not None:
        base["JH_HOME"] = str(home)
    base.update(env or {})
    return subprocess.run([sys.executable, "-m", "jh.cli", *args], cwd=REPO, env=base,
                          capture_output=True, text=True)


class ParserTests(unittest.TestCase):
    def test_hirist_jobfeed_cards_give_the_real_job_urls_once_each(self):
        jobs = mailalerts.parse("info@jobfeed.hirist.com", "Jobs", load("hirist-feed.html"))
        self.assertEqual(jobs, [
            job("hirist", "Machine Learning Engineer", "Acme Robotics", "Bengaluru/Pune", "4-9 Yrs", "",
                "https://www.hirist.com/j/machine-learning-engineer-acme-robotics-1000001"),
            job("hirist", "Data Scientist", "Globex Analytics", "Noida", "2-4 Yrs", "",
                "https://www.hirist.com/j/data-scientist-globex-analytics-1000002"),
        ])

    def test_hirist_picks_read_company_title_experience_and_location_from_the_line(self):
        jobs = mailalerts.parse("info@hirist.com", "Top picks", load("hirist-picks.html"))
        self.assertEqual(jobs, [
            job("hirist", "Senior Data Engineer - Platform", "Umbrella Data", "Bangalore", "6-9 yrs", "",
                "https://www.hirist.com/j/senior-data-engineer-umbrella-data-1000003"),
            job("hirist", "Research Scientist", "Stark Systems", "Hyderabad", "6-10 yrs", "",
                "https://www.hirist.com/j/research-scientist-stark-systems-1000004"),
        ])

    def test_naukri_one_job_mail_uses_the_job_id_in_the_redirect(self):
        jobs = mailalerts.parse("naukrialerts@naukri.com", "New job", load("naukri-one-job.html"))
        self.assertEqual(jobs, [
            job("naukri", "Platform Engineer", "Hooli Research", "Remote - Bengaluru", "3-6 Yrs", "",
                "https://www.naukri.com/job-listings-7654321"),
        ])

    def test_naukri_early_access_mail_uses_the_quoted_descriptor_as_company(self):
        jobs = mailalerts.parse("toptier@naukri.com", "Early access", load("naukri-early.html"))
        self.assertEqual(jobs, [
            job("naukri", "Forecasting Lead", "Quartz Software Works", "Hyderabad, Pune", "",
                "₹29-38 Lacs P.A.", "https://www.naukri.com/job-listings-7654322"),
            job("naukri", "Vision Systems Architect", "Global B2B tools", "Hyderabad, Bengaluru", "",
                "₹33-37 Lacs P.A.", "https://www.naukri.com/job-listings-7654323"),
        ])

    def test_naukri_marketing_mail_gives_no_jobs(self):
        self.assertEqual(mailalerts.parse("jobalert@naukri.com", "Recruiters", load("naukri-marketing.html")), [])

    def test_indeed_match_takes_title_and_company_from_the_subject(self):
        jobs = mailalerts.parse("donotreply@match.indeed.com", "Data Scientist @ Umbrella Data", load("indeed-match.html"))
        self.assertEqual(jobs, [
            job("indeed", "Data Scientist", "Umbrella Data", "Bengaluru, Karnataka", "", "",
                "https://cts.indeed.com/v3/synthetic/abc123"),
        ])

    def test_linkedin_application_mail_gives_only_the_similar_jobs(self):
        jobs = mailalerts.parse("jobs-noreply@linkedin.com", "Application", load("linkedin-application.html"))
        self.assertEqual(jobs, [
            job("linkedin", "Senior NLP Scientist", "Globex Analytics", "Pune (Hybrid)", "", "",
                "https://www.linkedin.com/jobs/view/3000002/"),
            job("linkedin", "Analytics Lead", "Initech Labs", "Mumbai", "", "",
                "https://www.linkedin.com/jobs/view/3000003/"),
        ])

    def test_foundit_blocks_keep_the_apply_link_as_the_url(self):
        jobs = mailalerts.parse("jobmessenger@monsterindia.com", "Picks", load("foundit-list.html"))
        self.assertEqual(jobs, [
            job("foundit", "Senior Analyst", "Initech Labs", "Gurugram", "", "",
                "https://www.foundit.in/rio/autoLogin/seeker/abc123?ck=apply1"),
            job("foundit", "Machine Learning Engineer II", "Hooli Research", "Hyderabad", "", "",
                "https://www.foundit.in/rio/autoLogin/seeker/def456?ck=apply2"),
            job("foundit", "NLP Engineer", "Acme Robotics", "Remote", "", "",
                "https://www.foundit.in/rio/autoLogin/seeker/ghi789?ck=apply3"),
        ])

    def test_unknown_sender_gives_no_jobs_even_with_a_job_list(self):
        self.assertEqual(mailalerts.parse("digest@example.org", "Digest", load("unknown-sender.html")), [])

    def test_odd_html_never_raises_and_gives_no_jobs(self):
        senders = ["info@hirist.com", "naukrialerts@naukri.com", "donotreply@match.indeed.com",
                   "jobs-noreply@linkedin.com", "jobmessenger@monsterindia.com"]
        bodies = ["", "<<<<", "<a href='https://postoffice.hirist.com/CL0/'>x", "<table><tr><td>Apply now</td></tr>",
                  "<p>View job</p>", "<a href=\"https://www.naukri.com/x?redirect=%ZZ\">View &amp; apply</a>"]
        for sender in senders:
            for body in bodies:
                with self.subTest(sender=sender, body=body):
                    self.assertEqual(mailalerts.parse(sender, "x @ y", body), [])


class SenderAndMessageTests(unittest.TestCase):
    def test_board_is_found_from_the_sender_address_with_or_without_a_name(self):
        self.assertEqual(mailalerts.board_of("Hirist <info@jobfeed.hirist.com>"), "hirist")
        self.assertEqual(mailalerts.board_of("JOBMESSENGER@monsterindia.com"), "foundit")
        self.assertIsNone(mailalerts.board_of("digest@example.org"))

    def test_read_message_says_why_a_mail_is_skipped(self):
        known = {"from": "info@hirist.com", "subject": "x", "html": load("hirist-picks.html")}
        jobs, recruiter, reason = mailalerts.read_message(known)
        self.assertEqual(len(jobs), 2)
        self.assertIsNone(recruiter)
        self.assertIsNone(reason)
        self.assertEqual(mailalerts.read_message({**known, "html": None}), ([], None, "no html"))
        self.assertEqual(mailalerts.read_message({**known, "from": "x@example.org"}), ([], None, "unknown sender"))
        marketing = {"from": "jobalert@naukri.com", "subject": "x", "html": load("naukri-marketing.html")}
        self.assertEqual(mailalerts.read_message(marketing), ([], None, "no jobs"))


class WsTextTests(unittest.TestCase):
    def test_text_is_read_back_by_wsparse_with_the_real_board_per_job(self):
        jobs = mailalerts.parse("donotreply@match.indeed.com", "Data Scientist @ Umbrella Data", load("indeed-match.html"))
        jobs += mailalerts.parse("toptier@naukri.com", "Early", load("naukri-early.html"))
        parsed = wsparse.parse_ws_output(mailalerts.ws_text(jobs))
        self.assertEqual(parsed["warnings"], [])
        self.assertEqual([(item["source"], item["title"], item["company"]) for item in parsed["jobs"]], [
            ("naukri", "Forecasting Lead", "Quartz Software Works"),
            ("naukri", "Vision Systems Architect", "Global B2B tools"),
            ("indeed", "Data Scientist", "Umbrella Data"),
        ])
        self.assertEqual(parsed["jobs"][0]["comp_text"], "₹29-38 Lacs P.A.")
        self.assertNotIn("exp_text", parsed["jobs"][0])

    def test_summary_and_headers_name_only_boards_with_jobs(self):
        text = mailalerts.ws_text(mailalerts.parse("info@hirist.com", "x", load("hirist-picks.html")))
        self.assertEqual(text.splitlines()[0], "sources: hirist: 2")
        self.assertEqual([line for line in text.splitlines() if line.startswith("==")], ["== hirist =="])

    def test_no_jobs_is_just_an_empty_summary(self):
        self.assertEqual(mailalerts.ws_text([]), "sources:")


class AlertsCommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env, self.log = fake_gmail(Path(tmp.name))
        self.home = Path(tmp.name) / "workspace"
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)

    def alerts(self, *args, env=None):
        return run_jh("alerts", *args, home=self.home, env={**self.env, **(env or {})})

    def gws_calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_text_output_is_ws_job_text_and_nothing_else_on_stdout(self):
        result = self.alerts()
        self.assertEqual(result.returncode, 0, result.stderr)
        parsed = wsparse.parse_ws_output(result.stdout)
        self.assertEqual(parsed["warnings"], [])
        self.assertEqual(len(parsed["jobs"]), JOBS_IN_ALL_MAILS)
        self.assertEqual(Counter(item["source"] for item in parsed["jobs"]),
                         Counter({"hirist": 4, "naukri": 4, "indeed": 1, "linkedin": 4, "foundit": 3}))
        self.assertEqual(result.stdout.splitlines()[0],
                         "sources: hirist: 4, naukri: 4, indeed: 1, linkedin: 4, foundit: 3")

    def test_json_output_has_jobs_with_message_ids_and_skip_reasons(self):
        result = self.alerts("--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["messages"], MESSAGES)
        self.assertEqual(len(data["jobs"]), JOBS_IN_ALL_MAILS)
        self.assertEqual(set(data["jobs"][0]), set(JOB_FIELDS) | {"message_id"})
        self.assertEqual(sorted(item["message_id"] for item in data["recruiters"]), ["linkedin-inmail", "naukri-recruiter"])
        self.assertEqual(sorted((item["message_id"], item["reason"]) for item in data["skipped"]), [
            ("naukri-marketing", "no jobs"),
            ("text-only", "no html"),
            ("unknown", "unknown sender"),
        ])

    def test_days_option_goes_into_the_gmail_query(self):
        self.alerts("--days", "5")
        listing = next(call for call in self.gws_calls() if "list" in call)
        query = json.loads(listing[listing.index("--params") + 1])
        self.assertEqual(query["maxResults"], 500)
        self.assertTrue(query["q"].startswith("newer_than:5d ("))
        for domain in ("hirist.com", "naukri.com", "indeed.com", "linkedin.com", "foundit.in", "monsterindia.com"):
            self.assertIn(f"from:{domain}", query["q"])

    def test_every_page_of_the_listing_is_read(self):
        self.alerts()
        listings = [json.loads(call[call.index("--params") + 1]) for call in self.gws_calls() if "list" in call]
        self.assertEqual(len(listings), (MESSAGES + 1) // 2)
        self.assertEqual(sum(1 for call in self.gws_calls() if "get" in call), MESSAGES)

    def test_only_reads_mail(self):
        self.alerts()
        verbs = {tuple(call[2:4]) for call in self.gws_calls()}
        self.assertEqual(verbs, {("messages", "list"), ("messages", "get")})

    def test_a_quota_error_is_retried_after_a_pause(self):
        counter = Path(self.log).parent / "quota_fails"
        counter.write_text("2")
        env = {**self.env, "FAKE_GWS_QUOTA_FAILS": str(counter)}
        with mock.patch.dict(os.environ, env), mock.patch("jh.mailalerts.time.sleep") as pause:
            listing = mailalerts.gws_json("messages", "list", params={"userId": "me", "q": "x"})
        self.assertEqual(len(listing["messages"]), 2)
        self.assertEqual(pause.call_count, 2)

    def test_a_quota_error_that_never_clears_is_an_error(self):
        counter = Path(self.log).parent / "quota_fails"
        counter.write_text("99")
        env = {**self.env, "FAKE_GWS_QUOTA_FAILS": str(counter)}
        with mock.patch.dict(os.environ, env), mock.patch("jh.mailalerts.time.sleep"):
            with self.assertRaises(UsageError):
                mailalerts.gws_json("messages", "list", params={"userId": "me", "q": "x"})

    def state_path(self):
        return self.home / "profile" / "alerts.state.json"

    def test_a_run_records_every_mail_it_read(self):
        self.alerts()
        self.assertEqual(set(json.loads(self.state_path().read_text())["messages"]), {mail[0] for mail in MAILS})

    def test_a_second_run_reads_no_mail_but_prints_the_same_jobs(self):
        # A scan that died after the first run must still get every job: the cache serves them, Gmail is not read.
        first = json.loads(self.alerts("--json").stdout)
        self.log.write_text("")
        second = json.loads(self.alerts("--json").stdout)
        self.assertEqual(second["jobs"], first["jobs"])
        self.assertEqual(second["read"], 0)
        self.assertEqual([call for call in self.gws_calls() if "get" in call], [])

    def test_a_second_run_reads_only_the_mail_that_arrived_since(self):
        self.alerts()
        mailbox_path = Path(self.env["FAKE_GWS_MAILBOX"])
        mailbox = json.loads(mailbox_path.read_text())
        mailbox.append({"id": "later", "message": gmail_message("later", "Naukri <naukrialerts@naukri.com>", "New",
                                                              load("naukri-one-job.html"))})
        mailbox_path.write_text(json.dumps(mailbox))
        self.log.write_text("")
        result = self.alerts("--json")
        reads = [json.loads(call[call.index("--params") + 1])["id"] for call in self.gws_calls() if "get" in call]
        self.assertEqual(reads, ["later"])
        self.assertIn("later", [item["message_id"] for item in json.loads(result.stdout)["jobs"]])
        self.assertEqual(json.loads(result.stdout)["read"], 1)

    def test_again_reads_everything_and_leaves_the_state_alone(self):
        self.alerts()
        before = self.state_path().read_text()
        result = self.alerts("--again", "--json")
        self.assertEqual(json.loads(result.stdout)["messages"], MESSAGES)
        self.assertEqual(self.state_path().read_text(), before)

    def test_a_failed_run_writes_no_state(self):
        result = self.alerts(env={"FAKE_GWS_FAIL": "1"})
        self.assertEqual(result.returncode, 1)
        self.assertFalse(self.state_path().exists())

    def test_gws_failure_exits_1_with_the_message_on_stderr(self):
        result = self.alerts(env={"FAKE_GWS_FAIL": "1"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("gws", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_gws_failure_in_json_mode_is_an_error_object(self):
        result = self.alerts("--json", env={"FAKE_GWS_FAIL": "1"})
        self.assertEqual(result.returncode, 1)
        self.assertFalse(json.loads(result.stdout)["ok"])

    def test_missing_gws_exits_1(self):
        result = self.alerts(env={"JH_GWS": "/nonexistent/dir/gws"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("gws", result.stderr)


class LinkedInAlertTests(unittest.TestCase):
    def test_alert_digest_cards_are_all_new_jobs(self):
        jobs = mailalerts.parse("LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>", "Job alert", load("linkedin-alert.html"))
        self.assertEqual(jobs, [
            job("linkedin", "Machine Learning Engineer", "Acme Robotics", "Pune, Maharashtra, India", "", "",
                "https://www.linkedin.com/jobs/view/5000001/"),
            job("linkedin", "Data Engineer", "Initech Labs", "Remote", "", "", "https://www.linkedin.com/jobs/view/5000002/"),
        ])

    def test_board_of_a_naukri_relay_address_is_naukri(self):
        self.assertEqual(mailalerts.board_of("Hiring Desk <c3ludGhldGljQG5hdWtyaS5jb20=@naukri.com>"), "naukri")


RECRUITER = {"name": "Hiring Desk", "company": "Acme Robotics", "email": "hiring@acme-robotics.example"}


class RecruiterTests(unittest.TestCase):
    def test_naukri_recruiter_mail_gives_its_job_with_the_recruiter_and_the_company_on_the_card(self):
        jobs, recruiter, reason = mailalerts.read_message({
            "from": "Hiring Desk <c3ludGhldGljQG5hdWtyaS5jb20=@naukri.com>", "subject": "Job | Vision in Pune",
            "html": load("naukri-recruiter.html")})
        self.assertEqual(jobs, [{**job("naukri", "Computer Vision Engineer", "Acme Robotics", "Remote, Pune", "3-6 years", "",
                                       "https://www.naukri.com/toptier/inbox/invites/mail?tok=synthetic"),
                                 "recruiter": RECRUITER}])
        self.assertEqual(recruiter, RECRUITER)
        self.assertIsNone(reason)

    def test_inmail_gives_the_recruiter_and_no_job(self):
        jobs, recruiter, reason = mailalerts.read_message({
            "from": "Synthetic Person <inmail-hit-reply@linkedin.com>", "subject": "Opportunity",
            "html": load("linkedin-inmail.html")})
        self.assertEqual(jobs, [])
        self.assertEqual(recruiter, {"name": "Synthetic Person", "title": "Talent Partner", "company": "Umbrella Data",
                                     "profile_url": "https://www.linkedin.com/in/synthetic-person-1234",
                                     "email": "recruiter.example@umbrella-data.example"})
        self.assertIsNone(reason)

    def test_a_recruiter_mail_without_a_job_is_still_a_recruiter(self):
        sender = "Hiring Desk <c3ludGhldGljQG5hdWtyaS5jb20=@naukri.com>"
        jobs, recruiter, reason = mailalerts.read_message({
            "from": sender, "subject": "x", "html": "<p>Recruiter from Acme Robotics sees you as a great fit</p>"})
        self.assertEqual((jobs, recruiter, reason), ([], {"name": "Hiring Desk"}, None))

    def test_a_company_line_saying_posted_by_gives_the_company_name(self):
        html = ("<p>Posted by Acme Robotics.</p><p>Data Lead</p><p>Pune</p><p>Not disclosed</p><p>5-8 years</p>"
                "<p><a href='https://www.naukri.com/toptier/inbox/invites/mail?tok=x'>Apply now</a></p>")
        jobs = mailalerts.parse("Hiring Desk <c3ludGhldGljQG5hdWtyaS5jb20=@naukri.com>", "x", html)
        self.assertEqual([item["company"] for item in jobs], ["Acme Robotics"])

    def test_a_hiring_for_line_names_no_company(self):
        html = ("<p>Hiring for a stealth company</p><p>Data Lead</p><p>Pune</p><p>Not disclosed</p><p>5-8 years</p>"
                "<p><a href='https://www.naukri.com/toptier/inbox/invites/mail?tok=x'>Apply now</a></p>")
        jobs = mailalerts.parse("Hiring Desk <c3ludGhldGljQG5hdWtyaS5jb20=@naukri.com>", "x", html)
        self.assertEqual([item["company"] for item in jobs], [""])

    def test_an_email_on_a_job_board_domain_is_not_the_recruiters(self):
        sender = "Hiring Desk <c3ludGhldGljQG5hdWtyaS5jb20=@naukri.com>"
        recruiter = mailalerts.recruiter_of(sender, "<p>Questions: compliance@naukri.com</p>")
        self.assertEqual(recruiter, {"name": "Hiring Desk"})


class PacerTests(unittest.TestCase):
    """The read limiter: at most `per_second` calls start in any one second, across threads (clock injected)."""

    def setUp(self):
        self.now = 0.0
        self.starts = []
        self.pacer = mailalerts.Pacer(4, clock=lambda: self.now, sleep=self.advance)

    def advance(self, seconds):
        self.now += seconds

    def start_call(self):
        self.pacer.wait()
        self.starts.append(self.now)

    def test_calls_start_a_quarter_second_apart(self):
        for _ in range(8):
            self.start_call()
        self.assertEqual(self.starts, [index * 0.25 for index in range(8)])

    def test_no_second_holds_more_than_four_starts(self):
        for _ in range(12):
            self.start_call()
        for begin in self.starts:
            self.assertLessEqual(sum(1 for start in self.starts if begin <= start < begin + 1), 4)

    def test_a_call_after_a_pause_starts_at_once(self):
        self.start_call()
        self.now = 10.0
        self.start_call()
        self.assertEqual(self.starts, [0.0, 10.0])


class StateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        (self.home / "profile").mkdir()

    def test_without_a_state_file_nothing_is_cached(self):
        self.assertEqual(mailalerts.load_state(self.home), {"messages": {}, "last_run": None})

    def test_a_run_keeps_the_first_read_time_and_sets_last_run(self):
        first = datetime(2026, 12, 1, tzinfo=timezone.utc)
        entry = {"jobs": [], "recruiter": None, "skipped": None}
        mailalerts.record_run(self.home, mailalerts.load_state(self.home), {"a": entry}, first)
        mailalerts.record_run(self.home, mailalerts.load_state(self.home), {"b": entry}, first + timedelta(days=1))
        state = mailalerts.load_state(self.home)
        self.assertEqual({key: value["at"] for key, value in state["messages"].items()},
                         {"a": "2026-12-01T00:00:00Z", "b": "2026-12-02T00:00:00Z"})
        self.assertEqual(state["last_run"], "2026-12-02T00:00:00Z")

    def test_entries_older_than_400_days_are_pruned(self):
        now = datetime(2026, 12, 19, tzinfo=timezone.utc)
        state = {"messages": {"old": {"at": timeutil.iso(now - timedelta(days=401))},
                              "recent": {"at": timeutil.iso(now - timedelta(days=399))}}, "last_run": None}
        mailalerts.record_run(self.home, state, {}, now)
        self.assertEqual(set(mailalerts.load_state(self.home)["messages"]), {"recent"})

    def test_a_state_file_in_the_old_format_starts_an_empty_cache(self):
        (self.home / "profile" / "alerts.state.json").write_text('{"seen": {"a": "2026-12-01T00:00:00Z"}}')
        self.assertEqual(mailalerts.load_state(self.home)["messages"], {})

    def test_a_damaged_state_file_is_a_usage_error_not_a_reset(self):
        (self.home / "profile" / "alerts.state.json").write_text("{not json")
        with self.assertRaises(UsageError):
            mailalerts.load_state(self.home)


class AlertScanTests(unittest.TestCase):
    """`jh scan` with the alerts command as a script source stores the jobs under their real boards."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env, _ = fake_gmail(Path(tmp.name))
        self.home = Path(tmp.name) / "workspace"
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)
        command = f"{sys.executable} -m jh.cli alerts --days 3"
        added = run_jh("source", "add", "gmail-alerts", "--kind", "script", "--command", command,
                       "--serves", "India", "--json", home=self.home, env=self.env)
        self.assertEqual(added.returncode, 0, added.stderr)

    def test_scan_stores_every_alert_job_with_its_board(self):
        scanned = run_jh("scan", "--no-verify", "--json", home=self.home, env=self.env)
        self.assertEqual(scanned.returncode, 0, scanned.stderr)
        self.assertEqual(json.loads(scanned.stdout)["sources"], {"gmail-alerts": {"found": JOBS_IN_ALL_MAILS,
                                                                                  "new": JOBS_IN_ALL_MAILS}})
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            stored = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
            boards = {row[0] for row in conn.execute("SELECT DISTINCT sources FROM jobs")}
        self.assertEqual(stored, JOBS_IN_ALL_MAILS)
        self.assertEqual(boards, {"hirist", "naukri", "indeed", "linkedin", "foundit"})

    def test_a_second_scan_stores_nothing_new(self):
        run_jh("scan", "--no-verify", home=self.home, env=self.env)
        again = run_jh("scan", "--no-verify", "--json", home=self.home, env=self.env)
        self.assertEqual(json.loads(again.stdout)["sources"].get("gmail-alerts", {}).get("new", 0), 0)


if __name__ == "__main__":
    unittest.main()
