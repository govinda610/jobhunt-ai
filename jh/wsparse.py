"""Reads the text `ws` prints: `ws jobs` search output, and the page check of `ws jobs --url URL --follow`."""

import re
from datetime import timedelta
from urllib.parse import urlsplit

from jh.jobs_store import name_key, same_company
from jh.timeutil import iso, utc_now

SUMMARY_PREFIX = "sources:"
WARNING_PREFIXES = ("LOGIN NEEDED", "ws:")
SOURCE_HEADER = re.compile(r"==\s*(.+?)\s*==")
JOB_TYPES = ("full time", "part time", "contract", "internship")
NOT_DISCLOSED = "not disclosed"
EXPERIENCE = re.compile(r"\d+(?:\.\d+)?\+?(?:\s*-\s*\d+(?:\.\d+)?)?\s*(?:yrs?|years?)", re.IGNORECASE)
PAY_HINT = re.compile(r"₹|\$|\bLPA\b|\blakhs?\b|\blacs?\b|\bcrores?\b|\d\s*k\b", re.IGNORECASE)
LAKH = re.compile(r"LPA|lakh|\blacs?\b", re.IGNORECASE)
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
GONE_PHRASES = ("no longer available", "no longer on the company's board", "http 404", "http 410", "has been closed", "no longer open", "no longer accepting")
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
SAID_AT_TOP = 500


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


YEARS_ASKED = re.compile(r"(\d{1,2})\s*(?:\+|(?:-|–|to)\s*(\d{1,2}))?\s*\+?\s*(?:years|yrs)", re.IGNORECASE)


def years_asked(description):
    """The experience a posting asks for, from its own words ("5+ years of experience with..."), as the boards write it; None
    when it doesn't say. A number of years counts only next to what it is for: "20 years of innovation" is the company's age."""
    for match in YEARS_ASKED.finditer(description):
        around = description[max(0, match.start() - 60):match.end() + 60].lower()
        low, high = int(match[1]), match[2] and int(match[2])
        if low <= 25 and re.search(r"\bexp\b|experience|required|minimum|at least|background in|hands.on|working (?:in|with|on)", around):
            return f"{low}-{high} years" if high and high > low else f"{low}+ years"
    return None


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
    if LAKH.search(text):
        scale = LAKH_SCALE
    elif re.search(r"\d\s*k\b", text, re.IGNORECASE):
        scale = THOUSAND_SCALE
    else:
        scale = 1
    if "₹" in text or LAKH.search(text):
        currency = "INR"
    elif "$" in text:
        currency = "USD"
    else:
        currency = None
    return {"comp_min": numbers[0] * scale, "comp_max": numbers[-1] * scale, "comp_currency": currency}


def judge_freshness(output, exit_code, url):
    """Whether a job page still looks open. Pure: returns (freshness, reason)."""
    judged = judge_posting(output, exit_code, url)
    return judged["freshness"], judged["reason"]


def judge_posting(output, exit_code, url):
    """Whether a posting is open, and where that was seen: `employer` (its own page or applicant system) or `board`
    (only a job board: the company has no posting we could find). Pure: returns freshness, reason and where."""
    text = output.lower()
    if exit_code != 0:
        gone = next((phrase for phrase in GONE_PHRASES if phrase in text), None)
        return verdict("closed", f'the site says "{gone}"') if gone else verdict("unverified", f"ws exited {exit_code}")
    # a site says so at the top, or on a page with little else; the words deep in a long description are the job's own
    said = text if len(text) < BOARD_MIN_CHARS * 2 else text[:SAID_AT_TOP]
    for phrase in CLOSED_PHRASES:
        if re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", said):
            return verdict("closed", f'page says "{phrase}"')
    own = parse_detail(output)["own"]
    if own and own["status"] == "found" and len(own["description"]) >= ATS_MIN_CHARS:
        return verdict("verified_open", f"the company's own posting is shown: {own['url']}", "employer")
    if on_ats_host(url) and len(output) >= ATS_MIN_CHARS:
        return verdict("verified_open", "an applicant tracking page with content", "employer")
    if on_employer_page(url) and len(output) >= ATS_MIN_CHARS:
        return verdict("verified_open", "the company's own careers page shows its posting", "employer")
    if own and own["status"] in ("unread", "error"):
        return verdict("unverified", f"the company's own posting is at {own['url']} but was not read", "employer")
    if on_host(url, BOARD_HOSTS) and len(output) >= BOARD_MIN_CHARS and "login needed" not in text:
        return verdict("verified_open", "the job board's posting page shows its description", "board")
    return verdict("unverified", "no clear open or closed signal")


def verdict(freshness, reason, where=None):
    return {"freshness": freshness, "reason": reason, "where": where}


def on_ats_host(url):
    return on_host(url, ATS_HOSTS)


# Company-run career sites that sit on the company's own domain, not on an ATS host: (domain, path prefix).
EMPLOYER_PAGES = (("google.com", "/about/careers/"), ("google.com", "/jobs/results/"))


def on_employer_page(url):
    """A company-run careers page, matched on host and path together (`www.google.com/about/careers/...`)."""
    parts = urlsplit(url)
    host, path = parts.hostname or "", parts.path or ""
    host_ok = any(host == domain or host.endswith("." + domain) for domain, _ in EMPLOYER_PAGES)
    return host_ok and any(path.startswith(prefix) for _, prefix in EMPLOYER_PAGES)


def on_host(url, hosts):
    host = urlsplit(url).hostname or ""
    return any(host == known or host.endswith("." + known) for known in hosts)


OWN_HEADER = re.compile(r"^== company's own posting(?: \(found via (.+?)\))? ==$", re.MULTILINE)
FACT_LABEL = re.compile(r"^(?:posted|published|experience|salary|pay)\s*:?\s+", re.IGNORECASE)
REVIEW_SOURCE = re.compile(r"^== (\w+) ==\n(.*?)(?=^== |\Z)", re.MULTILINE | re.DOTALL)
REVIEW_LINE = re.compile(r"^\s*(\d(?:\.\d+)?)/5 \| ([\d,]+)(k?)\+? (?:employee )?(?:reviews|ratings)",
                         re.MULTILINE | re.IGNORECASE)
BREAKDOWN_LINE = re.compile(r"^\s*by (location|role): (.+)$", re.MULTILINE)
BREAKDOWN_ITEM = re.compile(r"^(.*\S)\s+(\d(?:\.\d+)?)\s+\((\d+)\)$")
RECENT_LINE = re.compile(r"^\s*recent: (\d(?:\.\d+)?) \((\d+) months?, (\d+)\)", re.MULTILINE)
ABOUT_LINE = re.compile(r"^\s*about: (.+)$", re.MULTILINE)
URL_LINE = re.compile(r"^\s*(https?://\S+)\s*$", re.MULTILINE)


def parse_detail(text, now=None):
    """One posting from `ws jobs --url URL [--follow]`: title, company, location, facts (experience, pay, posted,
    remote), description, and `own`: the company's own posting when --follow looked for it (None when it did not)."""
    now = now or utc_now()
    header = OWN_HEADER.search(text)
    detail = read_posting(text[:header.start()] if header else text, now)
    detail["own"] = read_own(text[header.end():], header.group(1), now) if header else None
    return detail


def read_posting(text, now):
    """`title · company · location`, fact lines, `skills:`, `url:`, `apply:`, a blank line, then the description."""
    head, _, body = text.strip().partition("\n\n")
    lines = head.splitlines() or [""]
    title, company, location = (lines[0].split(" · ") + ["", "", ""])[:3]
    detail = {"title": title.strip(), "company": company.strip(), "location": location.strip(), "url": None,
              "apply_url": None, "skills": [], "remote": "remote" in location.lower(), "description": body.strip()}
    facts = []
    for line in lines[1:]:
        if line.startswith("url: "):
            detail["url"] = line.removeprefix("url: ").strip()
        elif line.startswith("apply: "):
            detail["apply_url"] = line.removeprefix("apply: ").strip()
        elif line.lower().startswith("skills:"):
            detail["skills"] = [skill.strip() for skill in line[len("skills:"):].split(",") if skill.strip()]
        else:
            facts += [part.strip() for part in line.split(" · ") if part.strip()]
    for fact in facts:
        kind, value = classify_detail(FACT_LABEL.sub("", fact), now)
        if kind in ("exp_text", "posted_at", "comp_text"):
            detail.setdefault(kind, value)
        if "remote" in fact.lower():
            detail["remote"] = True
    detail.update(parse_pay(detail.get("comp_text")))
    return detail


def read_own(text, found_via, now):
    """The company's own posting section: read (`found`), found but not read (`unread`), the read failed (`error`), or
    `not_found`."""
    text = text.strip()
    if found_via is not None:
        return {**read_posting(text, now), "status": "found"}
    first = text.splitlines()[0] if text else ""
    if first.startswith("not found") or not first:
        return {"status": "not_found", "url": None, "reason": first}
    status = "unread" if "Not a system with an open API" in first else "error"
    return {"status": status, "url": first.split(" ", 1)[0], "reason": first}


def parse_reviews(output, company):
    """Every review source's rating of this company from `ws reviews employer NAME`, one dict per source (source,
    rating, reviews, breakdown, about, url). A source's nearest match can be another firm: a result under another
    name is kept only when it is the same company by name (jobs_store.same_company), and its `about` says what name
    the site listed, so the agent can mark it wrong (`jh company rating NAME SOURCE --wrong`)."""
    found = []
    for source, block in REVIEW_SOURCE.findall(output):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        match = REVIEW_LINE.search(block)
        if not (lines and match and same_company(lines[0], company)):
            continue
        count = int(match.group(2).replace(",", "")) * (1000 if match.group(3) else 1)
        about = ABOUT_LINE.search(block)
        listed = "" if name_key(lines[0]) == name_key(company) else f"listed as {lines[0]}"
        url = URL_LINE.search(block)
        found.append({"source": source, "rating": float(match.group(1)), "reviews": count,
                      "breakdown": review_breakdown(block),
                      "about": "; ".join(part for part in (listed, about.group(1) if about else "") if part) or None,
                      "url": url.group(1) if url else None})
    return found


def review_breakdown(block):
    """{"location": [[name, rating, count]], "role": [...], "recent": [rating, count]} from a source's block."""
    breakdown = {}
    for kind, items in BREAKDOWN_LINE.findall(block):
        parsed = [BREAKDOWN_ITEM.match(item.strip()) for item in items.split(" · ")]
        breakdown[kind] = [[m.group(1), float(m.group(2)), int(m.group(3))] for m in parsed if m]
    recent = RECENT_LINE.search(block)
    if recent:
        breakdown["recent"] = [float(recent.group(1)), int(recent.group(3))]
    return breakdown
