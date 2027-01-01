"""Somebody inside before a cold application: who the person knows at a job's company, what was asked of them, and whether an application should wait for the answer.

A referred application gets to an interview far more often than a cold one (Ashby, 38 million applications: 40 against 3 in a hundred; part of that is who gets referred). People met once
or long ago help more than close friends and strangers (Rajkumar et al., Science 2022). So: ask first, give it some days, then apply anyway. Nothing here sends or decides; the person does."""

import json
import re
from datetime import timedelta

from jh import act, remote
from jh import jobs_store as store
from jh.cmd_people import CONTACT_SELECT, referral_key
from jh.timeutil import iso, parse

WAIT = timedelta(days=5)     # an ask has this long before the application goes without it
AGING = timedelta(days=21)   # an opening this old may close any day: apply now, and ask beside it
LATELY = timedelta(days=45)  # somebody asked or written to in this time is left alone
ASKS = ("referral_ask", "first_message_known", "message", "follow_up")
MET = {"ex-colleague": "you worked together", "alumni": "you studied at the same place"}
SAME_FIELD = re.compile(r"\b(ai|ml|data|machine learning|analytics|scientist|research|nlp|llm|genai)\b", re.IGNORECASE)
RECRUITS = re.compile(r"\b(recruit\w*|talent|hiring|sourc\w+|human resources|hr)\b", re.IGNORECASE)
SENIOR = re.compile(r"\b(lead|manager|principal|staff|senior|sr)\b", re.IGNORECASE)


def requests_of(conn):
    events = remote.call("list")["events"] if remote.on() else act.list_events(conn)["events"]
    return [{**event, "card": event["card"] if isinstance(event.get("card"), dict) else json.loads(event.get("card") or "{}")} for event in events]


def usefulness(contact, company_id):
    """The best person to ask comes first: whoever knows the person at all (worked or studied together, wrote to each other, however long ago), then who can judge the work or hires, then a
    place in the company from which a referral is a small thing. A director nobody ever wrote to is the last one to ask, not the first."""
    title = contact["title"] or ""
    met = 4 * (contact["kind"] in MET) + 3 * (contact["last_contact"] is not None) + max(0, (contact["strength"] or 0) - 3)
    return (-(met + 2 * bool(SAME_FIELD.search(title)) + 2 * bool(RECRUITS.search(title)) + bool(SENIOR.search(title))), *referral_key(contact, company_id))


def known_at(conn):
    """A function: company -> how many people the person is connected to in its whole group."""
    parents = {row["id"]: row["parent_id"] for row in conn.execute("SELECT id, parent_id FROM companies")}
    counts = {}
    for row in conn.execute("SELECT company_id, COUNT(*) AS n FROM contacts WHERE company_id IS NOT NULL AND connected = 'yes' AND do_not_contact = 0 GROUP BY company_id"):
        group = store.root_of(parents, row["company_id"])
        counts[group] = counts.get(group, 0) + row["n"]
    return lambda company_id: counts.get(store.root_of(parents, company_id), 0) if company_id else 0


def why_them(contact):
    """What to go by, in the person's words."""
    title = contact["title"] or ""
    known = MET.get(contact["kind"]) or (f"you last wrote in {contact['last_contact'][:4]}" if contact["last_contact"] else "connected, never wrote" if contact["connected"] == "yes" else "not connected")
    return ", ".join([known, *(["hires people"] if RECRUITS.search(title) else ["same field"] if SAME_FIELD.search(title) else [])])


def standing(conn, job_id, requests, now):
    """{"advice": ask | yours | wait | answered | go, "inside": the best people to ask, "more", "asked", "until", "aging"}.
    ask: they know somebody and asked nobody. yours: an ask waits for the person's own yes. wait: asked, until `until`. answered: they wrote back. go: nobody is known, or nobody answered."""
    job = store.get_row(conn, "jobs", job_id, "job")
    found = {"advice": "go", "inside": [], "more": 0, "asked": None, "until": None, "aging": bool(job["posted_at"] and parse(job["posted_at"]) < now - AGING)}
    if job["company_id"] is None:
        return found
    ids = [row["id"] for row in store.group_of(conn, job["company_id"])[1]]
    people = {row["id"]: dict(row) for row in conn.execute(f"{CONTACT_SELECT} WHERE c.company_id IN ({', '.join('?' for _ in ids)}) AND c.do_not_contact = 0", ids)}
    known = sorted((one for one in people.values() if one["connected"] == "yes"), key=lambda one: usefulness(one, job["company_id"]))
    found |= {"inside": [{"contact": one["id"], "name": one["name"], "title": one["title"], "why": why_them(one)} for one in known[:3]], "more": max(0, len(known) - 3)}
    asked = last_ask(requests, people, now)
    if asked is None:
        return {**found, "advice": "ask" if known else "go"}
    contact = int(asked["target"].split(":")[1])
    sent = asked["done_at"] or asked["approved_at"]
    found["asked"] = {"id": asked["id"], "contact": contact, "name": people[contact]["name"], "state": asked["state"], "at": sent or asked["created_at"]}
    if asked["state"] == "proposed":
        return {**found, "advice": "yours"}
    if asked["state"] == "rejected":  # not this one; somebody else there may still be right
        return {**found, "advice": "ask" if any(one["id"] != contact for one in known) else "go", "inside": [one for one in found["inside"] if one["contact"] != contact]}
    if conn.execute("SELECT 1 FROM events WHERE kind = 'reply' AND target = ? AND created_at > ?", (asked["target"], sent)).fetchone():
        return {**found, "advice": "answered"}
    until = parse(sent) + WAIT
    return {**found, "advice": "wait" if until > now else "go", "until": iso(until)}


def last_ask(requests, people, now):
    """The newest request to write to one of these people: a live one before one they turned down."""
    since = iso(now - LATELY)
    theirs = [one for one in requests if one["kind"] in ASKS and re.fullmatch(r"contact:\d+", one["target"] or "") and int(one["target"].split(":")[1]) in people and one["created_at"] > since
              and (one["state"] in ("approved", "done", "rejected") or (one["state"] == "proposed" and (one["expires_at"] or "9") > iso(now)))]
    return max(theirs, key=lambda one: (one["state"] != "rejected", one["created_at"]), default=None)
