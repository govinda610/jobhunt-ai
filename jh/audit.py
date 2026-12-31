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

# What an approval covers: a Connect click needs an approved connection, a post an approved post, and so on. Anything else
# outward (Send, Submit) is covered by any started approval except a profile refresh, which sends nothing.
ONLY_BY = ((re.compile(r"\b(connect|invite)\b", re.IGNORECASE), ("connect",)),
           (re.compile(r"\b(post|publish)\b", re.IGNORECASE), ("public_post", "profile_edit", "proposal")),
           (re.compile(r"\b(pay|purchase|buy|checkout|transfer)\b", re.IGNORECASE), ("paid_action",)))
OUTWARD = re.compile(r"\b(send|submit|post|publish|pay|purchase|buy|checkout|transfer|connect|invite|place (?:your |the )?order|(?:ab)?senden|kaufen|bestellen|envoyer|postuler|soumettre|acheter|enviar|postular|comprar|invia(?:re)?|candidati|"
                     r"verzenden|solliciteren|versturen)\b|送信|応募|提出|購入|提交|申请|申請|购买|發送|发送|지원하기|제출", re.IGNORECASE)
NOT_OUTWARD = re.compile(r"\b(search|filters?|sort|show results|log ?in|sign ?in|send (?:me )?(?:a |the )?(?:new )?code)\b", re.IGNORECASE)
ATTACHED = re.compile(r"send the file [^/]*(resume|cv|letter)[^/]*\.(pdf|docx) ", re.IGNORECASE)  # their resume put into a form: allowed, only the Submit after it needs a yes
CONNECT = re.compile(r"^\s*(connect|invite)\b", re.IGNORECASE)  # LinkedIn's Connect is no word the browser flags
DONE_GRACE = timedelta(minutes=15)  # an action finishes a little after `jh act done` is recorded
EARLY_GRACE = timedelta(minutes=2)  # clocks of two programs
LONGEST_ACTION = timedelta(hours=2)  # started and never marked done: a long form, or a crash


def run(home, settings, now):
    """Check the lines added to the action log since the last `mark_read`. The first run only starts watching."""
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
        rows, end = read_rows(log, offset)
        outward = [row for row in rows if is_ours(row.get("client") or "", settings["client"]) and is_outward(row)]
        uncovered = [{"time": row["time"], "site": urlsplit(row.get("url", "")).hostname or "",
                      "what": what(row)}
                     for row in outward if not covered(conn, datetime.fromisoformat(row["time"]), what(row))]
    return {"log": str(log), "started": started, "checked": len(rows), "outward": len(outward),
            "uncovered": uncovered, "at": iso(now), "read_to": end}


def is_ours(client, name):
    """The bot, or one of its children: each has tabs of its own, under the bot's name and its number."""
    return client == name or client.startswith(f"{name}-")


def mark_read(home, result):
    """These lines are dealt with. Only after the person or the bot was told, so a failed alert is tried again."""
    if "read_to" in result:
        with open_db(home) as conn:
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('audit_offset', ?)", (str(result["read_to"]),))


def what(row):
    return row.get("action") or row.get("name", "")


def read_rows(log, offset):
    with log.open("rb") as file:
        file.seek(offset)
        data = file.read()
    data = data[:data.rfind(b"\n") + 1]  # a line still being written is read next time
    rows = []
    for line in data.decode("utf-8", errors="replace").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows, offset + len(data)


def is_outward(row):
    """The browser flagged it and went ahead without asking (BROWSER_CONFIRM=never), and it sends something; or a
    Connect click that worked."""
    if row.get("account"):  # the browser saw a sign-in or a new account's page: that needs no yes (skill signin)
        return False
    if row.get("outcome") == "unasked":
        described = re.split(r": ['\"]", row.get("action", ""), maxsplit=1)[0]  # without the text that was typed
        if ATTACHED.match(described):
            return False
        element = described.split("(", 1)[0]  # 'press Enter in textbox "Search"', without what it may do
        return bool(OUTWARD.search(described)) and not NOT_OUTWARD.search(element)
    return row.get("tool") == "browser_click" and row.get("outcome") == "ok" and bool(CONNECT.match(row.get("name", "")))


def covered(conn, moment, action):
    """An approval of the right kind was started (`jh act start`) just before the action and not finished long before it."""
    described = re.split(r": ['\"]", action, maxsplit=1)[0]  # without the text that was typed
    kinds = next((kinds for words, kinds in ONLY_BY if words.search(described)), None)
    rows = conn.execute(
        """SELECT kind FROM events WHERE state IN ('approved', 'done') AND started_at <= ?
           AND COALESCE(done_at, ?) >= ? AND started_at >= ?""",
        (iso(moment + EARLY_GRACE), iso(moment), iso(moment - DONE_GRACE), iso(moment - LONGEST_ACTION))).fetchall()
    return any(row["kind"] in kinds if kinds else row["kind"] != "profile_refresh" for row in rows)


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
