"""Job-alert emails as a job source: `fetch_messages` reads the alert mails from Gmail through `gws` (read only); the
parsers turn one mail's HTML into jobs, one parser per sender family. Parsing is pure and never raises on odd HTML:
a mail it does not understand gives no jobs."""

import base64
import json
import os
import re
import shlex
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from email.utils import parseaddr
from html.parser import HTMLParser
from typing import NamedTuple
from urllib.parse import parse_qs, unquote, urlsplit

from jh.shared import UsageError

BOARD_BY_SENDER = {
    "info@hirist.com": "hirist",
    "info@jobfeed.hirist.com": "hirist",
    "naukrialerts@naukri.com": "naukri",
    "jobalert@naukri.com": "naukri",
    "toptier@naukri.com": "naukri",
    "donotreply@match.indeed.com": "indeed",
    "jobs-noreply@linkedin.com": "linkedin",
    "jobmessenger@monsterindia.com": "foundit",
}
BOARD_ORDER = ("hirist", "naukri", "indeed", "linkedin", "foundit")
SENDER_DOMAINS = ("hirist.com", "naukri.com", "indeed.com", "linkedin.com", "foundit.in", "monsterindia.com")
WS_FIELDS = ("title", "company", "location", "comp", "experience")
PAGE_SIZE = 500  # the most Gmail returns per page; later pages follow nextPageToken
PARALLEL_READS = 4  # each read is one gws call of a second or two; a year of alerts is thousands of mails


def fetch_messages(days):
    """The alert mails of the last `days` days: a dict per mail with its id, From, Subject and HTML (None if none)."""
    query = f"newer_than:{days}d (" + " OR ".join(f"from:{domain}" for domain in SENDER_DOMAINS) + ")"
    with ThreadPoolExecutor(max_workers=PARALLEL_READS) as pool:
        return list(pool.map(read_gmail_message, list_message_ids(query)))


def list_message_ids(query):
    """Every message id the query matches, page after page."""
    ids, page_token = [], None
    while True:
        params = {"userId": "me", "q": query, "maxResults": PAGE_SIZE}
        if page_token:
            params["pageToken"] = page_token
        listing = gws_json("messages", "list", params=params)
        ids += [item["id"] for item in listing.get("messages", [])]
        page_token = listing.get("nextPageToken")
        if not page_token:
            return ids


def read_gmail_message(message_id):
    data = gws_json("messages", "get", params={"userId": "me", "id": message_id, "format": "full"})
    headers = {header["name"].lower(): header["value"] for header in data["payload"].get("headers", [])}
    return {"id": message_id, "from": headers.get("from", ""), "subject": headers.get("subject", ""),
            "html": html_part(data["payload"])}


def html_part(part):
    """The text/html body of a Gmail message part, searching nested parts. None when there is none."""
    if part.get("mimeType") == "text/html" and part.get("body", {}).get("data"):
        return decode_base64url(part["body"]["data"])
    for child in part.get("parts", []):
        found = html_part(child)
        if found is not None:
            return found
    return None


def decode_base64url(data):
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


QUOTA_RETRIES = 6  # Gmail's per-minute quota clears within a minute: pauses of 2, 4, 8, 16, 32, 64 seconds
QUOTA_ERRORS = ("quota exceeded", "ratelimitexceeded", "rate limit", "429")


def gws_json(*args, params):
    """Run `gws gmail users <args> --params JSON` and return its JSON. gws prints a keyring line before the JSON.
    A quota error (Gmail allows so many requests a minute) is retried after a growing pause."""
    argv = shlex.split(os.environ.get("JH_GWS", "gws")) + ["gmail", "users", *args, "--params", json.dumps(params)]
    for attempt in range(QUOTA_RETRIES + 1):
        done = run_gws(argv)
        output = (done.stderr + done.stdout).lower()
        if done.returncode == 0 or attempt == QUOTA_RETRIES or not any(word in output for word in QUOTA_ERRORS):
            break
        time.sleep(2 ** (attempt + 1))
    if done.returncode != 0:
        raise UsageError(f"gws exited {done.returncode}: {(done.stderr or done.stdout).strip()}")
    text = done.stdout[done.stdout.find("{"):] if "{" in done.stdout else ""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise UsageError("gws printed no JSON") from None


def run_gws(argv):
    try:
        return subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        raise UsageError(f"gws is not installed or JH_GWS is wrong: {argv[0]}") from None


def read_message(message):
    """(jobs, reason) for one fetched mail. The reason says why it gave no jobs; it is None when it gave some."""
    if board_of(message["from"]) is None:
        return [], "unknown sender"
    if message["html"] is None:
        return [], "no html"
    jobs = parse(message["from"], message["subject"], message["html"])
    return jobs, (None if jobs else "no jobs")


def board_of(sender):
    """The job board a sender belongs to, or None. Accepts `Name <address>` as well as a bare address."""
    return BOARD_BY_SENDER.get(parseaddr(sender)[1].lower())


def parse(sender, subject, html):
    """The jobs in one alert mail, each once. Unknown senders and mails without jobs give []."""
    board = board_of(sender)
    if board is None:
        return []
    lines = html_lines(html or "")
    if board == "indeed":
        return first_per_url(parse_indeed(lines, subject))
    parsers = {"hirist": parse_hirist, "naukri": parse_naukri, "linkedin": parse_linkedin, "foundit": parse_foundit}
    return first_per_url(parsers[board](lines))


def make_job(board, title, url, company="", location="", experience="", comp=""):
    return {"board": board, "title": title, "company": company, "location": location,
            "experience": experience, "comp": comp, "url": url}


def first_per_url(jobs):
    """A job repeated in one mail is kept once, where it first appears."""
    unique = {}
    for found in jobs:
        unique.setdefault(found["url"], found)
    return list(unique.values())


def ws_text(jobs):
    """The jobs as `ws jobs` prints them: a summary line, then a `== board ==` block for each board that has jobs."""
    counts, blocks = [], []
    for board in BOARD_ORDER:
        found = [item for item in jobs if item["board"] == board]
        if found:
            counts.append(f"{board}: {len(found)}")
            blocks.append(f"== {board} ==")
            blocks.extend(ws_line(item) for item in found)
    return "\n".join([f"sources: {', '.join(counts)}".rstrip(), *blocks])


def ws_line(job):
    fields = [job[name] for name in WS_FIELDS if job[name]]
    return " · ".join([*fields, job["url"]])

ZERO_WIDTH = re.compile("[\u00ad\u034f\u200b-\u200f\u2060\ufeff]")
BLOCK_TAGS = {"p", "div", "tr", "td", "th", "li", "ul", "ol", "br", "h1", "h2", "h3", "h4", "table", "section", "hr"}
HIDDEN_TAGS = {"style", "script", "title"}


class Line(NamedTuple):
    text: str
    href: str | None


class LineReader(HTMLParser):
    """The visible text as lines. A line remembers the first link its text came from."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines = []
        self.chunks = []
        self.line_href = None
        self.link = None
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in HIDDEN_TAGS:
            self.hidden += 1
        elif tag == "a":
            self.link = dict(attrs).get("href") or None
        if tag in BLOCK_TAGS:
            self.end_line()

    def handle_endtag(self, tag):
        if tag in HIDDEN_TAGS:
            self.hidden = max(0, self.hidden - 1)
        elif tag == "a":
            self.link = None
        if tag in BLOCK_TAGS:
            self.end_line()

    def handle_data(self, data):
        if self.hidden:
            return
        self.chunks.append(data)
        if self.link and self.line_href is None and data.strip():
            self.line_href = self.link

    def end_line(self):
        text = " ".join(ZERO_WIDTH.sub("", "".join(self.chunks)).split())
        if text:
            self.lines.append(Line(text, self.line_href))
        self.chunks = []
        self.line_href = None


def html_lines(html):
    reader = LineReader()
    reader.feed(html)
    reader.end_line()
    return reader.lines


def stated(value):
    """A pay or company value as the mail states it; `Not Disclosed` is no value."""
    return "" if value.lower() == "not disclosed" else value


PICKS_LINE = re.compile(r"^(?:\d{1,2}/\d{1,2} - )?(?P<company>.+?) - (?P<title>.+?) \((?P<experience>[^()]*)\)"
                        r"(?: - (?P<location>.+))?$")


def hirist_job_url(href):
    """The job page behind a Hirist tracker link (postoffice.hirist.com/CL0/<encoded page URL>/...), or None when the
    link is not a job page: courses, unsubscribe and the app links are not."""
    tracker = urlsplit(href or "")
    if tracker.netloc != "postoffice.hirist.com" or not tracker.path.startswith("/CL0/"):
        return None
    page = urlsplit(unquote(tracker.path[len("/CL0/"):].split("/")[0]))
    if page.netloc != "www.hirist.com" or not page.path.startswith("/j/"):
        return None
    return f"https://www.hirist.com{page.path}"


def parse_hirist(lines):
    """Two digests. Jobfeed: a linked title line, then a linked `Company · experience · location` line. Picks: a
    linked `Company - Title (experience)` line, with the location after it on the same line."""
    jobs = []
    for index, line in enumerate(lines):
        url = hirist_job_url(line.href)
        if url is None:
            continue
        following = lines[index + 1] if index + 1 < len(lines) else None
        if following is not None and following.href == line.href and " · " in following.text:
            company, experience, location = ([part.strip() for part in following.text.split(" · ")] + ["", ""])[:3]
            jobs.append(make_job("hirist", line.text, url, company=company, location=location, experience=experience))
            continue
        match = PICKS_LINE.match(line.text)
        if match:
            jobs.append(make_job("hirist", match["title"], url, company=match["company"],
                                 location=match["location"] or "", experience=match["experience"]))
    return jobs


ONE_JOB_LINK = "View & apply"
EARLY_JOB_LINK = "View opportunity"
HIRING_NOTE = "Hiring for one of these"
JOB_ID = re.compile(r"job-listings-(\d+)|[?&]jobId=(\d+)")


def naukri_url(href):
    """The job page of a Naukri link. The job id is in the link's redirect target: job-listings-<id>, or jobId=<id>
    for early-access roles. Without an id, the tracker link itself is kept."""
    target = (parse_qs(urlsplit(href or "").query).get("redirect") or [""])[0]
    found = JOB_ID.search(target)
    if found is None:
        return href or ""
    return f"https://www.naukri.com/job-listings-{found.group(1) or found.group(2)}"


def parse_naukri(lines):
    """One-job mails list company, rating, title, location, pay, experience, then `View & apply`. Early-access mails
    list title, location, pay, `Hiring for one of these`, the quoted company, then `View opportunity`."""
    jobs = []
    start = 0
    for index, line in enumerate(lines):
        if line.text == ONE_JOB_LINK and index >= 6:
            company, _rating, title, location, comp, experience = (item.text for item in lines[index - 6:index])
            jobs.append(make_job("naukri", title, naukri_url(line.href), company=company, location=location,
                                 experience=experience, comp=stated(comp)))
        elif line.text == EARLY_JOB_LINK:
            block = [item.text for item in lines[max(start, index - 5):index] if item.text != HIRING_NOTE]
            if len(block) >= 3:
                comp = block[2] if len(block) == 4 else ""
                jobs.append(make_job("naukri", block[0], naukri_url(line.href), company=block[-1].strip("'"),
                                     location=block[1], comp=comp))
        else:
            continue
        start = index + 1
    return jobs


def parse_indeed(lines, subject):
    """One job per mail. The subject is `Title @ Company`; the location is the line after the company line."""
    if " @ " not in subject:
        return []
    title, company = subject.rsplit(" @ ", 1)
    link = next((line for line in lines if line.text == "View job" and line.href), None)
    if link is None:
        return []
    location = ""
    for index, line in enumerate(lines[:-1]):
        if line.text == company and lines[index + 1].text != "Job type":
            location = lines[index + 1].text
            break
    return [make_job("indeed", title, link.href, company=company, location=location)]


SIMILAR_JOBS_LINE = "View similar jobs you may be interested in"
LINKEDIN_JOB = re.compile(r"/jobs/view/(\d+)")


def parse_linkedin(lines):
    """The `application was sent` mail lists the job applied to first, then similar jobs. Only the similar jobs are
    new. Each one is a linked title, then `Company · Location (mode)`."""
    jobs = []
    similar = False
    for index, line in enumerate(lines):
        if line.text == SIMILAR_JOBS_LINE:
            similar = True
            continue
        found = LINKEDIN_JOB.search(line.href or "")
        if similar and found and index + 1 < len(lines):
            company, _, location = lines[index + 1].text.partition(" · ")
            url = f"https://www.linkedin.com/jobs/view/{found.group(1)}/"
            jobs.append(make_job("linkedin", line.text, url, company=company, location=location))
    return jobs


APPLY_LINKS = ("Apply now", "Quick Apply")


def parse_foundit(lines):
    """Blocks of title, company, location, then `Apply now` or `Quick Apply`; that link is the job's URL."""
    jobs = []
    for index, line in enumerate(lines):
        if line.text in APPLY_LINKS and line.href and index >= 3:
            title, company, location = (item.text for item in lines[index - 3:index])
            jobs.append(make_job("foundit", title, line.href, company=company, location=location))
    return jobs
