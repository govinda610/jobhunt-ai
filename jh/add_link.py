"""A job the person found themselves: its link becomes a job like any other, read and scored at once. What takes minutes
(the employer's ratings, the company's own posting, the judgment) comes after it, as for every job: vetting.enrich_job."""

import re
from urllib.parse import parse_qs, urlsplit

from jh import jobs_store as store
from jh import tally, vetting, wsparse
from jh.shared import UsageError, open_db

ADDRESS = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
NOTHING_THERE = "(no description found on the page)"  # what ws prints for a page without a posting


class Unreadable(UsageError):
    """The page would not say what the job is; its text can still be pasted."""


def job_link(text):
    """The first web address in a text, spelled as the boards' own search results spell it, so a link copied from a list or
    shared from a phone finds the job that is already here. None when there is no address."""
    found = ADDRESS.search(text or "")
    if not found:
        return None
    url = found[0].rstrip(".,;)")
    parts = urlsplit(url)
    host, asked = (parts.hostname or "").lower(), parse_qs(parts.query)
    if host.endswith("linkedin.com"):
        number = asked.get("currentJobId", [None])[0] or next(iter(re.findall(r"/jobs/view/(?:[^/]*-)?(\d+)", parts.path)), None)
        return f"https://www.linkedin.com/jobs/view/{number}" if number else url
    if "indeed." in host and (asked.get("jk") or asked.get("vjk")):
        return f"https://{host}/viewjob?jk={(asked.get('jk') or asked['vjk'])[0]}"
    if host.endswith("naukri.com"):
        return url.partition("?")[0]
    return url


def known_job(conn, url):
    """The id of the job at this address: where it was found, or the company's own posting of it."""
    row = conn.execute("SELECT id FROM jobs WHERE canonical_url = ? UNION ALL SELECT id FROM jobs WHERE employer_url IN (?, ?)",
                       (store.normalize_url(url), url, store.normalize_url(url))).fetchone()
    return row and row["id"]


def add_link(home, text, now, page=None, source=None):
    """{id, created}. `page`: what the posting says ({title, company, location, description}) when the person pasted it
    because the link would not open."""
    url = job_link(text)
    if not url:
        raise UsageError("there is no web address in that")
    with open_db(home) as conn:
        known = known_job(conn, url)
    if known:
        return {"id": known, "created": False}
    if page:
        judged = wsparse.verdict("verified_open", "the person has it open", "board")
    else:
        judged, page, problem = vetting.read_page(url, now)
        if judged["freshness"] == "closed":
            raise UsageError(f"that job is closed: the {judged['reason'].removeprefix('the ')}")
        if problem or not page["title"] or NOTHING_THERE in page["description"]:
            raise Unreadable(problem or "the page doesn't show a posting")
        url = job_link(page["url"]) or url  # where a short link led
        if judged["freshness"] == "unverified" and len(page["description"]) >= wsparse.ATS_MIN_CHARS:
            judged = wsparse.verdict("verified_open", "the page shows the whole posting", "board")  # a site we don't know, often the company's own
    search, groups = vetting.scoring_inputs(home)
    with open_db(home) as conn:
        known = known_job(conn, url)
        job_id, created = (known, False) if known else store.upsert_job(conn, url, title=page["title"], company=page.get("company") or None, source=source, location=page.get("location") or None)
        if created:
            vetting.store_posting(conn, vetting.job_with_company(conn, job_id), judged, page, {}, now)
            tally.add(conn, now, read=1)
            vetting.score_job(conn, job_id, search, now, groups)
    return {"id": job_id, "created": created}
