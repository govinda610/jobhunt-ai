"""The approvals ledger (PLAN §8): outbound actions are proposed, then approved, refused, or done."""

import sqlite3
from contextlib import closing
from datetime import timedelta
from pathlib import Path

from jh import jobs_store as store
from jh.timeutil import iso, parse, utc_now

STATES = ("logged", "proposed", "approved", "done", "rejected", "expired")


class Refused(Exception):
    """A rule says no. The CLI reports this with exit code 2."""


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
    with closing(sqlite3.connect(f"file:{log}?mode=ro", uri=True)) as chat:
        pressed = chat.execute(
            """SELECT 1 FROM gw_events WHERE kind = 'interaction' AND from_me = 0 AND person = ? AND at >= ?
               AND json_extract(raw, '$.data') = ? LIMIT 1""",
            (by, since_ms, f"jh:{row['id']}:a"),
        ).fetchone()
    if pressed is None:
        raise Refused(f"no Approve press from {by} for event {row['id']} in the message log")


def insert_event(conn, fields):
    columns = ", ".join(fields)
    placeholders = ", ".join("?" for _ in fields)
    cursor = conn.execute(f"INSERT INTO events ({columns}) VALUES ({placeholders})", tuple(fields.values()))
    return cursor.lastrowid


def update_event(conn, event_id, fields):
    assignments = ", ".join(f"{column} = ?" for column in fields)
    conn.execute(f"UPDATE events SET {assignments} WHERE id = ?", (*fields.values(), event_id))


def approved_today(conn, kind, now):
    today = iso(now)[:10]
    row = conn.execute(
        "SELECT COUNT(*) FROM events WHERE kind = ? AND state IN ('approved', 'done') AND substr(created_at, 1, 10) = ?",
        (kind, today),
    ).fetchone()
    return row[0]


def auto_approves(conn, prefs, kind, now):
    if prefs["modes"].get(kind, "ask") != "auto":
        return False
    if kind in prefs["never_auto"]:
        return False
    cap = prefs["caps"].get(kind)
    return cap is None or approved_today(conn, kind, now) < cap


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


def propose(conn, prefs, kind, target, summary=None, payload_path=None):
    now = utc_now()
    job_id = apply_job_id(kind, target)
    if job_id is not None:
        require_no_cooldown(conn, job_id, now)
    result = propose_event(conn, prefs, kind, target, summary, payload_path, now)
    if job_id is not None:
        result["history"] = store.application_history(conn, job_id)
    return result


def propose_event(conn, prefs, kind, target, summary, payload_path, now):
    key = f"{kind}:{target}"
    existing = conn.execute("SELECT * FROM events WHERE idem_key = ?", (key,)).fetchone()
    live = ("proposed", "approved", "done")
    if existing is not None and existing["state"] in live and not is_stale(existing, now):
        return proposal_result(existing, existing=True)

    auto = auto_approves(conn, prefs, kind, now)
    fields = {
        "created_at": iso(now),
        "direction": "out",
        "kind": kind,
        "target": target,
        "state": "approved" if auto else "proposed",
        "summary": summary,
        "payload_path": payload_path,
        "approved_by": "auto" if auto else None,
        "approved_at": iso(now) if auto else None,
        "done_at": None,
        "expires_at": iso(now + timedelta(hours=prefs["approval_ttl_hours"])),
    }
    if existing is None:
        try:
            event_id = insert_event(conn, {**fields, "idem_key": key})
        except sqlite3.IntegrityError:  # another process proposed the same action a moment ago: return theirs
            return proposal_result(conn.execute("SELECT * FROM events WHERE idem_key = ?", (key,)).fetchone(), existing=True)
    else:
        event_id = existing["id"]
        update_event(conn, event_id, fields)
    return proposal_result(get_event(conn, event_id), existing=False)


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
    require_press(prefs, row, by)
    now = utc_now()
    if now > parse(row["expires_at"]):
        conn.execute("UPDATE events SET state = 'expired' WHERE id = ?", (event_id,))
        conn.commit()
        raise Refused(f"event {event_id} expired before approval")
    conn.execute(
        "UPDATE events SET state = 'approved', approved_by = ?, approved_at = ? WHERE id = ?",
        (by, iso(now), event_id),
    )
    return {"id": event_id, "state": "approved"}


def reject(conn, prefs, event_id, by):
    require_approver(prefs, by)
    require_state(get_event(conn, event_id), "proposed")
    conn.execute("UPDATE events SET state = 'rejected' WHERE id = ?", (event_id,))
    return {"id": event_id, "state": "rejected"}


def done(conn, event_id):
    require_state(get_event(conn, event_id), "approved")
    conn.execute("UPDATE events SET state = 'done', done_at = ? WHERE id = ?", (iso(utc_now()), event_id))
    return {"id": event_id, "state": "done"}


def check(conn, event_id):
    require_state(get_event(conn, event_id), "approved")
    return {"id": event_id, "state": "approved"}


def list_events(conn, state=None, kind=None):
    clauses = []
    params = []
    if state is not None:
        clauses.append("state = ?")
        params.append(state)
    if kind is not None:
        clauses.append("kind = ?")
        params.append(kind)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(f"SELECT * FROM events {where} ORDER BY id DESC", params).fetchall()
    return {"events": [dict(row) for row in rows]}


def log_event(conn, kind, target=None, summary=None):
    event_id = insert_event(
        conn,
        {
            "created_at": iso(utc_now()),
            "direction": "in",
            "kind": kind,
            "target": target,
            "state": "logged",
            "summary": summary,
        },
    )
    return {"id": event_id, "state": "logged"}
