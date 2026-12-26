"""The approvals audit: outward browser actions by this bot (sending, submitting, posting, paying, connecting) that
no approval covers. It reads the browser's action log (web-search-mcp's state/browser-actions.jsonl), only the lines
added since the last run, and only this bot's (its WS_SESSION name). It blocks nothing; it reports."""

import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from jh.shared import UsageError, open_db
from jh.timeutil import iso

OUTWARD = re.compile(r"\b(send|submit|post|publish|pay|purchase|buy|checkout|transfer|connect|invite)\b", re.IGNORECASE)
NOT_OUTWARD = re.compile(r"\b(search|filters?|sort|show results|log ?in|sign ?in)\b", re.IGNORECASE)
CONNECT = re.compile(r"^\s*(connect|invite)\b", re.IGNORECASE)  # LinkedIn's Connect is no word the browser flags
DONE_GRACE = timedelta(minutes=15)  # an action finishes a little after `jh act done` is recorded
EARLY_GRACE = timedelta(minutes=2)  # clocks of two programs


def run(home, settings, ttl_hours, now):
    """Check the lines added to the action log since the last run. The first run only starts watching."""
    if not settings.get("action_log"):
        return {"off": "no [audit] action_log in preferences.toml"}
    log = Path(settings["action_log"])
    try:
        size = log.stat().st_size
        log.open("rb").close()
    except OSError as error:  # an audit that sees nothing must not look like "nothing happened"
        raise UsageError(f"cannot read the browser's action log {log}: {error.strerror}") from error
    with open_db(home) as conn:
        saved = conn.execute("SELECT value FROM meta WHERE key = 'audit_offset'").fetchone()
        started = saved is None
        if started:
            offset = size
        else:
            offset = int(saved[0]) if int(saved[0]) <= size else 0  # a smaller file was rotated: read all of it
        rows = read_rows(log, offset)
        outward = [row for row in rows if row.get("client") == settings["client"] and is_outward(row)]
        uncovered = [{"time": row["time"], "site": urlsplit(row.get("url", "")).hostname or "",
                      "what": row.get("action") or row.get("name", "")}
                     for row in outward if not covered(conn, datetime.fromisoformat(row["time"]), ttl_hours)]
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('audit_offset', ?)", (str(size),))
    return {"log": str(log), "started": started, "checked": len(rows), "outward": len(outward),
            "uncovered": uncovered, "at": iso(now)}


def read_rows(log, offset):
    with log.open("rb") as file:
        file.seek(offset)
        lines = file.read().decode("utf-8", errors="replace").splitlines()
    rows = []
    for line in lines:
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # a line being written as we read
    return rows


def is_outward(row):
    """The browser flagged it and went ahead without asking (BROWSER_CONFIRM=never), and it sends something; or a
    Connect click that worked."""
    if row.get("outcome") == "unasked":
        described = re.split(r": ['\"]", row.get("action", ""), maxsplit=1)[0]  # without the text that was typed
        element = described.split("(", 1)[0]  # 'press Enter in textbox "Search"', without what it may do
        return bool(OUTWARD.search(described)) and not NOT_OUTWARD.search(element)
    return row.get("tool") == "browser_click" and row.get("outcome") == "ok" and bool(CONNECT.match(row.get("name", "")))


def covered(conn, moment, ttl_hours):
    """An approval was given before the action and its work was not finished long before it."""
    row = conn.execute(
        """SELECT 1 FROM events WHERE approved_at IS NOT NULL AND state IN ('approved', 'done')
           AND approved_at <= ? AND approved_at >= ? AND (done_at IS NULL OR done_at >= ?) LIMIT 1""",
        (iso(moment + EARLY_GRACE), iso(moment - timedelta(hours=ttl_hours)), iso(moment - DONE_GRACE))).fetchone()
    return row is not None


def summary(result):
    """One message for the person and the bot."""
    lines = [f"- {item['time'][11:16]} UTC {item['site']}: {item['what'][:120]}" for item in result["uncovered"]]
    return ("AUDIT: the browser did something outward with no approval behind it. Stop that work, tell the person "
            "exactly what happened, and do not repeat it:\n" + "\n".join(lines))


def telegram_alert(secrets_file, approvers, text):
    """Message each Telegram approver directly with the bot's token, so the alert does not depend on the bot. Returns
    the approvers reached."""
    token = ""
    for line in Path(secrets_file).expanduser().read_text().splitlines():
        if line.startswith("TELEGRAM_BOT_TOKEN="):
            token = line.split("=", 1)[1].strip().strip("'\"")
    reached = []
    for approver in approvers:
        if not approver.startswith("telegram:"):
            continue
        chat = approver.removeprefix("telegram:").lstrip("@#")
        body = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", body, timeout=20):
            reached.append(approver)
    return reached
