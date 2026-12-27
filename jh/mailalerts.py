"""Job-alert emails as a job source: `fetch_messages` reads the alert mails from Gmail through `gws` (read only); the
parsers turn one mail's HTML into jobs, one parser per sender family. Parsing is pure and never raises on odd HTML:
a mail it does not understand gives no jobs."""

import base64
import json
import os
import re
import shlex
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from email.utils import parseaddr
from html.parser import HTMLParser
from pathlib import Path
from typing import NamedTuple
from urllib.parse import parse_qs, unquote, urlsplit

from jh import timeutil
from jh.profiles import canonical
from jh.shared import UsageError

BOARD_BY_SENDER = {
    "info@hirist.com": "hirist",
    "info@jobfeed.hirist.com": "hirist",
    "naukrialerts@naukri.com": "naukri",
    "jobalert@naukri.com": "naukri",
    "toptier@naukri.com": "naukri",
    "donotreply@match.indeed.com": "indeed",
    "jobs-noreply@linkedin.com": "linkedin",
    "jobalerts-noreply@linkedin.com": "linkedin",
    "inmail-hit-reply@linkedin.com": "linkedin",
    "jobmessenger@monsterindia.com": "foundit",
}
BOARD_ORDER = ("hirist", "naukri", "indeed", "linkedin", "foundit")
SENDER_DOMAINS = ("hirist.com", "naukri.com", "indeed.com", "linkedin.com", "foundit.in", "monsterindia.com")
WS_FIELDS = ("title", "company", "location", "comp", "experience")
PAGE_SIZE = 500  # the most Gmail returns per page; later pages follow nextPageToken
READS_PER_SECOND = 4  # Gmail allows far more; the pace keeps a year of alerts (thousands of mails) gentle on the quota
INMAIL_SENDER = "inmail-hit-reply@linkedin.com"
PROFILE_PATH = "/comm/in/"
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
STATE_PATH = Path("profile") / "alerts.state.json"
SEEN_DAYS = 400  # a mail read this long ago is not read again


def window_ids(days):
    """The ids of the alert mails of the last `days` days, newest first."""
    query = f"newer_than:{days}d (" + " OR ".join(f"from:{domain}" for domain in SENDER_DOMAINS) + ")"
    return list_message_ids(query)


def fetch_messages(message_ids):
    """Read these mails from Gmail: a dict per mail with its id, From, Subject and HTML (None if none)."""
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(read_gmail_message, message_ids))


def load_state(home):
    """The cache of mails already read: {"messages": {id: {"at", "jobs", "recruiter", "skipped"}}, "last_run"}.
    Each mail is read from Gmail once; later runs print its jobs from here, so a scan that died after a run still gets
    them. No file, or a file in the old id-only format: an empty cache."""
    path = home / STATE_PATH
    if not path.exists():
        return {"messages": {}, "last_run": None}
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        raise UsageError(f"{path} is not valid JSON; move it aside to start over") from None
    return {"messages": state.get("messages", {}), "last_run": state.get("last_run")}


def record_run(home, state, fresh, now):
    """Save the state after a successful run: `fresh` ({id: entry}) joins the cache with the time it was read, and
    entries older than SEEN_DAYS are dropped."""
    stamp = timeutil.iso(now)
    cutoff = timeutil.iso(now - timedelta(days=SEEN_DAYS))
    messages = {mail_id: entry for mail_id, entry in state["messages"].items() if entry["at"] >= cutoff}
    for mail_id, entry in fresh.items():
        messages[mail_id] = {"at": stamp, **entry}
    path = home / STATE_PATH
    path.write_text(json.dumps({"messages": messages, "last_run": stamp}), encoding="utf-8")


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


class Pacer:
    """Spaces gws calls so that at most `per_second` start in any one second, across threads. Each call takes the next free
    start time under a lock, then sleeps until it. The clock and the sleep are injected for tests."""

    def __init__(self, per_second, clock, sleep):
        self.interval = 1 / per_second
        self.clock = clock
        self.sleep = sleep
        self.next_start = 0.0
        self.lock = threading.Lock()

    def wait(self):
        with self.lock:
            now = self.clock()
            start = max(now, self.next_start)
            self.next_start = start + self.interval
        if start > now:
            self.sleep(start - now)


READ_PACER = Pacer(float(os.environ.get("JH_GMAIL_READS_PER_SECOND", READS_PER_SECOND)), time.monotonic, time.sleep)
QUOTA_RETRIES = 6  # Gmail's per-minute quota clears within a minute: pauses of 2, 4, 8, 16, 32, 64 seconds
QUOTA_ERRORS = ("quota exceeded", "ratelimitexceeded", "rate limit", "429")


def gws_json(*args, params):
    """Run `gws gmail users <args> --params JSON` and return its JSON. gws prints a keyring line before the JSON.
    A quota error (Gmail allows so many requests a minute) is retried after a growing pause."""
    argv = shlex.split(os.environ.get("JH_GWS", "gws")) + ["gmail", "users", *args, "--params", json.dumps(params)]
    for attempt in range(QUOTA_RETRIES + 1):
        READ_PACER.wait()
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
    """(jobs, recruiter, reason) for one fetched mail. The recruiter is set when a recruiter wrote the mail, and each job
    of that mail carries it. The reason says why the mail gave nothing; it is None when it gave something."""
    if board_of(message["from"]) is None:
        return [], None, "unknown sender"
    if message["html"] is None:
        return [], None, "no html"
    recruiter = recruiter_of(message["from"], message["html"])
    jobs = parse(message["from"], message["subject"], message["html"])
    if recruiter is not None:
        jobs = [{**found, "recruiter": recruiter} for found in jobs]
    return jobs, recruiter, (None if jobs or recruiter else "no jobs")


def sender_address(sender):
    return parseaddr(sender)[1].lower()


def board_of(sender):
    """The job board a sender belongs to, or None. Accepts `Name <address>` as well as a bare address. Recruiters write
    from opaque addresses on naukri.com, so any naukri.com address counts as Naukri."""
    address = sender_address(sender)
    if address.endswith("@naukri.com"):
        return "naukri"
    return BOARD_BY_SENDER.get(address)


def is_naukri_relay(sender):
    """A recruiter's mail: from a naukri.com address that is not one of the alert senders."""
    return board_of(sender) == "naukri" and sender_address(sender) not in BOARD_BY_SENDER


def parse(sender, subject, html):
    """The jobs in one alert mail, each once. Unknown senders and mails without jobs give []."""
    board = board_of(sender)
    if board is None:
        return []
    lines = html_lines(html or "")
    if board == "indeed":
        return first_per_url(parse_indeed(lines, subject))
    return first_per_url(job_parser(sender, board)(lines))


def job_parser(sender, board):
    if is_naukri_relay(sender):
        return parse_naukri_recruiter
    parsers = {"hirist": parse_hirist, "naukri": parse_naukri, "linkedin": parse_linkedin, "foundit": parse_foundit}
    return parsers[board]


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
    """The `application was sent` mail lists the job applied to first, then similar jobs: only the similar ones are new,
    so cards above that heading are skipped. Alert digests have no heading and every card is new."""
    start = next((index + 1 for index, line in enumerate(lines) if line.text == SIMILAR_JOBS_LINE), 0)
    jobs = []
    for index, line in enumerate(lines[start:-1], start=start):
        found = LINKEDIN_JOB.search(line.href or "")
        if found:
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


RECRUITER_APPLY = "Apply now"
RATING = re.compile(r"\d(?:\.\d)?")


def parse_naukri_recruiter(lines):
    """A recruiter's mail shows its job as a card: company line, rating, title, location, pay, experience, then `Apply
    now`. The first `Apply now` is the card; the one after the description repeats its link."""
    card = next((index for index, line in enumerate(lines)
                 if line.text == RECRUITER_APPLY and line.href and index >= 4), None)
    if card is None:
        return []
    title, location, comp, experience = (item.text for item in lines[card - 4:card])
    company = card_company(lines[:card - 4])
    return [make_job("naukri", title, lines[card].href, company=company, location=location,
                     experience=experience, comp=stated(comp))]


def card_company(above):
    """The company line above a card's title: `Posted by X.` or the name itself, skipping a rating line. `Hiring for ...`
    names no company."""
    texts = [line.text for line in above]
    if texts and RATING.fullmatch(texts[-1]):
        texts = texts[:-1]
    if not texts or texts[-1].startswith("Hiring for"):
        return ""
    return texts[-1].removeprefix("Posted by ").rstrip(".")


def recruiter_of(sender, html):
    """The recruiter who wrote the mail, or None: the sender of a Naukri relay, or the writer of a LinkedIn InMail.
    Facts the mail does not state are left out."""
    lines = html_lines(html or "")
    if is_naukri_relay(sender):
        jobs = parse_naukri_recruiter(lines)
        facts = {"name": parseaddr(sender)[0], "company": jobs[0]["company"] if jobs else "",
                 "email": stated_email(lines)}
    elif sender_address(sender) == INMAIL_SENDER:
        facts = inmail_recruiter(lines)
    else:
        return None
    return {key: value for key, value in facts.items() if value} or None


def inmail_recruiter(lines):
    """The writer of an InMail: the name linked to their profile, the line under it (`Title`, or `Title at Company`), and
    the signature under the message, which repeats the name and may give the company."""
    index = next((number for number, line in enumerate(lines) if profile_url(line.href)), None)
    if index is None:
        return {}
    name = lines[index].text
    header = lines[index + 1].text if index + 1 < len(lines) else ""
    signature = next((lines[number + 1].text for number in range(index + 1, len(lines) - 1)
                      if lines[number].text == name), "")
    title, _, company = header.partition(" at ")
    _, _, signed_company = signature.partition(" at ")
    return {"name": name, "title": title, "company": company or signed_company,
            "profile_url": profile_url(lines[index].href), "email": stated_email(lines)}


def profile_url(href):
    """The LinkedIn profile a link points to, as `https://www.linkedin.com/in/<slug>`, or None for any other link."""
    path = urlsplit(href or "").path
    if not path.startswith(PROFILE_PATH) or len(path) == len(PROFILE_PATH):
        return None
    return canonical(f"https://www.linkedin.com{path}")


def stated_email(lines):
    """The first e-mail address in the mail's text that is not on a job-board domain (their footers name some)."""
    for line in lines:
        for address in EMAIL.findall(line.text):
            if not on_job_board(address):
                return address
    return ""


def on_job_board(address):
    domain = address.rsplit("@", 1)[1].lower()
    return any(domain == board or domain.endswith("." + board) for board in SENDER_DOMAINS)
