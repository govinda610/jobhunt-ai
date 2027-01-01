"""The approvals ledger (PLAN §8): outbound actions are proposed, then approved, refused, or done."""

import json
import re
import sqlite3
from contextlib import closing
from datetime import timedelta
from pathlib import Path

from jh import jobs_store as store
from jh import profiles, remote
from jh.timeutil import iso, parse, utc_now

TO_PEOPLE = ("connect", "message", "first_message_known", "referral_ask", "follow_up")
WORDED = (*TO_PEOPLE, "email_send")  # a yes to these is a yes to exact words, so they are kept with the request
UNHURRIED = 168  # hours a first word, a connection or a referral ask may wait for the person's yes: nobody is waiting for it, and two days were over before they looked
STATES = ("logged", "proposed", "approved", "done", "rejected", "expired")


class Refused(remote.GateError):
    """A rule says no. The CLI reports this with exit code 2, like the approval service's own no."""


def get_event(conn, event_id):
    row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
    if row is None:
        raise LookupError(f"no event with id {event_id}")
    return row


def require_state(row, allowed_state):
    if row["state"] != allowed_state:
        raise Refused(f"event {row['id']} is {row['state']}, not {allowed_state}")


def require_approver(prefs, by):
    if by not in prefs["approvers"]:
        raise Refused(f"{by} is not an approver")


def require_press(prefs, row, by):
    """With a click log configured, the approver must have pressed this proposal's Approve button (callback data
    jh:<id>:a) after it was made. The bot can run `jh act approve` itself; it cannot add a press to the chat app's log.
    A missing log refuses: without it nothing proves the press."""
    if not prefs["click_log"]:
        return
    log = Path(prefs["click_log"])
    if not log.exists():
        raise Refused(f"cannot check the button press: no message log at {log}")
    since_ms = int(parse(row["created_at"]).timestamp() * 1000)
    try:
        pressed = has_press(log, by, since_ms, row["id"])
    except sqlite3.Error as error:
        raise Refused(f"cannot check the button press in {log}: {error}") from None
    if not pressed:
        raise Refused(f"no Approve press from {by} for event {row['id']} in the message log")


def has_press(log, by, since_ms, event_id):
    with closing(sqlite3.connect(f"file:{log}?mode=ro", uri=True)) as chat:
        return chat.execute(
            """SELECT 1 FROM gw_events WHERE kind = 'interaction' AND from_me = 0 AND person = ? AND at >= ?
               AND json_extract(raw, '$.data') = ? LIMIT 1""",
            (by, since_ms, f"jh:{event_id}:a"),
        ).fetchone() is not None


def insert_event(conn, fields):
    columns = ", ".join(fields)
    placeholders = ", ".join("?" for _ in fields)
    cursor = conn.execute(f"INSERT INTO events ({columns}) VALUES ({placeholders})", tuple(fields.values()))
    return cursor.lastrowid


def move(conn, event_id, from_state, fields, extra=""):
    """Change an event only if it is still in `from_state`: of two taps at the same moment, the first one counts."""
    assignments = ", ".join(f"{column} = ?" for column in fields)
    changed = conn.execute(f"UPDATE events SET {assignments} WHERE id = ? AND state = ? {extra}",
                           (*fields.values(), event_id, from_state)).rowcount
    if changed != 1:
        raise Refused(f"event {event_id} is {get_event(conn, event_id)['state']} now: something else changed it first")


def approved_today(conn, kind, now):
    today = iso(now)[:10]
    row = conn.execute(
        "SELECT COUNT(*) FROM events WHERE kind = ? AND state IN ('approved', 'done') AND substr(created_at, 1, 10) = ?",
        (kind, today),
    ).fetchone()
    return row[0]


def auto_approves(conn, prefs, kind, target, now):
    if prefs["modes"].get(kind, "ask") != "auto":
        return False
    if kind in prefs["never_auto"] or refused_on(conn, kind, target) or is_first_word_to_a_friend(conn, kind, target):
        return False
    cap = prefs["caps"].get(kind)
    return cap is None or approved_today(conn, kind, now) < cap


def refused_on(conn, kind, target):
    """When the person last said no to this same action, or None."""
    return conn.execute("SELECT MAX(created_at) FROM events WHERE kind = ? AND target = ? AND state = 'rejected'",
                        (kind, target)).fetchone()[0]


def is_first_word_to_a_friend(conn, kind, target):
    """A first message to someone the person knows always asks, whatever kind the bot called it."""
    contact = profiles.contact_for(conn, target) if kind in WORDED else None
    if contact is None or (contact["connected"] != "yes" and contact["kind"] not in ("ex-colleague", "alumni", "first-degree")):
        return False
    return conn.execute("SELECT 1 FROM events WHERE target = ? AND direction = 'out' AND state = 'done'", (target,)).fetchone() is None


def is_stale(row, now):
    """A proposal nobody approved before its deadline: it can never be approved, so it must not block a new one."""
    return row["state"] == "proposed" and now > parse(row["expires_at"])


def apply_job_id(kind, target):
    """The job an apply proposal targets (job:N), else None."""
    if kind != "apply" or not target.startswith("job:"):
        return None
    job_id = target.removeprefix("job:")
    return int(job_id) if job_id.isdigit() else None


def require_no_cooldown(conn, job_id, now):
    """A company, or its group root, with an explicit cooldown still running refuses applications."""
    job = conn.execute("SELECT company_id FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if job is None or job["company_id"] is None:
        return
    company = store.get_row(conn, "companies", job["company_id"], "company")
    root, _ = store.group_of(conn, company["id"])
    for row in (company, root):
        if row["cooldown_until"] and parse(row["cooldown_until"]) > now:
            raise Refused(f"company {row['name']} is in cooldown until {row['cooldown_until'][:10]}")


def read_words(kind, payload_path, reason):
    """The exact text of a message, or the filled form, kept in the ledger: drafts live in files that change and vanish."""
    try:
        words = Path(payload_path).read_text(encoding="utf-8").strip() if payload_path else ""
    except (OSError, UnicodeDecodeError) as error:
        raise Refused(f"cannot read the text in --payload {payload_path}: {error}") from None
    if kind in WORDED and not words:
        raise Refused(f"{kind} needs --payload FILE with the exact text that will be sent")
    if kind in WORDED and is_json(words):
        raise Refused("--payload must be the plain text itself, not JSON: its contents are sent as they are")
    if kind in WORDED and not (reason or "").strip():
        raise Refused(f"{kind} needs --why: one sentence for the person, why this person and what we want from it")
    return words or None


def is_json(text):
    try:
        return isinstance(json.loads(text), (dict, list))
    except json.JSONDecodeError:
        return False


def require_connectable(contact, now):
    """A connection request needs a person jh knows, whose profile was read in the last days and says: not connected."""
    if contact is None:
        raise Refused("record the person first: jh contact add NAME --profile-url URL --connected yes|no|pending")
    problem = profiles.why_not_connect(contact)
    if problem:
        raise Refused(problem)
    if not profiles.checked_lately(contact, iso(now)[:10]):
        raise Refused(f"open the profile of {contact['name']} and read whether LinkedIn shows 1st, Pending or Connect, then "
                      f"jh contact set {contact['id']} connected=yes|pending|no")


def require_allowed(conn, kind, *who):
    contact = profiles.never_contact(conn, *who) if kind != "apply" else None
    if contact:
        raise Refused(f"the person said never to contact {contact['name']} (contact {contact['id']}): leave them alone")


def require_still_connectable(conn, row):
    require_allowed(conn, row["kind"], row["target"], json.loads(row["card"] or "{}").get("to"))
    contact = profiles.contact_for(conn, row["target"] or "") if row["kind"] == "connect" else None
    problem = contact and profiles.why_not_connect(contact)
    if problem:
        raise Refused(problem)


def read_form(payload_path):
    """The filled form of an application: {"url", "fields": [{"q", "a", ...}], "resume", "letter", "template"} as JSON text.
    A plain {question: answer} object is accepted too."""
    try:
        form = json.loads(Path(payload_path).read_text(encoding="utf-8")) if payload_path else None
    except (OSError, ValueError) as error:
        raise Refused(f"cannot read the filled form in --payload {payload_path}: {error}") from None
    if isinstance(form, dict) and "fields" not in form and not any(isinstance(answer, (dict, list)) for answer in form.values()) and not {"url", "resume", "letter", "template"} & set(form):
        form = {"fields": [{"q": question, "a": answer} for question, answer in form.items()]}
    fields = form.get("fields") if isinstance(form, dict) else form if isinstance(form, list) else None
    if not fields or not all(isinstance(field, dict) and field.get("q") for field in fields):
        raise Refused('apply needs --payload FILE with the filled form: {"url": "...", "fields": [{"q": "Question", "a": "Answer"}], '
                      '"resume": "out/APP/resume.json", "template": "ID"} (apply skill, step 6)')
    form = {**(form if isinstance(form, dict) else {}), "fields": fields}
    for name, default in (("resume", "resume.json"), ("letter", "letter.md")):
        beside = Path(payload_path).parent / default
        if not form.get(name) and beside.exists():
            form[name] = str(beside)
    return json.dumps(form, ensure_ascii=False)


def require_files(home, form):
    """The person sees these beside the form, and they are what is sent."""
    for name in ("resume", "letter"):
        if form.get(name) and not (Path(home) / form[name]).is_file():
            raise Refused(f"there is no such file as {form[name]} ({name}): make it first (tailor skill)")


def make_card(conn, contact, job_id, extra):
    """What the person sees next to the words: who this is, the job behind it, the subject, the attachments."""
    card = {key: value for key, value in (extra or {}).items() if value}
    if contact is not None:
        company = conn.execute("SELECT name FROM companies WHERE id = ?", (contact["company_id"],)).fetchone()
        card |= {"contact": contact["id"], "who": contact["name"], "title": contact["title"], "company": company and company["name"],
                 "url": contact["profile_url"], "connected": contact["connected"], "as_of": contact["connected_as_of"], "role": contact["kind"]}
    job = conn.execute("""SELECT j.id, j.title, j.canonical_url AS url, j.fit, c.name AS company FROM jobs j
                          LEFT JOIN companies c ON c.id = j.company_id WHERE j.id = ?""", (job_id,)).fetchone()
    if job is not None:
        card["job"] = dict(job)
    return json.dumps(card, ensure_ascii=False)


def propose(conn, prefs, kind, target, summary=None, payload_path=None, reason=None, job_id=None, extra=None, as_it_is=None):
    now = utc_now()
    contact = profiles.contact_for(conn, target) if kind in WORDED else None
    require_allowed(conn, kind, target, (extra or {}).get("to"))
    if kind == "connect":
        require_connectable(contact, now)
    if contact is not None:
        target = f"contact:{contact['id']}"  # one spelling, so the same request is never made twice
    if kind == "email_send" and remote.on() and not (extra or {}).get("subject"):
        raise Refused("an email needs --subject: the person approves it with the words")
    body = read_form(payload_path) if kind == "apply" and remote.on() else read_words(kind, payload_path, reason)
    if kind in TO_PEOPLE and body and as_it_is is None:
        others = remote.call("list")["events"] if remote.on() else list_events(conn)["events"]
        found = reads_like_a_form(body, [one["body"] for one in others if one["kind"] in TO_PEOPLE and one["body"] and one["target"] != target and one["state"] in ("proposed", "approved", "done")
                                         and one["created_at"] > iso(now - timedelta(days=14))])
        if found:
            raise Refused(f"not proposed yet, this reads like a mass mailing: {'; '.join(found)}. Write it again, or keep it with --as-it-is \"WHY\"")
    applying_to = apply_job_id(kind, target)
    if applying_to is not None:
        require_no_cooldown(conn, applying_to, now)
    card = make_card(conn, contact, applying_to or job_id, extra)
    if remote.on():
        result = remote.call("propose", kind=kind, target=target, summary=summary, payload_path=payload_path, body=body,
                             reason=reason, card=card)
    else:
        result = propose_event(conn, prefs, kind, target, summary, payload_path, now, body, reason, card)
    if applying_to is not None:
        result["history"] = store.application_history(conn, applying_to)
    return result


def reads_like_a_form(body, others):
    """What gives a message away as a mass mailing, as far as code can see it. Said to the writer before the person sees it."""
    opening = lambda text: " ".join(re.sub(r"^\s*\S+(\s+\S+){0,2}\s*[,.!\u2014-]+(\s*\S+ here\b[,.]?)?", "", text, count=1).split()[:8]).lower()  # without "Hi NAME, NAME here."
    plain = re.sub(r"https?://\S+", "", body)
    found = []
    if len(plain) > 450:
        found.append(f"{len(plain)} characters without the link: under 400 is read to the end on a phone")
    if "\u2014" in body or " \u2013 " in body:
        found.append("a long dash: hardly anybody types one")
    if len(re.findall(r"\d[\d.,]*\s?(?:%|K\b|M\b|x\b)", plain)) > 2:
        found.append("more than two figures: keep the one that answers what this person would ask")
    if opening(body).count(" ") == 7 and any(opening(body) == opening(other) for other in others):
        found.append("it opens like another message of these two weeks")
    if "blurb" in body.lower():
        found.append("the forwardable blurb again: 'I can share my resume' is enough")
    return found


def propose_event(conn, prefs, kind, target, summary, payload_path, now, body=None, reason=None, card=None):
    key = f"{kind}:{target}"
    existing = conn.execute("SELECT * FROM events WHERE idem_key = ?", (key,)).fetchone()
    live = ("proposed", "approved", "done")
    is_live = existing is not None and existing["state"] in live and not is_stale(existing, now)
    new_words = existing is not None and body is not None and body != existing["body"]
    if is_live and (not new_words or (kind == "apply" and existing["state"] == "done")):  # an application goes once
        return proposal_result(existing, existing=True)
    if is_live and existing["state"] == "approved":
        raise Refused(f"event {existing['id']} is approved with other words: send those, or jh act withdraw {existing['id']} first")
    if existing is not None:
        # A new request gets its own row and its own button: a tap on the old message must never approve text it did not
        # show, and a "no" stays on record.
        conn.execute("UPDATE events SET idem_key = ?, state = CASE state WHEN 'proposed' THEN 'expired' ELSE state END WHERE id = ?",
                     (f"{key}#{existing['id']}", existing["id"]))

    auto = auto_approves(conn, prefs, kind, target, now)
    fields = {
        "created_at": iso(now),
        "direction": "out",
        "kind": kind,
        "target": target,
        "state": "approved" if auto else "proposed",
        "summary": summary,
        "payload_path": payload_path,
        "body": body,
        "reason": reason,
        "card": card,
        "approved_by": "auto" if auto else None,
        "approved_at": iso(now) if auto else None,
        "expires_at": iso(now + timedelta(hours=max(prefs["approval_ttl_hours"], UNHURRIED if kind in ("referral_ask", "connect", "first_message_known") else 0))),
        "idem_key": key,
    }
    try:
        event_id = insert_event(conn, fields)
    except sqlite3.IntegrityError:  # another process proposed the same action a moment ago: return theirs
        return proposal_result(conn.execute("SELECT * FROM events WHERE idem_key = ?", (key,)).fetchone(), existing=True)
    result = proposal_result(get_event(conn, event_id), existing=False)
    refused = refused_on(conn, kind, target)
    if refused:
        result["rejected_before"] = refused
    return result


def proposal_result(row, existing):
    return {
        "id": row["id"],
        "state": row["state"],
        "needs_approval": row["state"] == "proposed",
        "callback": f"jh:{row['id']}:a",
        "existing": existing,
    }


def approve(conn, prefs, event_id, by):
    require_approver(prefs, by)
    row = get_event(conn, event_id)
    require_state(row, "proposed")
    require_still_connectable(conn, row)
    require_press(prefs, row, by)
    now = utc_now()
    if now > parse(row["expires_at"]):
        move(conn, event_id, "proposed", {"state": "expired"})
        conn.commit()
        raise Refused(f"event {event_id} expired before approval")
    move(conn, event_id, "proposed", {"state": "approved", "approved_by": by, "approved_at": iso(now)})
    return {"id": event_id, "state": "approved"}


def reject(conn, prefs, event_id, by):
    require_approver(prefs, by)
    require_state(get_event(conn, event_id), "proposed")
    move(conn, event_id, "proposed", {"state": "rejected"})
    return {"id": event_id, "state": "rejected"}


def check(conn, event_id):
    """Is it approved, and does it still make sense? Changes nothing. `start` is what allows the action."""
    row = get_event(conn, event_id)
    require_state(row, "approved")
    require_still_connectable(conn, row)
    return {"id": event_id, "state": "approved", "target": row["target"], "body": row["body"],
            "subject": json.loads(row["card"] or "{}").get("subject")}


def start(conn, prefs, event_id, not_sent=None):
    """The moment before acting: gives the exact approved text, once. A second start means a crash or a double tap, and
    the first may have gone out, so it is refused until someone looked and says it did not (`not_sent`: what they saw)."""
    row = get_event(conn, event_id)
    result = check(conn, event_id)
    now = utc_now()
    if now > parse(row["approved_at"]) + timedelta(hours=prefs["approval_ttl_hours"]):
        move(conn, event_id, "approved", {"state": "expired"})
        conn.commit()
        raise Refused(f"the approval of event {event_id} is too old ({row['approved_at'][:10]}): propose it again")
    if row["hold_until"] and now < parse(row["hold_until"]):
        raise Refused(f"the person can still call event {event_id} back until {row['hold_until']}: start it after that")
    if row["started_at"] and not not_sent:
        raise Refused(f"event {event_id} was already started at {row['started_at']}: look whether it went out (the thread, the sent "
                      f"folder, the application page). Sent: jh act done {event_id}. Not sent: jh act start {event_id} --not-sent \"WHAT YOU SAW\"")
    move(conn, event_id, "approved", {"started_at": iso(now)}, "" if not_sent else "AND started_at IS NULL")
    return {**result, "started_at": iso(now)}


def done(conn, event_id, seen=None, shot=False):
    """`seen`: what on the page shows that it went out; `shot`: there is a picture of it in out/sent/."""
    row = get_event(conn, event_id)
    require_state(row, "approved")
    if not row["started_at"]:
        raise Refused(f"event {event_id} was never started: run jh act start {event_id} right before the action, then done after it")
    card = json.loads(row["card"] or "{}") | ({"seen": seen.strip()[:400]} if seen else {}) | ({"shot": True} if shot else {})
    move(conn, event_id, "approved", {"state": "done", "done_at": iso(utc_now()), "card": json.dumps(card, ensure_ascii=False)})
    note_sent(conn, row)
    return {"id": event_id, "state": "done"}


def note_sent(conn, row):
    """What went out is recorded at once. A connection request: the person is pending now, so nobody asks them again.
    An application: it is applied, from today."""
    job_id = apply_job_id(row["kind"], row["target"] or "")
    if job_id and conn.execute("SELECT 1 FROM jobs WHERE id = ?", (job_id,)).fetchone():  # the approval service has no jobs
        from jh import applications  # it writes its events through this file
        applications.sent(conn, job_id, "agent")
    contact = profiles.contact_for(conn, row["target"] or "") if row["kind"] == "connect" else None
    if contact is not None:
        conn.execute("UPDATE contacts SET connected = 'pending', connected_as_of = ? WHERE id = ? AND connected IS NOT 'yes'",
                     (iso(utc_now())[:10], contact["id"]))


def start_remote(conn, event_id, not_sent=None):
    """The service hands out the approved text; what jh knows about the person is checked here first."""
    row = remote.call("get", id=event_id)
    require_allowed(conn, row["kind"], row["target"], row["card"].get("to"))
    if row["kind"] == "connect":
        require_connectable(profiles.contact_for(conn, row["target"] or ""), utc_now())
    return remote.call("start", id=event_id, not_sent=not_sent)


def done_remote(conn, event_id, seen=None, shot=False):
    row = remote.call("get", id=event_id)
    result = remote.call("done", id=event_id, seen=seen, shot=shot)
    note_sent(conn, row)
    return result


def withdraw(conn, event_id):
    """The bot takes back a request that no longer makes sense. It can only stop an action, so it needs no approver."""
    row = get_event(conn, event_id)
    if row["state"] not in ("proposed", "approved"):
        raise Refused(f"event {event_id} is {row['state']}: nothing to withdraw")
    move(conn, event_id, row["state"], {"state": "expired"})
    return {"id": event_id, "state": "expired"}


def list_events(conn, state=None, kind=None):
    """A request that ran out of time counts as expired, not as waiting for an answer."""
    clauses = []
    params = []
    if state == "proposed":
        clauses.append("state = 'proposed' AND expires_at >= ?")
        params.append(iso(utc_now()))
    elif state == "expired":
        clauses.append("(state = 'expired' OR (state = 'proposed' AND expires_at < ?))")
        params.append(iso(utc_now()))
    elif state is not None:
        clauses.append("state = ?")
        params.append(state)
    if kind is not None:
        clauses.append("kind = ?")
        params.append(kind)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(f"SELECT * FROM events {where} ORDER BY id DESC", params).fetchall()
    return {"events": [dict(row) for row in rows]}


def log_event(conn, kind, target=None, summary=None, card=None):
    event_id = insert_event(
        conn,
        {
            "created_at": iso(utc_now()),
            "direction": "in",
            "kind": kind,
            "target": target,
            "state": "logged",
            "summary": summary,
            "card": card and json.dumps(card, ensure_ascii=False),
        },
    )
    return {"id": event_id, "state": "logged"}
