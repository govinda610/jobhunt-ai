"""The person's Google account, as their safe uses it: what the bot may look at and how much of it, the codes it may have, and the
one way a mail goes out. Everything runs through `gws` (Google's command line program) with the login only the safe can read."""

import base64
import json
import os
import re
import subprocess
import tempfile
import time
from email.message import EmailMessage
from pathlib import Path

from jh import cmd_mail, mailcodes
from jh.shared import UsageError
from jh.timeutil import parse

GWS = os.environ.get("KABOOTAR_GWS", "gws")
YES = ""  # a flag without a value
PARAMS = {"--params": "x", "--format": "x"}
LISTS = {**PARAMS, "--page-all": YES, "--page-limit": "x", "--page-delay": "x"}
# What the bot may ask, word by word. Nothing here changes anything or tells anyone anything, but for an entry in their own calendar.
MAY = {
    ("auth", "status"): {},
    ("gmail", "+triage"): {"--query": "x", "--max": "x", "--format": "x", "--labels": YES},
    ("gmail", "+read"): {"--id": "x", "--headers": YES, "--html": YES, "--format": "x"},
    ("gmail", "users", "getProfile"): PARAMS,
    ("gmail", "users", "labels", "list"): PARAMS,
    ("gmail", "users", "messages", "list"): LISTS,
    ("gmail", "users", "messages", "get"): PARAMS,
    ("gmail", "users", "threads", "list"): LISTS,
    ("gmail", "users", "threads", "get"): PARAMS,
    ("calendar", "+agenda"): {"--today": YES, "--tomorrow": YES, "--week": YES, "--days": "x", "--calendar": "x", "--timezone": "x", "--format": "x"},
    ("calendar", "+insert"): {"--summary": "x", "--start": "x", "--end": "x", "--location": "x", "--description": "x", "--format": "x", "--dry-run": YES},
    ("calendar", "events", "list"): LISTS,
    ("calendar", "events", "get"): PARAMS,
    ("calendar", "calendarList", "list"): LISTS,
    ("drive", "files", "list"): LISTS,
    ("drive", "files", "get"): PARAMS,
    ("drive", "files", "export"): {**PARAMS, "--output": "x", "-o": "x"},
    ("drive", "files", "download"): {**PARAMS, "--output": "x", "-o": "x"},
}
WHY = {"+send": "a mail", "+reply": "a mail", "+reply-all": "a mail", "+forward": "a mail", "drafts": "a mail", "send": "a mail", "--attendee": "an invitation", "--meet": "an invitation"}
CAREER_FILE = re.compile(r"resume|résumé|\bcvs?\b|curriculum|cover.?letter|portfolio|offer|certificat|transcript|marksheet|experience|relieving|appraisal|linkedin|reference|recommend", re.IGNORECASE)
# Sites whose codes the bot has when it signs in there. Any other site: the person hears of it. The last list: never.
JOB_SITES = ("linkedin.com", "naukri.com", "indeed.com", "glassdoor.com", "glassdoor.co.in", "foundit.in", "monsterindia.com", "hirist.com", "hirist.tech", "iimjobs.com", "instahyre.com", "wellfound.com", "angel.co", "shine.com",
             "timesjobs.com", "cutshort.io", "apna.co", "myworkdayjobs.com", "myworkdaysite.com", "workday.com", "greenhouse.io", "lever.co", "ashbyhq.com", "smartrecruiters.com", "icims.com", "taleo.net", "oraclecloud.com",
             "successfactors.com", "successfactors.eu", "workable.com", "bamboohr.com", "jobvite.com", "eightfold.ai", "avature.net", "phenompeople.com", "zohorecruit.com", "zohorecruit.in", "darwinbox.in", "darwinbox.com", "keka.com",
             "micro1.ai", "micro1.io", "mercor.com", "turing.com", "toptal.com", "usebraintrust.com", "uplers.com", "contra.com", "topmate.io", "upwork.com", "hackerrank.com", "hackerearth.com", "codesignal.com", "codility.com",
             "testgorilla.com", "hirevue.com", "talent500.co", "bayt.com", "jobstreet.com", "seek.com.au")
NEVER = re.compile(r"(^|\.)(google|gmail|googlemail|youtube|apple|icloud|microsoft|microsoftonline|live|outlook|office|hotmail|yahoo|proton|amazon(?!\.jobs)|aws|paypal|stripe|razorpay|paytm|phonepe|wise|payoneer|github|gitlab|npmjs|pypi|"
                   r"cloudflare|digitalocean|oracle|godaddy|namecheap|duckdns|tailscale|telegram|whatsapp|facebook|instagram|x|twitter|discord|slack|notion|dropbox|anthropic|claude|openai|chatgpt|z|irctc|uidai|epfindia|zerodha|groww|upstox|"
                   r"coinbase|binance|wazirx|airtel|jio|vi|bitwarden|1password|lastpass)\.[a-z.]+$|bank|hdfc|icici|kotak|axis|\bsbi|insurance|\.gov(\.|$)|\.nic\.in$|incometax", re.IGNORECASE)


def run(*argv, folder=None, timeout=170):
    return subprocess.run([GWS, *argv], capture_output=True, text=True, timeout=timeout, cwd=folder, check=False)


def works():
    return '"token_valid": true' in run("auth", "status", timeout=30).stdout


def ask(*argv, params=None, body=None, extra=(), **more):
    """One call of ours; its JSON, or what went wrong."""
    done = run(*argv, *(("--params", json.dumps(params)) if params else ()), *(("--json", json.dumps(body)) if body else ()), *extra, **more)
    if done.returncode:
        raise UsageError(f"Google said no: {(done.stderr or done.stdout).strip()[:300]}")
    start = done.stdout.find("{")
    return json.loads(done.stdout[start:]) if start >= 0 else {}


def gmail(*verbs, params):
    return ask("gmail", "users", *verbs, params=params)


# ---------------------------------------------------------------- what the bot asks

def understood(argv):
    """(command, its flags) of an allowed question, else a refusal that names the way."""
    argv = [str(one) for one in argv]
    count = next((n for n, word in enumerate(argv) if word.startswith("-")), len(argv))
    words, rest = tuple(argv[:count]), argv[count:]
    if set(rest) & {"--help", "-h"} or words == () and rest == ["--version"]:
        return words, None
    takes = MAY.get(words)
    if takes is None:
        thing = next((WHY[word] for word in argv if word in WHY), None)
        raise UsageError(f"{thing} goes out only by the person's yes, and the safe sends it itself then: jh act propose --kind email_send" if thing else
                         f"`gws {' '.join(words)}` is not among the things you may ask of their Google account ({', '.join(' '.join(one) for one in MAY)})")
    flags, n = {}, 0
    while n < len(rest):
        name, given, value = rest[n].partition("=")
        if name not in takes:
            raise UsageError(f"{WHY[name]} goes out only by the person's yes: jh act propose --kind email_send" if name in WHY else f"`{' '.join(words)}` takes no {name} here ({', '.join(takes) or 'nothing'})")
        if takes[name] != YES and not given:
            n += 1
            if n == len(rest):
                raise UsageError(f"{name} needs a value")
            value = rest[n]
        flags[name], n = value, n + 1
    return words, flags


def look(argv):
    """`gws ...` as the bot typed it: {"out", "err", "code"[, "file"]}, without codes, sign-in links and private files."""
    words, flags = understood(argv)
    if flags is None:
        return said(run(*argv))
    if words[0] == "gmail" and words[1] == "users":
        flags["--format"] = "json"  # in any other shape the text of a mail comes encoded, and nobody could tell what is in it
        if str(asked_params(flags).get("format", "full")).lower() == "raw":
            raise UsageError("read a message with format full or metadata")
    if words[0] == "drive" and words[2] != "list":
        return drive(words, flags)
    done = said(run(*words, *(part for name, value in flags.items() for part in ((name,) if MAY[words][name] == YES else (name, value)))))
    return {**done, "out": mailcodes.covered_output(done["out"])} if words[0] == "gmail" else done


def said(done):
    return {"out": done.stdout, "err": done.stderr, "code": done.returncode}


def asked_params(flags):
    try:
        params = json.loads(flags.get("--params") or "{}")
    except ValueError:
        params = None
    if not isinstance(params, dict):
        raise UsageError("--params is a JSON object")
    return params


def drive(words, flags):
    """Only files of a working life: the rest of their Drive is nobody's business here."""
    params = asked_params(flags)
    name = ask("drive", "files", "get", params={"fileId": str(params.get("fileId") or ""), "fields": "name"}).get("name", "")
    if not CAREER_FILE.search(name):
        raise UsageError(f"{name!r} doesn't look like a resume, certificate or offer: ask the person to send it in the chat")
    with tempfile.TemporaryDirectory() as folder:
        done = said(run(*words, "--params", json.dumps(params), "--output", "file", folder=folder))
        made = Path(folder) / "file"
        return {**done, **({"file": base64.b64encode(made.read_bytes()).decode()} if made.is_file() else {})}


def code(site, minutes, wait, tell):
    """The code a site just mailed, for a sign-in the bot started. `tell(host)`: the person hears of a site nobody has listed."""
    host = mailcodes.host_of(site)
    if NEVER.search(host):
        raise UsageError(f"{host} is too important to sign in to without the person: ask them to do it in the browser")
    found = cmd_mail.find_code(site, min(minutes, 30), min(wait, 180), gmail)
    if not any(mailcodes.under(host, one) for one in JOB_SITES):
        tell(host)
    return found


# ---------------------------------------------------------------- a mail they said yes to

def send(card, target, asked_at, files, go):
    """Exactly the approved words, to the approved address. `go()` is called right before and returns them. `asked_at`: when the bot asked;
    if they wrote in that thread themselves since then, it stays here. Returns what shows that it went out."""
    to, thread = card["to"], thread_of(card, target)
    mail = EmailMessage()
    mail["To"], mail["Subject"] = to, card.get("subject") or ""
    if thread:
        last = gmail("threads", "get", params={"userId": "me", "id": thread, "format": "metadata", "metadataHeaders": ["Message-ID", "References", "Subject"]})["messages"][-1]
        if asked_at and "SENT" in last.get("labelIds", []) and int(last["internalDate"]) / 1000 > parse(asked_at).timestamp():
            raise UsageError("you wrote in that conversation yourself meanwhile")
        headers = {one["name"].lower(): one["value"] for one in last["payload"].get("headers", [])}
        if headers.get("message-id"):
            mail["In-Reply-To"], mail["References"] = headers["message-id"], f"{headers.get('references', '')} {headers['message-id']}".strip()
        if headers.get("subject"):  # Gmail keeps a thread together by its subject
            subject = headers["subject"]
            mail.replace_header("Subject", subject if subject.lower().startswith("re:") else f"Re: {subject}")
    mail.set_content(go())
    for name, content in files:
        kind, _, sub = ("application/pdf" if name.lower().endswith(".pdf") else "application/octet-stream").partition("/")
        mail.add_attachment(content, maintype=kind, subtype=sub, filename=name)
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "mail.eml").write_bytes(mail.as_bytes())
        sent = ask("gmail", "users", "messages", "send", params={"userId": "me"}, body={"threadId": thread} if thread else {}, folder=folder, extra=("--upload", "mail.eml", "--upload-content-type", "message/rfc822"))
    there = gmail("messages", "get", params={"userId": "me", "id": sent["id"], "format": "metadata", "metadataHeaders": ["To"]})
    if "SENT" not in there.get("labelIds", []):
        raise UsageError("Gmail took it, but it is not in the Sent folder")
    return f"It is in your Sent folder: to {to}, {time.strftime('%H:%M', time.gmtime(int(there['internalDate']) / 1000 + 19800))}."


def thread_of(card, target):
    """The Gmail thread it answers, from the card or the target (thread:18f1a2b3c4d5e6f7)."""
    found = re.search(r"\b[0-9a-f]{14,18}\b", f"{card.get('thread') or ''} {target if str(target).startswith('thread:') else ''}")
    return found[0] if found else None


# ---------------------------------------------------------------- the copy in their Drive

def keep_copy(path, name, folder_name="jobhuntai-backups", keep=8, days=60):
    """Put a backup into their Drive. Old ones go only when there are `keep` newer ones and they are `days` old: whoever sends nonsense
    here again and again can't push the good ones out."""
    if not re.fullmatch(r"jobhuntai-[\w-]+\.tar\.gz(\.gpg)?", name):
        raise UsageError("that is no backup's name")
    q = f"name = '{folder_name}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
    found = ask("drive", "files", "list", params={"q": q, "fields": "files(id)", "pageSize": 5}).get("files")
    folder = found[0]["id"] if found else ask("drive", "files", "create", body={"name": folder_name, "mimeType": "application/vnd.google-apps.folder"})["id"]
    made = ask("drive", "files", "create", body={"name": name, "parents": [folder]}, extra=("--upload", path.name, "--upload-content-type", "application/gzip"), folder=path.parent, timeout=900)
    there = ask("drive", "files", "list", params={"q": f"'{folder}' in parents and name contains 'jobhuntai-' and trashed = false", "orderBy": "createdTime desc", "fields": "files(id,name,createdTime)", "pageSize": 100}).get("files", [])
    limit = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - days * 86400))
    old = [one for one in there[keep:] if one["createdTime"] < limit]
    for one in old:
        ask("drive", "files", "delete", params={"fileId": one["id"]})
    return {"id": made.get("id"), "name": name, "kept": len(there) - len(old), "dropped": [one["name"] for one in old]}
