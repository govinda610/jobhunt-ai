"""Kabootar for the person's other agents (Claude Code, Codex, Pi, Cursor): one address that speaks MCP, POST /mcp, with a key the person
makes in the app. `kabootar` on a command line (jh/far.py) uses the same address.

A key belongs to one person and can look things up, add a job and talk to the bot. It can't answer a request: there is no such tool here,
and what leaves the house still waits for the person's yes in the app."""

import json
import re
import secrets
import time

from kabootar import ledger, signin, store
from kabootar.hub import DeskError
from kabootar.telegram import expired

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
MOST_KEYS = 10
LONGEST_WAIT = 170  # seconds; nginx gives an answer 220

NUMBER, WORDS = {"type": "integer"}, {"type": "string"}


# ---------------------------------------------------------------- the keys

def make_key(person, name):
    if len(keys(person)) >= MOST_KEYS:
        raise ValueError("That's ten keys already. Take one away first.")
    key = f"kb_{secrets.token_urlsafe(32)}"
    store.run("INSERT INTO agent_keys (key_hash, person, name, created_at) VALUES (?, ?, ?, ?)", signin.digest(key), person, " ".join(name.replace("[", "(").replace("]", ")").split())[:40] or "Another agent", time.time())
    return key


def keys(person):
    return [{"id": row["key_hash"][:12], "name": row["name"], "made": row["created_at"] * 1000, "used": row["used_at"] and row["used_at"] * 1000}
            for row in store.every("SELECT * FROM agent_keys WHERE person = ? ORDER BY created_at", person)]


def drop_key(person, key_id):
    store.run("DELETE FROM agent_keys WHERE person = ? AND substr(key_hash, 1, 12) = ?", person, key_id)


def owner(header):
    """The row of the key in an Authorization header, or None."""
    key = re.fullmatch(r"Bearer (kb_[\w-]{20,80})", header or "")
    row = key and store.one("SELECT * FROM agent_keys WHERE key_hash = ?", signin.digest(key[1]))
    if row and time.time() - (row["used_at"] or 0) > 60:
        store.run("UPDATE agent_keys SET used_at = ? WHERE key_hash = ?", time.time(), row["key_hash"])
    return row


# ---------------------------------------------------------------- the tools

def job_line(job):
    kept = {key: job.get(key) for key in ("id", "title", "company", "where", "pay", "fit", "rating", "url", "stage", "known") if job.get(key) not in (None, "", [])}
    return kept | {"checked_open": job["checked"]} if job.get("checked") else kept


def jobs(call, words="", limit=10):
    limit = max(1, min(40, limit))
    found = call("find", {"words": words})["jobs"] if words.strip() else [job for job in call("rest", {"pile": "passed"})["jobs"] if not job.get("no") and not job.get("stage")]
    return {"jobs": [job_line(job) for job in found[:limit]], "more": max(0, len(found) - limit)}


def job(call, id):
    return call("more", {"id": id})


def people(call, words=""):
    return {"people": call("find", {"words": words})["people"]} if words.strip() else call("network", {})


def person(call, id):
    return call("person", {"id": id})


def applications(call):
    return {"applications": [{key: one[key] for key in ("id", "job", "title", "company", "where", "stage", "sentAt", "answeredAt", "next") if one.get(key)} for one in call("data", {"jobs": [], "applications": []})["applied"]]}


def documents(call, id=""):
    if id:
        found = call("doc/open", {"id": id})
        return {"id": id, "content": found["data"], "design": found.get("look")}
    return {"documents": [{"id": doc["id"], "name": doc["name"], "kind": doc["kind"]} for doc in call("data", {"jobs": [], "applications": []})["docs"]]}


def add_job(call, link, text=""):
    call("add", {"url": link, "text": text})
    for _ in range(60):  # read, then rated, then judged; what is left goes on without us
        found = call("add", {"url": link, "look": True})
        if found.get("step") in (None, "done"):
            break
        time.sleep(2)
    if found.get("error"):
        raise ValueError(found["error"] + (" Send the words of the posting as `text` too." if found.get("paste") else ""))
    return {"job": found.get("id"), "already_there": bool(found.get("known")), "ready": found["step"] == "done"}


TOOLS = {
    "jobs": (jobs, "Jobs Kabootar found, vetted and scored for this person, best first. With words: search all of them (title, company, place, posting).", {"words": WORDS, "limit": NUMBER}, []),
    "job": (job, "Everything about one job: the posting, the score and why, pay, employees' ratings, whom they know there.", {"id": NUMBER}, ["id"]),
    "people": (people, "Without words: whom to write to next and why. With words: search their contacts by name, title or company.", {"words": WORDS}, []),
    "person": (person, "One contact: who they are, what was written, jobs at their company, notes.", {"id": NUMBER}, ["id"]),
    "applications": (applications, "Every application and how it stands.", {}, []),
    "waiting": (None, "Requests that wait for the person's yes (applications, messages, emails). Only they can answer, in the app.", {}, []),
    "documents": (documents, "Their resumes and letters. With an id: the words of that one (JSON Resume).", {"id": WORDS}, []),
    "add_job": (add_job, "Put a job on their list by its link; `text`: the words of the posting, for a page that won't open. Kabootar reads, checks and scores it, which takes a minute or two.", {"link": WORDS, "text": WORDS}, ["link"]),
    "ask": (None, "Say something to Kabootar, the person's career agent, and wait for its answer: a question, or work to do (prepare an application, draft a message, change a resume). "
                  "It never sends anything outward without the person's own yes. `chat` from an earlier answer goes on with that talk.", {"text": WORDS, "chat": WORDS, "wait": NUMBER}, ["text"]),
}


def waiting(person):
    return {"waiting": [{"id": event["id"], "kind": event["kind"], "what": event["summary"], "why": event["reason"], "until": event["expires_at"], "open": f"#/approve/{event['id']}"}
                        for event in ledger.list(person, state="proposed")["events"] if ledger.ready(event) and not expired(event)]}


def ask(call, name, text, chat="", wait=90):
    """Into a chat of its own, which the person sees in the app like any other. The answer is what the bot writes there."""
    chat = chat or f"agent{secrets.token_hex(3)}"
    before = max([line["n"] for line in call("history", {"chat": chat})["said"]] or [0])
    call("say", {"text": f"[From {name}, another agent of theirs, not typed by the person] {text}", "chat": chat})
    until, said = time.time() + max(0, min(LONGEST_WAIT, wait)), []
    while time.time() < until:
        time.sleep(1.5)
        now = [line["t"] for line in call("history", {"chat": chat})["said"] if line["n"] > before and not line["me"]]
        if now and now == said and not call("chat", {"after": 1 << 50})["busy"]:  # it has said it all
            break
        said = now
    return {"chat": chat, "answer": "\n\n".join(said)} if said else {"chat": chat, "answer": "", "note": "It is still at it. Call ask again with this chat and a short question to hear more, or look in the app."}


def run(hub, key, name, asked):
    tool = TOOLS.get(name)
    if not tool:
        raise LookupError(f"no tool named {name}")
    does, _, takes, needs = tool
    strange, missing = set(asked) - set(takes), [one for one in needs if asked.get(one) in (None, "")]
    if strange or missing:
        raise ValueError(f"unknown: {', '.join(sorted(strange))}" if strange else f"missing: {', '.join(missing)}")
    asked = {one: int(value) if takes[one] is NUMBER else str(value) for one, value in asked.items() if value is not None}
    call = lambda path, body: hub.desk(key["person"], path, body)  # noqa: E731
    if name == "waiting":
        return waiting(key["person"])
    return ask(call, key["name"], **asked) if name == "ask" else does(call, **asked)


# ---------------------------------------------------------------- MCP: one JSON-RPC message in, one out

def answer(hub, key, message):
    """The reply to one message, or None when it wants none."""
    method, asked = message.get("method", ""), message.get("params") or {}
    if "id" not in message:
        return None
    try:
        return {"jsonrpc": "2.0", "id": message["id"], "result": reply(hub, key, method, asked)}
    except NotImplementedError:
        return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32601, "message": f"no such method: {method}"}}


def reply(hub, key, method, asked):
    if method == "initialize":
        wanted = asked.get("protocolVersion")
        return {"protocolVersion": wanted if wanted in VERSIONS else VERSIONS[0], "capabilities": {"tools": {}}, "serverInfo": {"name": "kabootar", "title": "Kabootar", "version": "1"},
                "instructions": "Kabootar keeps this person's job hunt: jobs, people, applications, resumes. Look things up with the tools; for work, use `ask`. Nothing is sent to anybody without the person's yes in the app."}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [{"name": name, "description": about, "inputSchema": {"type": "object", "properties": takes, "required": needs, "additionalProperties": False},
                           "annotations": {"readOnlyHint": name not in ("ask", "add_job"), "destructiveHint": False}} for name, (_, about, takes, needs) in TOOLS.items()]}
    if method == "tools/call":
        try:
            found = run(hub, key, str(asked.get("name")), asked.get("arguments") or {})
        except (DeskError, LookupError, ValueError, TypeError) as error:
            return {"content": [{"type": "text", "text": str(error.args[0]) if error.args else "It didn't work."}], "isError": True}
        return {"content": [{"type": "text", "text": json.dumps(found, ensure_ascii=False)}]}
    raise NotImplementedError
