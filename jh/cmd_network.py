"""`jh network`: who to write to next, and why. The person's own connections at companies that are hiring for them come first, then
people who posted a fitting opening, then jobs where nobody is known yet, then useful people gone quiet. Only a list: the
network routine reads each person's profile, drafts the words and asks for a yes (people skill)."""

import re
from datetime import timedelta

from jh import act, remote
from jh import jobs_store as store
from jh import prefs as preferences
from jh import vetting
from jh.cmd_people import CONTACT_SELECT, referral_key
from jh.shared import open_db, require_workspace
from jh.timeutil import iso, utc_now

QUIET_DAYS = 45      # somebody asked or written to in this time is left alone
POST_DAYS = 10
REVIVE_DAYS = 90
SAME_FIELD = re.compile(r"\b(ai|ml|data|machine learning|analytics|scientist|research|nlp|llm|genai)\b", re.IGNORECASE)
LEADS = re.compile(r"\b(head|director|vp|vice president|manager|lead|principal|founder|partner|chief|cto|ceo)\b", re.IGNORECASE)
RECRUITS = re.compile(r"\b(recruit\w*|talent|hiring|sourc\w+|human resources|hr)\b", re.IGNORECASE)


def cmd_network(args):
    return who_next(require_workspace(args), args.limit, args.find)


def who_next(home, many=10, find=5):
    now = utc_now()
    bar = preferences.load(home)["search"]["fit_bar"]
    jobs = sorted((job for job in vetting.jobs_with_gaps(home, now) if job["status"] in ("new", "shortlisted") and (job["fit"] or 0) >= bar and job["company_id"]), key=lambda job: (bool(job["missing"]), -job["fit"]))
    with open_db(home) as conn:
        requests = remote.call("list")["events"] if remote.on() else act.list_events(conn)["events"]
        busy = asked_lately(requests, now)
        asks, unknown = at_hiring_companies(conn, jobs, busy)
        posters = who_posted(conn, now, busy, bar)
        quiet = gone_quiet(conn, now, busy)
    open_now = sum(event["state"] == "proposed" and event["kind"] != "apply" and (event["expires_at"] or "9") > iso(now) for event in requests)
    plan = [*asks[:max(1, many // 2)], *posters[:max(1, many // 3)]]
    plan += [*asks[many // 2:], *posters[many // 3:], *quiet][:max(0, many - len(plan) - 2)]
    return {"waiting_for_a_yes": open_now, "write_to": plan[:many], "nobody_known": unknown[:find],
            "totals": {"connections_at_hiring_companies": len(asks), "posters": len(posters), "gone_quiet": len(quiet), "companies_with_nobody": len(unknown)}}


def asked_lately(requests, now):
    """The contacts with a request in the last weeks: waiting, sent or turned down. One that ran out of time does not count."""
    since = iso(now - timedelta(days=QUIET_DAYS))
    return {int(event["target"].split(":")[1]) for event in requests if re.fullmatch(r"contact:\d+", event["target"] or "") and event["created_at"] > since
            and (event["state"] in ("approved", "done", "rejected") or (event["state"] == "proposed" and (event["expires_at"] or "9") > iso(now)))}


def usefulness(contact, company_id):
    """The best person to ask: known well first, then someone in the field or who hires, then rank."""
    title = contact["title"] or ""
    points = 3 * bool(SAME_FIELD.search(title)) + 3 * bool(RECRUITS.search(title)) + 2 * bool(LEADS.search(title)) + (contact["strength"] or 0) / 2 + 2 * (contact["last_contact"] is not None)
    return (-points, *referral_key(contact, company_id))


def person(contact):
    return {"contact": contact["id"], "name": contact["name"], "title": contact["title"], "company": contact["company"], "connected": contact["connected"], "profile": contact["profile_url"], "last_contact": contact["last_contact"]}


def at_hiring_companies(conn, jobs, busy):
    """(asks, companies where nobody is known): one connection for each hiring company, for its best job."""
    parents = {row["id"]: row["parent_id"] for row in conn.execute("SELECT id, parent_id FROM companies")}
    connections = {}
    for row in conn.execute(f"{CONTACT_SELECT} WHERE c.company_id IS NOT NULL AND c.do_not_contact = 0 AND c.connected = 'yes'"):
        connections.setdefault(store.root_of(parents, row["company_id"]), []).append(dict(row))
    asks, unknown, done = [], [], set()
    for job in jobs:
        group = store.root_of(parents, job["company_id"])
        if group in done:
            continue
        done.add(group)
        known = connections.get(group, [])
        about = {"job": job["id"], "job_title": job["title"], "job_company": job["company"], "fit": job["fit"], "checked": not job["missing"]}
        if not known:
            unknown.append(about)
        elif not any(contact["id"] in busy for contact in known):  # one person a company at a time
            best = min(known, key=lambda contact: usefulness(contact, job["company_id"]))
            asks.append({"do": "ask for a referral" if not job["missing"] else "ask what the team is like, and for a referral if it is open", "kind": "referral_ask", **person(best), **about, "others_there": len(known) - 1})
    return asks, unknown


def who_posted(conn, now, busy, bar):
    """People who posted a fitting opening lately: the ones who hire for exactly this work."""
    found = {}
    rows = conn.execute("SELECT id, title, fit, description, canonical_url FROM jobs WHERE sources LIKE '%linkedin-post%' AND first_seen > ? AND fit >= ? AND status IN ('new', 'shortlisted') ORDER BY fit DESC",
                        (iso(now - timedelta(days=POST_DAYS)), bar - vetting.NEAR_BAR)).fetchall()
    for job in rows:
        said = re.search(r"\nPosted by (.+?), ", job["description"] or "")
        contact = said and conn.execute(f"{CONTACT_SELECT} WHERE c.name = ? AND c.do_not_contact = 0 ORDER BY c.created_at DESC", (said[1],)).fetchone()
        if contact and contact["id"] not in busy and contact["id"] not in found and contact["connected"] != "pending":
            known = contact["connected"] == "yes"
            found[contact["id"]] = {"do": "write to them about their post" if known else "connect, naming their post", "kind": "first_message_known" if known else "connect", **person(contact), "job": job["id"], "job_title": job["title"], "fit": job["fit"]}
    return [*found.values()]


def gone_quiet(conn, now, busy):
    """Connections who hire or lead at companies the person wants, not written to for months."""
    rows = conn.execute(f"{CONTACT_SELECT} WHERE c.connected = 'yes' AND c.do_not_contact = 0 AND co.tier IN ('target', 'watching') AND (c.last_contact IS NULL OR c.last_contact < ?)", (iso(now - timedelta(days=REVIVE_DAYS)),)).fetchall()
    useful = [row for row in rows if row["id"] not in busy and (RECRUITS.search(row["title"] or "") or (LEADS.search(row["title"] or "") and SAME_FIELD.search(row["title"] or "")))]
    return [{"do": "say hello, with one real reason", "kind": "first_message_known", **person(row)} for row in sorted(useful, key=lambda row: usefulness(row, row["company_id"]))]


def register(commands, common):
    network = commands.add_parser("network", parents=[common], help="who to write to next: connections at hiring companies, people who posted, people gone quiet")
    network.add_argument("--limit", type=int, default=10, help="people to list (default 10)")
    network.add_argument("--find", type=int, default=5, help="jobs to list where nobody is known yet (default 5)")
    network.set_defaults(handler=cmd_network)
