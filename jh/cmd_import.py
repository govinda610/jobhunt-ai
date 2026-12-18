"""`jh import linkedin-archive DIR`: a LinkedIn data export folder into the workspace. Contacts and their message
history, applications, saved jobs, followed companies, answers to application questions, and search suggestions.

Every part is optional: a file that is not there is listed under "missing". Message text is read and never stored.
A second import adds no rows.
"""

import csv
import json
import os
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from jh import jobs_store as store
from jh.cmd_people import CONTACT_SELECT, cell, file_day, import_connections, insert_row
from jh.shared import UsageError, open_db, require_workspace
from jh.timeutil import iso, utc_now

ANSWERS_RELATIVE_PATH = Path("profile") / "answers.linkedin.toml"
SOURCE_HISTORY = "linkedin-history"
SOURCE_SAVED = "linkedin-saved"
TIME_FORMATS = ("%Y-%m-%d %H:%M:%S", "%m/%d/%y, %I:%M %p", "%m/%d/%Y, %I:%M %p", "%d %b %Y")
RECRUITER_TITLE = re.compile(r"recruit|talent|sourc|hiring|\bhr\b|human resources|staffing", re.IGNORECASE)
AGENCY_COMPANY = re.compile(r"consult|staffing|recruit|talent|search|placement|hr solutions", re.IGNORECASE)
RECRUITER_TAKES_OVER = ("first-degree", "stranger")  # kinds a recruiter title may replace; a user's choice is kept
KEYWORDS = re.compile(r"keywords=([^,&;]+)")


def parse_utc(text):
    """The moment as a UTC Z stamp, or None when unreadable. Times without a zone are taken as UTC."""
    text = text.strip().removesuffix(" UTC")
    moment = None
    for fmt in TIME_FORMATS:
        try:
            moment = datetime.strptime(text, fmt)
            break
        except ValueError:
            continue
    if moment is None:
        try:
            moment = datetime.fromisoformat(text)
        except ValueError:
            return None
    return iso(moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment)


def profile_key(url):
    """One key per LinkedIn profile: https, no www., no query, no trailing slash. None for no URL."""
    if not url:
        return None
    parts = urlsplit(url.strip())
    host = parts.netloc.lower().removeprefix("www.")
    return urlunsplit(("https", host, parts.path.rstrip("/"), "", ""))


def strength_for(message_count):
    if message_count >= 30:
        return 7
    if message_count >= 10:
        return 6
    if message_count >= 3:
        return 5
    return 4


def recruiter_kind(title, company):
    """recruiter-agency or recruiter-inhouse when the title says recruiter; None otherwise."""
    if not title or not RECRUITER_TITLE.search(title):
        return None
    if company and AGENCY_COMPANY.search(company):
        return "recruiter-agency"
    return "recruiter-inhouse"


def question_answers(text):
    """(question, answer) pairs from 'question:answer | question:answer'; pairs missing either side are skipped."""
    pairs = []
    for part in (text or "").split(" | "):
        question, separator, answer = part.partition(":")
        if separator and question.strip() and answer.strip():
            pairs.append((question.strip(), answer.strip()))
    return pairs


def unique(values):
    return list(dict.fromkeys(value for value in values if value))


def csv_rows(path, marker):
    """Rows as dicts keyed by the header: the header is the first row holding the marker cell."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            table = list(csv.reader(handle))
    except (OSError, UnicodeDecodeError) as error:
        raise UsageError(f"cannot read {path.name}: {error}") from None
    header_at = next((index for index, row in enumerate(table) if marker in [text.strip() for text in row]), None)
    if header_at is None:
        return []
    header = [name.strip() for name in table[header_at]]
    return [dict(zip(header, row)) for row in table[header_at + 1:] if any(row)]


def rows_or_empty(path, marker):
    return [] if path is None else csv_rows(path, marker)


def archive_path(root, name, missing):
    """The file's path, or None when it is not in the export (its name is added to `missing`)."""
    path = root / name
    if path.is_file():
        return path
    missing.append(name)
    return None


def screening_paths(root, missing):
    paths = sorted(root.glob("Job Applicant Saved Screening Question Responses*.csv"))
    if not paths:
        missing.append("Job Applicant Saved Screening Question Responses*.csv")
    return paths


def file_stamp(path):
    return iso(datetime.fromtimestamp(path.stat().st_mtime, timezone.utc))


def saved_answers(path):
    """(when, question, answer) for each saved response. The file's date stands in for when it was answered."""
    stamp = file_stamp(path)
    rows = csv_rows(path, "Question")
    return [(stamp, cell(row, "Question"), cell(row, "Answer")) for row in rows
            if cell(row, "Question") and cell(row, "Answer")]


def write_answers(home, answers):
    """Write the newest answer to each question as TOML (mode 600). Returns how many questions have an answer."""
    latest = {}
    for _, question, answer in sorted(answers, key=lambda entry: entry[0]):
        latest[question] = answer
    if latest:
        lines = ["# From the LinkedIn archive import: merge into answers.toml."]
        lines += [f"{json.dumps(question, ensure_ascii=False)} = {json.dumps(answer, ensure_ascii=False)}"
                  for question, answer in latest.items()]
        path = home / ANSWERS_RELATIVE_PATH
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.chmod(path, 0o600)
    return len(latest)


def message_parties(row):
    """(profile key, profile URL, name) for the sender and each recipient of one message. A name is known for the
    sender, and for the recipient when the message has exactly one."""
    recipient_urls = [url.strip() for url in (cell(row, "RECIPIENT PROFILE URLS") or "").split(",") if url.strip()]
    recipient_name = cell(row, "TO") if len(recipient_urls) == 1 else None
    parties = [(cell(row, "SENDER PROFILE URL"), cell(row, "FROM")), *[(url, recipient_name) for url in recipient_urls]]
    return [(profile_key(url), url, name) for url, name in parties if url]


def people_from_messages(rows):
    """Everyone except the user, by profile key: {key: {url, name, count, last}}. The user is the profile that
    appears in the most messages."""
    messages = []
    for row in rows:
        stamp = parse_utc(cell(row, "DATE") or "")
        if stamp is not None:
            messages.append((stamp, message_parties(row)))
    appearances = Counter(key for _, parties in messages for key in {key for key, _, _ in parties})
    user = appearances.most_common(1)[0][0] if appearances else None
    people = {}
    for stamp, parties in messages:
        for key, url, name in parties:
            if key == user:
                continue
            person = people.setdefault(key, {"url": url, "name": name, "count": 0, "last": stamp})
            person["count"] += 1
            person["last"] = max(person["last"], stamp)
            person["name"] = person["name"] or name
    return people


def message_changes(contact, person):
    """The contact columns that this message history changes. Strength never drops; last contact only moves forward."""
    changes = {
        "strength": max(contact["strength"] or 0, strength_for(person["count"])),
        "last_contact": max(contact["last_contact"] or "", person["last"]),
    }
    kind = recruiter_kind(contact["title"], contact["company"])
    if kind and contact["kind"] in RECRUITER_TAKES_OVER:
        changes["kind"] = kind
    return {column: value for column, value in changes.items() if contact[column] != value}


def save_people(conn, people, now):
    """Add strangers and update known contacts. Returns counts; a second run with the same export changes nothing."""
    contacts = {profile_key(row["profile_url"]): row for row in conn.execute(CONTACT_SELECT) if row["profile_url"]}
    counts = {"new": 0, "updated": 0, "recruiters": 0, "unnamed": 0}
    for key, person in people.items():
        contact = contacts.get(key)
        if contact is None:
            if person["name"] is None:
                counts["unnamed"] += 1
                continue
            insert_row(conn, "contacts", {
                "name": person["name"],
                "kind": "stranger",
                "strength": strength_for(person["count"]),
                "profile_url": person["url"],
                "last_contact": person["last"],
                "created_at": iso(now),
                "updated_at": iso(now),
            })
            counts["new"] += 1
            continue
        changes = message_changes(contact, person)
        if changes:
            store.update_row(conn, "contacts", contact["id"], {**changes, "updated_at": iso(now)})
            counts["updated"] += 1
        if changes.get("kind", "").startswith("recruiter"):
            counts["recruiters"] += 1
    return counts


def add_application(conn, job_id, row, when):
    """Record the application unless the job already has one. Returns True when it was added."""
    if conn.execute("SELECT 1 FROM applications WHERE job_id = ?", (job_id,)).fetchone() is not None:
        return False
    insert_row(conn, "applications", {
        "job_id": job_id,
        "stage": "applied",
        "channel": "linkedin",
        "resume_variant": cell(row, "Resume Name"),
        "created_at": when,
        "updated_at": when,
    })
    store.update_row(conn, "jobs", job_id, {"status": "applied"})
    return True


def import_applications(conn, rows, answers):
    """Each row is a job and an application. Its questions and answers are added to `answers`."""
    counts = {"new": 0, "skipped": 0}
    for row in rows:
        url, title = cell(row, "Job Url"), cell(row, "Job Title")
        when = parse_utc(cell(row, "Application Date") or "")
        if not (url and title and when):
            counts["skipped"] += 1
            continue
        job_id, _ = store.upsert_job(conn, url, title=title, company=cell(row, "Company Name"), source=SOURCE_HISTORY)
        pairs = question_answers(cell(row, "Question And Answers"))
        answers.extend((when, question, answer) for question, answer in pairs)
        if add_application(conn, job_id, row, when):
            counts["new"] += 1
    return counts


def import_saved_jobs(conn, rows):
    """Each saved job becomes a job labelled +1, unless it already has a label."""
    counts = {"new": 0, "skipped": 0}
    for row in rows:
        url, title = cell(row, "Job Url"), cell(row, "Job Title")
        if not (url and title):
            counts["skipped"] += 1
            continue
        job_id, created = store.upsert_job(conn, url, title=title, company=cell(row, "Company Name"),
                                           source=SOURCE_SAVED)
        conn.execute("UPDATE jobs SET label = 1 WHERE id = ? AND label IS NULL", (job_id,))
        if created:
            counts["new"] += 1
    return counts


def import_follows(conn, rows, now):
    """Followed companies that jh only knew as discovered become watching. Returns how many changed."""
    changed = 0
    for row in rows:
        name = cell(row, "Organization")
        if name is None:
            continue
        company_id = store.upsert_company(conn, name)
        cursor = conn.execute(
            "UPDATE companies SET tier = 'watching', updated_at = ?"
            " WHERE id = ? AND (tier = 'discovered' OR tier IS NULL)",
            (iso(now), company_id),
        )
        changed += cursor.rowcount
    return changed


def suggestions(alert_rows, preference_rows):
    """Search ideas for the onboarding skill: roles and locations from preferences, keywords from saved alerts."""
    keywords = []
    for row in alert_rows:
        match = KEYWORDS.search(cell(row, "QUERY_CONTEXT") or "")
        if match:
            keywords.append(match.group(1).strip())
    return {
        "roles": split_values(preference_rows, "Job Titles"),
        "locations": split_values(preference_rows, "Locations"),
        "keywords": unique(keywords),
    }


def split_values(rows, column):
    """Values from ' | '-separated cells, each once, in file order."""
    return unique(value.strip() for row in rows for value in (cell(row, column) or "").split(" | "))


def count_invitations(rows):
    directions = [(cell(row, "Direction") or "").upper() for row in rows]
    return directions.count("OUTGOING"), directions.count("INCOMING")


def cmd_import_linkedin_archive(args):
    home = require_workspace(args)
    root = args.directory
    if not root.is_dir():
        raise UsageError(f"not a folder: {root}")
    now = utc_now()
    missing = []
    answers = []
    result = {}
    with open_db(home) as conn:
        connections = archive_path(root, "Connections.csv", missing)
        if connections is not None:
            result["connections"] = import_connections(conn, connections, file_day(connections))

        messages = archive_path(root, "messages.csv", missing)
        if messages is not None:
            result["messages"] = save_people(conn, people_from_messages(csv_rows(messages, "CONVERSATION ID")), now)

        applications = archive_path(root, "Jobs/Job Applications.csv", missing)
        if applications is not None:
            result["applications"] = import_applications(conn, csv_rows(applications, "Application Date"), answers)

        saved_jobs = archive_path(root, "Jobs/Saved Jobs.csv", missing)
        if saved_jobs is not None:
            result["saved_jobs"] = import_saved_jobs(conn, csv_rows(saved_jobs, "Saved Date"))

        follows = archive_path(root, "Company Follows.csv", missing)
        if follows is not None:
            result["companies_watched"] = import_follows(conn, csv_rows(follows, "Organization"), now)

        invitations = archive_path(root, "Invitations.csv", missing)
        if invitations is not None:
            sent, received = count_invitations(csv_rows(invitations, "Direction"))
            result["invitations_sent"] = sent
            result["invitations_received"] = received

    for path in screening_paths(root, missing):
        answers.extend(saved_answers(path))
    saved_answer_file = archive_path(root, "Jobs/Job Applicant Saved Answers.csv", missing)
    if saved_answer_file is not None:
        answers.extend(saved_answers(saved_answer_file))
    result["answers"] = write_answers(home, answers)

    alerts = archive_path(root, "SavedJobAlerts.csv", missing)
    preferences = archive_path(root, "Jobs/Job Seeker Preferences.csv", missing)
    result["suggestions"] = suggestions(rows_or_empty(alerts, "ALERT_PARAMETERS"),
                                        rows_or_empty(preferences, "Locations"))
    result["missing"] = missing
    return result


def register(commands, common):
    sources = commands.add_parser("import", help="bring an export into the workspace").add_subparsers(
        dest="source", required=True)
    archive = sources.add_parser("linkedin-archive", parents=[common], help="a LinkedIn data export folder")
    archive.add_argument("directory", type=Path, metavar="DIR")
    archive.set_defaults(handler=cmd_import_linkedin_archive)
