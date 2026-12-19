"""Reads the text `ws` prints: `ws jobs` search output, and the page check of `ws jobs --url URL --follow`."""

import re
from datetime import timedelta
from urllib.parse import urlsplit

from jh.timeutil import iso, utc_now

SUMMARY_PREFIX = "sources:"
WARNING_PREFIXES = ("LOGIN NEEDED", "ws:")
SOURCE_HEADER = re.compile(r"==\s*(.+?)\s*==")
JOB_TYPES = ("full time", "part time", "contract", "internship")
NOT_DISCLOSED = "not disclosed"
EXPERIENCE = re.compile(r"\d+(?:\.\d+)?\+?(?:\s*-\s*\d+(?:\.\d+)?)?\s*(?:yrs?|years?)", re.IGNORECASE)
PAY_HINT = re.compile(r"₹|\$|\bLPA\b|\blakhs?\b|\bcrores?\b|\d\s*k\b", re.IGNORECASE)
RELATIVE_DATE = re.compile(r"(?:posted\s+)?(\d+)\s+(minute|hour|day|week|month|year)s?\s+ago", re.IGNORECASE)
FEW_HOURS = re.compile(r"few\s+hours\s+ago", re.IGNORECASE)
ABSOLUTE_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")  # linkedin_guest and freehire print the posting date itself
NOW_DATE = re.compile(r"just\s+now|just\s+posted|(?:posted\s+)?today", re.IGNORECASE)
UNIT_DELTA = {
    "minute": timedelta(minutes=1),
    "hour": timedelta(hours=1),
    "day": timedelta(days=1),
    "week": timedelta(weeks=1),
    "month": timedelta(days=30),
    "year": timedelta(days=365),
}
FEW_HOURS_DELTA = timedelta(hours=3)
LAKH_SCALE = 100000
THOUSAND_SCALE = 1000

CLOSED_PHRASES = (
    "no longer accepting", "no longer available", "position has been filled", "job is closed",
    "this job has been closed", "no longer open", "page not found", "404", "expired",
)
OWN_POSTING = "company's own posting"
ATS_HOSTS = (
    "myworkdayjobs.com", "greenhouse.io", "lever.co", "ashbyhq.com", "smartrecruiters.com", "workable.com",
    "recruitee.com", "oraclecloud.com",
)
ATS_MIN_CHARS = 300
# Job boards mark a closed posting on its own page ("no longer accepting applications", "expired"), so a board page
# that still shows its full description is an open posting.
BOARD_HOSTS = ("naukri.com", "linkedin.com", "indeed.com", "foundit.in", "instahyre.com", "hirist.tech", "hirist.com",
               "iimjobs.com", "glassdoor.co.in", "glassdoor.com")
BOARD_MIN_CHARS = 600


def parse_ws_output(text, now=None):
    """Jobs and warnings from `ws jobs` text. Odd lines become warnings; nothing here raises on bad input."""
    now = now or utc_now()
    jobs, warnings = [], []
    source = None
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith(SUMMARY_PREFIX):
            continue
        if line.startswith(WARNING_PREFIXES):
            warnings.append(line)
            continue
        header = SOURCE_HEADER.fullmatch(line)
        if header:
            source = header.group(1)
            continue
        job = parse_job_line(line, source, now)
        if job is None:
            warnings.append(f"line {number}: not a job line: {line[:80]}")
        else:
            jobs.append(job)
    return {"jobs": jobs, "warnings": warnings}


def parse_job_line(line, source, now):
    """One job: `title · company · details... · URL`. None when the line has no title, company and URL."""
    fields = [part.strip() for part in line.split(" · ")]
    url_index = max((index for index, field in enumerate(fields) if field.startswith("http")), default=None)
    if url_index is None or url_index < 2:
        return None
    job = {"title": fields[0], "company": fields[1], "url": fields[url_index], "source": source}
    details = fields[2:url_index] + fields[url_index + 1:]
    found, loose = read_details(details, now)
    job.update(found)
    if loose:
        job["location"] = loose[0]
    if any("remote" in detail.lower() for detail in details):
        job["remote"] = True
    job.update(parse_pay(job.get("comp_text")))
    return job


def read_details(details, now):
    """Sort the middle fields of a job line into the kinds we know. Whatever is left is a location candidate."""
    found, loose = {}, []
    for detail in details:
        kind, value = classify_detail(detail, now)
        if kind is None:
            loose.append(detail)
        else:
            found.setdefault(kind, value)
    return found, loose


def classify_detail(detail, now):
    lowered = detail.lower()
    if lowered.startswith("skills:"):
        return "skills", [skill.strip() for skill in detail[len("skills:"):].split(",") if skill.strip()]
    if EXPERIENCE.fullmatch(detail):
        return "exp_text", detail
    if lowered in JOB_TYPES:
        return "type", detail
    posted = parse_posted(detail, now)
    if posted is not None:
        return "posted_at", posted
    if lowered == NOT_DISCLOSED:
        return "comp_text", ""
    if PAY_HINT.search(detail):
        return "comp_text", detail
    return None, None


def parse_posted(text, now):
    """An ISO UTC time for `2026-12-08`, or relative text like `2 days ago` or `Just Now`; None when it is not a date."""
    stripped = text.strip()
    if ABSOLUTE_DATE.fullmatch(stripped):
        return stripped + "T00:00:00Z"
    if FEW_HOURS.fullmatch(stripped):
        return iso(now - FEW_HOURS_DELTA)
    if NOW_DATE.fullmatch(stripped):
        return iso(now)
    match = RELATIVE_DATE.fullmatch(stripped)
    if match:
        return iso(now - int(match.group(1)) * UNIT_DELTA[match.group(2).lower()])
    return None


def parse_pay(text):
    """Stated pay per year as comp_min, comp_max and comp_currency. Empty when no figure is stated."""
    text = text or ""
    numbers = [float(number) for number in re.findall(r"\d+(?:\.\d+)?", text)]
    if not numbers:
        return {}
    if re.search(r"LPA|lakh", text, re.IGNORECASE):
        scale = LAKH_SCALE
    elif re.search(r"\d\s*k\b", text, re.IGNORECASE):
        scale = THOUSAND_SCALE
    else:
        scale = 1
    if re.search(r"₹|LPA|lakh", text, re.IGNORECASE):
        currency = "INR"
    elif "$" in text:
        currency = "USD"
    else:
        currency = None
    return {"comp_min": numbers[0] * scale, "comp_max": numbers[-1] * scale, "comp_currency": currency}


def judge_freshness(output, exit_code, url):
    """Whether a job page still looks open. Pure: returns (freshness, reason)."""
    if exit_code != 0:
        return "unverified", f"ws exited {exit_code}"
    text = output.lower()
    for phrase in CLOSED_PHRASES:
        if phrase in text:
            return "closed", f'page says "{phrase}"'
    if OWN_POSTING in text and "not found" not in text:
        return "verified_open", "the company's own posting is shown"
    if on_ats_host(url) and len(output) >= ATS_MIN_CHARS:
        return "verified_open", "an applicant tracking page with content"
    if on_host(url, BOARD_HOSTS) and len(output) >= BOARD_MIN_CHARS and "login needed" not in text:
        return "verified_open", "the job board's posting page shows its description"
    return "unverified", "no clear open or closed signal"


def on_ats_host(url):
    return on_host(url, ATS_HOSTS)


def on_host(url, hosts):
    host = urlsplit(url).hostname or ""
    return any(host == known or host.endswith("." + known) for known in hosts)
