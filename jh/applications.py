"""Where each application stands, how it got there and what comes next. Every change is an event on `app:ID` that keeps its day,
where it is known from (their mail, the portal, the person, the agent) and what it replaced, so a wrong guess can be undone."""

import json
import re
from datetime import timedelta

from jh import act
from jh import jobs_store as store
from jh.shared import UsageError
from jh.timeutil import iso, parse, utc_now

FORWARD = ("preparing", "applied", "seen", "screening", "assessment", "interview", "offer")
CLOSED = ("accepted", "rejected", "withdrawn", "ghosted")
ANSWERS = ("screening", "assessment", "interview", "offer", "accepted", "rejected")
ELSEWHERE = "applied-elsewhere"  # the source of a job the person applied to themselves
ANSWER_KINDS = ("reply", "interview_invite", "assessment", "offer", "rejection")  # logged by hand with jh act log
SOURCES = ("mail", "portal", "person", "agent")
WHEN = {"screening": "interview_at", "interview": "interview_at", "assessment": "assessment_due", "offer": "offer_expires"}
FOLLOW_UP_DAYS = 3
QUIET_DAYS = {"applied": 21, "seen": 21, "screening": 14, "assessment": 14, "interview": 14}  # then silence is worth a word
PAST_DAYS = 60  # and after this an application nobody ever answered is history
JUST_BEFORE = timedelta(hours=2)  # a talk that started this lately is still the next step


# ---------------------------------------------------------------- finding and making one

def words_of(title):
    return " ".join(re.findall(r"[^\W_]+", (title or "").lower()))


def at_company(conn, company):
    """Every application at this company, newest first."""
    rows = conn.execute("""SELECT a.*, j.title, j.canonical_url, c.name AS company FROM applications a JOIN jobs j ON j.id = a.job_id
                           JOIN companies c ON c.id = j.company_id ORDER BY a.id DESC""").fetchall()
    return [row for row in rows if store.same_company(row["company"], company)]


def job_for(conn, company, title, url):
    """(the job applied to, whether it is new here): by its address, else by its title at the company, else made now."""
    if url:
        known = conn.execute("SELECT id FROM jobs WHERE canonical_url = ?", (store.normalize_url(url),)).fetchone()
        if known:
            return known["id"], False
    if company:
        rows = conn.execute("SELECT j.id, j.title, c.name FROM jobs j JOIN companies c ON c.id = j.company_id WHERE c.name_key LIKE ? ORDER BY j.fit DESC, j.id DESC",
                            (f"{store.name_key(company).split()[0]}%",)).fetchall()
        for row in rows:
            if words_of(row["title"]) == words_of(title) and store.same_company(row["name"], company):
                return row["id"], False
    if url:
        return store.upsert_job(conn, url, title=title, company=company, source=ELSEWHERE)
    return store.insert_job(conn, None, title, company, ELSEWHERE, None, {}, iso(utc_now())), True


def add(conn, company, title, source, stage="applied", url=None, by=None, **how):
    """An application jh did not make itself. One that is there already only gets the news."""
    if not (title or "").strip():
        raise UsageError("which job? give its title")
    job_id, new_job = job_for(conn, company, title.strip(), url)
    row = conn.execute("SELECT id FROM applications WHERE job_id = ?", (job_id,)).fetchone()
    if row:
        return {"id": row["id"], "job": job_id, "created": False, **record(conn, row["id"], stage, source, by=by, **how)}
    if how.get("mail"):
        refuse_if_undone(conn, how["mail"]["id"])
    before = conn.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()["status"]
    now = iso(utc_now())
    app_id = conn.execute("INSERT INTO applications (job_id, created_at, updated_at) VALUES (?, ?, ?)", (job_id, now, now)).lastrowid
    made = {"job_was": "archived" if new_job else before}
    return {"id": app_id, "job": job_id, "created": True, **record(conn, app_id, stage, source, by=by or "person", made=made, **how)}


def sent(conn, job_id, by):
    """The application to this job just went out."""
    row = conn.execute("SELECT id, stage FROM applications WHERE job_id = ?", (job_id,)).fetchone()
    now = iso(utc_now())
    app_id = row["id"] if row else conn.execute("INSERT INTO applications (job_id, created_at, updated_at) VALUES (?, ?, ?)", (job_id, now, now)).lastrowid
    return {"id": app_id, **(record(conn, app_id, "applied", by, by=by) if not row or row["stage"] == "preparing" else {})}


def unsent(conn, job_id):
    """It did not go out after all: what `sent` wrote down is taken back, unless something happened since."""
    row = conn.execute("SELECT id FROM applications WHERE job_id = ?", (job_id,)).fetchone()
    last = row and conn.execute("SELECT * FROM events WHERE target = ? AND kind = 'app_stage' AND state = 'logged' ORDER BY id DESC", (f"app:{row['id']}",)).fetchone()
    return undo(conn, last["id"]) if last and json.loads(last["card"])["stage"] == "applied" else {"id": row and row["id"]}


# ---------------------------------------------------------------- what happens to it

def record(conn, app_id, stage, source, at=None, when=None, note=None, mail=None, by=None, made=None, talk=None):
    """Something happened to an application. `at`: the moment it happened; `when`: the interview, the deadline or the offer's end;
    `mail`: {id, thread, subject, from} of the mail that says so; `talk`: how an interview went (jh/rounds.py), the day to follow
    up included."""
    app = store.get_row(conn, "applications", app_id, "application")
    now = iso(utc_now())
    at = min(at or now, now)
    if stage not in store.STAGES or source not in SOURCES:
        raise UsageError(f"stage is one of {', '.join(store.STAGES)}; it is known from one of {', '.join(SOURCES)}")
    if when and stage not in WHEN:
        raise UsageError(f"{stage} has no date of its own: only {', '.join(WHEN)} do")
    key = mail and f"mail:{mail['id']}:{stage}"
    if mail:
        refuse_if_undone(conn, mail["id"])
        known = conn.execute("SELECT id FROM events WHERE idem_key = ?", (key,)).fetchone()
        if known:
            return {"event": known["id"], "stage": app["stage"], "existing": True}
        said = last_word(conn, app_id)
        if said and said["at"] > at:
            raise act.Refused(f"the person set application {app_id} to {said['stage']} on {said['at'][:10]}, after this mail came")
    changes = changes_for(app, stage, source, at, when, by)
    if talk:  # it is over: what was dated for it goes, and their answer is waited for
        changes = {"interview_at": None, "next_action_at": None if stage in CLOSED or when else talk["follow_up"], **changes}
    new = changes.get("stage", app["stage"])
    card = {"from": source, "at": at, "stage": stage, "was": app["stage"], "before": {column: app[column] for column in changes}}
    card |= {name: value for name, value in (("when", when), ("note", note), ("mail", mail), ("made", made), ("talk", talk)) if value}
    event_id = act.insert_event(conn, {"created_at": now, "direction": "in", "kind": "app_stage", "target": f"app:{app_id}", "state": "logged",
                                       "summary": f"{app['stage']} -> {stage}" + (f": {note}" if note else ""), "card": json.dumps(card, ensure_ascii=False), "idem_key": key})
    store.update_row(conn, "applications", app_id, {**changes, "updated_at": now})
    if new != "preparing":
        store.update_row(conn, "jobs", app["job_id"], {"status": "applied"})
    elif app["stage"] != "preparing":
        store.update_row(conn, "jobs", app["job_id"], {"status": "applying"})
    return {"event": event_id, "stage": new}


def changes_for(app, stage, source, at, when, by):
    """The columns this news changes."""
    changes = {}
    old_news = source != "person" and stage in ("applied", "seen") and app["stage"] != "ghosted" and (app["stage"] not in FORWARD or FORWARD.index(app["stage"]) > FORWARD.index(stage))
    if stage != app["stage"] and not old_news:  # a receipt or "viewed" that comes late never pushes it back
        changes["stage"] = stage
    if changes.get("stage") == "preparing":  # it was never finished: nothing was sent, nobody is asked for an answer
        changes |= {"applied_at": None, "next_action_at": None}
    if stage != "preparing" and not app["applied_at"]:
        changes |= {"applied_at": at, "sent_by": by or ("person" if source == "person" else "agent")}
    elif by and by != app["sent_by"]:
        changes["sent_by"] = by
    if stage == "seen" and not app["seen_at"]:
        changes["seen_at"] = at
    if when:
        changes[WHEN[stage]] = when
    elif changes.get("stage") in ("screening", "interview"):
        changes["interview_at"] = None  # the time of an earlier talk, or of one that was called off
    if changes.get("stage") == "applied":
        follow_up = iso(parse(at) + timedelta(days=FOLLOW_UP_DAYS))
        changes["next_action_at"] = follow_up if follow_up > iso(utc_now()) else None
    if changes.get("stage") in ANSWERS:
        changes["next_action_at"] = None  # it was for their silence
    if changes.get("stage") in CLOSED:
        changes |= {"next_action_at": None, "assessment_due": None, "interview_at": None}
    elif changes.get("stage") in ("interview", "offer"):
        changes["assessment_due"] = None
    return changes


def refuse_if_undone(conn, mail_id):
    if conn.execute("SELECT 1 FROM events WHERE idem_key LIKE ? AND state = 'rejected'", (f"mail:{mail_id}:%",)).fetchone():
        raise act.Refused("the person took back what was read from this mail: leave it")


def last_word(conn, app_id):
    """The last stage the person set themselves."""
    return next((item for item in history(conn, app_id) if item["kind"] == "app_stage" and item["from"] == "person"), None)


def note(conn, app_id, text, source="person"):
    store.get_row(conn, "applications", app_id, "application")
    now = iso(utc_now())
    event_id = act.insert_event(conn, {"created_at": now, "direction": "in", "kind": "app_note", "target": f"app:{app_id}", "state": "logged", "summary": text,
                                       "card": json.dumps({"from": source, "at": now, "note": text}, ensure_ascii=False)})
    store.update_row(conn, "applications", app_id, {"updated_at": now})
    return {"id": app_id, "event": event_id}


def undo(conn, event_id):
    """That was wrong: everything is as it was before. A note simply goes. An application made from a wrong guess goes too."""
    event = act.get_event(conn, event_id)
    card = json.loads(event["card"] or "{}")
    if event["state"] != "logged" or not (event["kind"] == "app_note" or "before" in card):
        raise act.Refused(f"event {event_id} can't be undone")
    app_id = int(event["target"].removeprefix("app:"))
    if event["kind"] == "app_stage":
        last = conn.execute("SELECT MAX(id) FROM events WHERE target = ? AND kind = 'app_stage' AND state = 'logged'", (event["target"],)).fetchone()[0]
        if last != event_id:
            raise act.Refused("something newer happened since: undo that first")
    act.move(conn, event_id, "logged", {"state": "rejected"})
    if "made" in card:
        job_id = store.get_row(conn, "applications", app_id, "application")["job_id"]
        conn.execute("UPDATE events SET target = ? WHERE target = ?", (f"job:{job_id}", event["target"]))  # the number may be used again
        conn.execute("DELETE FROM applications WHERE id = ?", (app_id,))
        store.update_row(conn, "jobs", job_id, {"status": card["made"]["job_was"]})
        return {"id": app_id, "gone": True}
    store.update_row(conn, "applications", app_id, {**card.get("before", {}), "updated_at": iso(utc_now())})
    if card.get("before", {}).get("stage", "preparing") != "preparing":
        store.update_row(conn, "jobs", store.get_row(conn, "applications", app_id, "application")["job_id"], {"status": "applied"})
    return {"id": app_id, "gone": False, **({"file": card["talk"]["file"]} if card.get("talk") else {})}


# ---------------------------------------------------------------- reading it

def told(event):
    """An event on an application in one shape, the old ones (words only) included."""
    card = json.loads(event["card"] or "{}")
    stage = card.get("stage") or (re.sub(r"^\w+ -> (\w+).*", r"\1", event["summary"] or "", flags=re.DOTALL) if event["kind"] == "app_stage" else None)
    words = card.get("note") or ((event["summary"] or "").partition(": ")[2] if event["kind"] == "app_stage" else event["summary"])
    return {"id": event["id"], "kind": event["kind"], "at": card.get("at") or event["created_at"], "from": card.get("from") or "agent", "stage": stage, "note": words or None,
            "when": card.get("when"), "mail": card.get("mail"), "talk": card.get("talk"), "can_undo": "before" in card or event["kind"] == "app_note"}


def history(conn, app_id):
    """What happened to one application, newest first."""
    rows = conn.execute("SELECT * FROM events WHERE target = ? AND state = 'logged' ORDER BY id DESC", (f"app:{app_id}",)).fetchall()
    return sorted((told(row) for row in rows), key=lambda item: item["at"], reverse=True)


def is_answer(item):
    return item["stage"] in ANSWERS or item["kind"] in ANSWER_KINDS


def until(moment):
    """The end of a date: midnight stands for a day whose hour nobody said, and that day is not over at midnight."""
    return moment.replace("T00:00:00Z", "T23:59:59Z")


def next_step(app, now):
    """The one thing that comes next, with its date, or None: then it is their turn."""
    stage = app["stage"]
    if stage in CLOSED:
        return None
    if stage == "offer" and app["offer_expires"]:
        return {"what": "offer", "at": app["offer_expires"]}
    if stage in ("screening", "interview") and app["interview_at"]:
        return {"what": "interview" if until(app["interview_at"]) >= iso(now - JUST_BEFORE) else "how_was_it", "at": app["interview_at"]}
    if app["assessment_due"] and stage in ("screening", "assessment"):
        return {"what": "assessment", "at": app["assessment_due"]}
    if app["next_action_at"] and stage != "preparing":
        return {"what": "follow_up", "at": app["next_action_at"]}
    return None


def silence(app, last_at, coming, now):
    """None, quiet (time to say so) or past (never answered, long ago)."""
    limit = QUIET_DAYS.get(app["stage"])
    if not limit or (coming and coming["what"] in ("interview", "assessment") and until(coming["at"]) >= iso(now)):
        return None
    days = (now - parse(max(last_at, app["interview_at"] or "", app["assessment_due"] or ""))).days
    return "past" if days >= PAST_DAYS else "quiet" if days >= limit else None


def overview(conn, now=None):
    """Every application in a short row: its stage, when and by whom it was sent, the last news, the next step."""
    now = now or utc_now()
    events = {}
    for event in conn.execute("SELECT * FROM events WHERE target >= 'app:' AND target < 'app;' AND state = 'logged' ORDER BY id"):
        events.setdefault(int(event["target"][4:]), []).append(told(event))
    rows = conn.execute("""SELECT a.*, j.title, j.canonical_url, j.location, j.company_id, c.name AS company FROM applications a JOIN jobs j ON j.id = a.job_id
                           LEFT JOIN companies c ON c.id = j.company_id ORDER BY a.updated_at DESC, a.id DESC""").fetchall()
    return [short_row(app, events.get(app["id"], []), now) for app in rows]


def short_row(app, events, now):
    news = [item for item in events if item["kind"] != "app_note"]
    last = max(news, key=lambda item: (item["at"], item["id"]), default=None)
    start = app["applied_at"] or app["created_at"]
    last = last or {"at": start, "from": app["sent_by"] or "agent", "stage": app["stage"], "note": None, "kind": "app_stage", "when": None, "mail": None, "talk": None}
    moves = [item for item in news if item["kind"] == "app_stage"]
    coming = next_step(app, now)
    answers = [item["at"] for item in news if is_answer(item)]
    talks = [item["at"] for item in news if item["stage"] == "interview" or item["kind"] == "interview_invite"]
    return {
        "id": app["id"], "job": app["job_id"], "title": app["title"], "company": app["company"], "companyId": app["company_id"], "where": app["location"], "url": app["canonical_url"], "stage": app["stage"],
        "sentAt": app["applied_at"], "by": app["sent_by"], "seenAt": app["seen_at"], "at": last["at"], "last": {key: last[key] for key in ("at", "from", "stage", "note", "kind", "when", "mail", "talk")},
        "next": coming, "quiet": silence(app, max(last["at"], start), coming, now), "answeredAt": min(answers, default=None), "interviewedAt": min(talks, default=None),
        "undo": moves[-1]["id"] if moves and moves[-1]["from"] != "person" and moves[-1]["can_undo"] else None,
    }
