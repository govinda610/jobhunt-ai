"""One person's approvals: jh's rules (jh/act.py) over a ledger the bot cannot write.

Asked by the bot through the socket (kabootar/gate.py): propose, check, start, done, withdraw.
Asked by the person, from the app or a tap in Telegram: decide, undecide, send_own. Only these make a yes."""

import builtins
import json
import re
import threading
import time
from contextlib import contextmanager
from datetime import timedelta
from urllib.parse import urlsplit

from jh import act, db, prefs
from jh.jobs_store import normalize_url
from jh.timeutil import iso, parse, utc_now
from kabootar import store

HOLD_SECONDS = 30  # how long a yes can be called back before the bot hears of it
# LinkedIn's limits for the note of a connection request without Premium, as its help page gives them (linkedin.com/help/linkedin/answer/a563153, read
# on 28 Dec 2026): so many characters, so many notes a month. The app shows these; they are nowhere else.
NOTE_CHARACTERS, NOTES_A_MONTH = 200, 3
ACCOUNTS = {"linkedin.com": "linkedin", "naukri.com": "naukri", "indeed.com": "indeed", "glassdoor.com": "glassdoor", "glassdoor.co.in": "glassdoor"}  # sites where nothing can be sent without signing in
KINDS = {*prefs.DEFAULTS["modes"], *prefs.DEFAULTS["never_auto"], *act.WORDED, "test"}
BY_HAND = "app, by hand"
PUT_AWAY = timedelta(days=7)  # so long after a request ran out it still waits, asleep; then it is closed
OWN_KINDS = ("message", "first_message_known", "referral_ask", "connect", "email_send")
ASKED_BY_BOT = ("propose", "get", "check", "start", "done", "withdraw", "list", "count")
LOCK = threading.RLock()  # one decision at a time: a tap in Telegram and a click in the app can come together
Refused = act.Refused


def home(person):
    """Laid out like a workspace, so jh's own code (the audit) can work on it."""
    return store.HOME / "ledgers" / person


@contextmanager
def opened(person):
    folder = home(person)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    with LOCK:
        conn = db.connect(folder / db.DB_FILENAME)
        db.migrate(conn)
        try:
            with conn:
                yield conn
        finally:
            conn.close()


def policy(person):
    """What this person allows. It lives here, not in the bot's preferences.toml, which the bot can edit."""
    own = json.loads(store.person(person)["policy"])
    names = ("modes", "caps", "never_auto", "approval_ttl_hours")
    merged = {name: own.get(name, prefs.DEFAULTS[name]) for name in names}
    merged["modes"] = {**dict.fromkeys(prefs.DEFAULTS["modes"], "ask"), **own.get("modes", {})}  # nothing goes by itself until they say so
    merged["caps"] = {**prefs.DEFAULTS["caps"], **own.get("caps", {})}
    merged["premium"] = bool(own.get("premium"))  # LinkedIn Premium: as many notes as they like
    return merged


def shown(row):
    """An event as the app and the bot read it."""
    event = dict(row)
    event["card"] = json.loads(event["card"] or "{}")
    event["site"] = site_of(event)
    return event


def ready(event):
    """Something they can say yes to: words, or a filled form. The app counts the same way (`ready` in pages.js)."""
    if event["kind"] == "apply":
        try:
            return bool(json.loads(event["body"] or "{}").get("fields"))
        except (ValueError, AttributeError):
            return False
    return event["kind"] not in (*act.TO_PEOPLE, "email_send") or bool((event["body"] or "").strip())


def site_of(event):
    """The site a request goes through when it needs them signed in there; None when it needs no account I know of."""
    if event["kind"] in act.TO_PEOPLE and event["kind"] != "email_send":
        return None if "@" in (event["target"] or "") else "linkedin"
    if event["kind"] != "apply":
        return None
    try:
        address = json.loads(event["body"] or "{}").get("url")
    except (ValueError, AttributeError):
        address = None
    host = urlsplit(str(address or (event["card"].get("job") or {}).get("url") or "")).hostname or ""
    return next((site for name, site in ACCOUNTS.items() if host == name or host.endswith(f".{name}")), None)


def notes(person):
    """How many connection requests with a note they said yes to this month, and how many LinkedIn allows (`most`; None: any)."""
    with opened(person) as conn:
        used = conn.execute("SELECT COUNT(*) FROM events WHERE kind = 'connect' AND state IN ('approved', 'done') AND TRIM(COALESCE(body, '')) != '' AND approved_at >= ?", (iso(utc_now())[:7],)).fetchone()[0]
    return {"characters": NOTE_CHARACTERS, "month": NOTES_A_MONTH, "used": used, "most": None if policy(person)["premium"] else NOTES_A_MONTH}


def notes_left(person):
    counted = notes(person)
    return None if counted["most"] is None else max(0, counted["most"] - counted["used"])


def propose(person, kind, target, summary=None, payload_path=None, body=None, reason=None, card=None):
    """The bot asks. Returns jh's answer plus `replaced`: the request this one takes the place of."""
    if not (summary or "").strip() or not (reason or "").strip():
        raise act.Refused("the person can't decide on this: say what it is (--summary) and why it is worth doing (--why)")
    if kind == "apply" and not json.loads(card or "{}").get("job") and not json.loads(body or "{}").get("url"):
        raise act.Refused("an application needs its job (a job jh knows, or --job ID) or the address of the form (url in the payload)")
    check_shape(kind, body, json.loads(card or "{}"))
    target = whose(kind, target, json.loads(card or "{}"))
    require_allowed(person, kind, target, json.loads(card or "{}"))
    if kind == "apply" and body:
        form = json.loads(body)
        body = json.dumps({**form, "fields": [{key: value for key, value in field.items() if key != "sure"} for field in form.get("fields", [])]}, ensure_ascii=False)  # only the person is sure
    rules = policy(person)
    if rules["modes"].get(kind) == "auto":
        try:
            final_words({"kind": kind, "body": body, "card": card}, None, None, notes_left(person))
        except Refused:
            rules["modes"][kind] = "ask"  # something is missing that only they can fill in or judge
    with opened(person) as conn:
        spoken = conn.execute("SELECT 1 FROM events WHERE target = ? AND state = 'done'", (target,)).fetchone()
        if kind in act.WORDED and not spoken:
            rules["modes"][kind] = "ask"  # the first words to anyone always ask, whatever the bot called them
        before = conn.execute("SELECT * FROM events WHERE idem_key = ? AND state = 'proposed'", (f"{kind}:{target}",)).fetchone()
        for other in same_application(conn, {"id": before and before["id"], "kind": kind, "target": target, "body": body, "card": card}):
            if other["target"] == target:
                continue  # propose_event knows what to do with the same request
            if other["state"] == "done":
                card = json.dumps({**json.loads(card or "{}"), "before": {"id": other["id"], "at": other["done_at"]}}, ensure_ascii=False)  # said above the yes
            elif not act.is_stale(other, utc_now()):
                raise Refused(f"request {other['id']} already asks for this very application ({other['target']}): jh act withdraw {other['id']} first, or leave it")
        if before and kind == "apply":
            body = with_their_answers(person, before, body)
        result = act.propose_event(conn, rules, kind, target, summary, payload_path, utc_now(), body, reason, card)
    if before and before["id"] != result["id"]:
        result["replaced"] = before["id"]
    result.pop("callback")
    result["note"] = ("already answered or waiting" if result["existing"] else
                      "the person is asked in the app and in Telegram; you are woken when they say yes" if result["needs_approval"]
                      else "allowed by their settings: jh act start, do it, jh act done")
    return result


def whose(kind, target, card):
    """The one spelling of what a request is about. The card shows the person who and which job, so it must be the same one."""
    if kind not in KINDS:
        raise Refused(f"there is no such kind as {kind}: one of {', '.join(sorted(KINDS))}")
    job = (card.get("job") or {}).get("id")
    if kind == "apply" and job:
        if act.apply_job_id(kind, target) not in (None, job):
            raise Refused(f"the target is {target} and the card shows another job, {job}")
        return f"job:{job}"
    if kind in act.WORDED and target.startswith("contact:") and card.get("contact") and target != f"contact:{card['contact']}":
        raise Refused(f"the target is {target} and the card shows another person, {card.get('who')} (contact {card['contact']})")
    return target


def same_application(conn, event):
    """The other living requests for the same job, by its number or by the address of its form, newest first."""
    def names(row):
        card, form = json.loads(row["card"] or "{}"), row["body"] or "{}"
        address = json.loads(form).get("url") if form.startswith("{") else None
        return {name for name in (row["target"], f"job:{(card.get('job') or {}).get('id')}", address and normalize_url(address)) if name and name != "job:None"}
    if event["kind"] != "apply":
        return []
    mine = names(event)
    return [row for row in conn.execute("SELECT * FROM events WHERE kind = 'apply' AND state IN ('proposed', 'approved', 'done') AND id IS NOT ? ORDER BY id DESC", (event["id"],)).fetchall() if mine & names(row)]


def with_their_answers(person, before, body):
    """What the person typed into the version this one replaces goes along, unless the new one says something of its own there."""
    typed, form = store.get_state(person).get("form") or {}, json.loads(body)
    old = {field["q"]: (typed.get(f"{before['id']}:{number}"), field.get("a")) for number, field in enumerate(json.loads(before["body"] or "{}").get("fields", []))}
    for field in form["fields"]:
        theirs, was = old.get(field["q"], (None, None))
        if str(theirs or "").strip() and field.get("a") in (None, "", was):
            field |= {"a": theirs, "from": "You typed it"}
    return json.dumps(form, ensure_ascii=False)


def check_shape(kind, body, card):
    """The bot writes the card and the form: one that is put together wrongly is refused here, before anything has to show it."""
    files, job = card.get("attachments") or [], card.get("job") or {}
    if not isinstance(files, builtins.list) or not all(isinstance(file, str) for file in files) or not isinstance(job, dict):
        raise Refused("the attachments must be a list of file names, and the job an object")
    if kind == "apply":
        form = json.loads(body or "{}") or {}
        fields = form.get("fields", [])
        if form.get("url") and not re.match(r"https?://[^\s/]+", str(form["url"])):
            raise Refused("the address of the form begins with https://")
        if not isinstance(fields, builtins.list) or not all(isinstance(field, dict) and isinstance(field.get("q"), str) and field["q"] for field in fields):
            raise Refused('the form needs "fields": [{"q": "Question", "a": "Answer"}]')


def never(person):
    """Who the person said never to contact: contact id -> {name, url, email}. Kept here, where the bot can't take it back."""
    return store.get_state(person).get("never") or {}


def is_to(kind, target, card, contact, who):
    """Does this request reach that person? By their number, their profile or their address, whatever the bot called them."""
    if kind == "apply":
        return False
    said = f"{target or ''} {card.get('to') or ''} {card.get('url') or ''}"
    profile = act.profiles.IN_TEXT.search(said)
    return (target == f"contact:{contact}" or str(card.get("contact")) == contact or bool(profile and who["url"] and act.profiles.canonical(profile[0]) == who["url"])
            or bool(who["email"]) and who["email"].lower() in [address.lower() for address in act.profiles.ADDRESS.findall(said)])


def require_allowed(person, kind, target, card):
    barred = never(person)
    for contact, who in barred.items():
        if is_to(kind, target, card, contact, who):
            raise Refused(f"the person said never to contact {who['name']}: leave them alone")
    if barred and kind == "email_send" and not act.profiles.ADDRESS.search(f"{target} {card.get('to') or ''}"):
        raise Refused("say which address it goes to (--to): there are people they never want written to")


def set_never(person, contact, who):
    """Never contact this person (`who`: their name, profile and address), or, with None, allow it again. What waited for them is
    turned down, and what was approved and has not gone out is stopped. Returns those requests."""
    contact, barred = str(contact), never(person)
    if who is None:
        barred.pop(contact, None)
        store.put_state(person, "never", barred)
        return []
    store.put_state(person, "never", {**barred, contact: {key: who.get(key) or "" for key in ("name", "url", "email")}})
    waiting = [event for event in list(person)["events"] if event["direction"] == "out" and (event["state"] == "proposed" or (event["state"] == "approved" and not event["started_at"]))
               and is_to(event["kind"], event["target"], event["card"], contact, who)]
    for event in waiting:
        if event["state"] == "proposed":
            decide(person, event["id"], False, "app, never contact")
        else:
            withdraw(person, event["id"])
    return [event["id"] for event in waiting]


def get(person, id):
    with opened(person) as conn:
        return shown(act.get_event(conn, int(id)))


def look(person, id):
    """Any request by its number, however old, and the living one that took its place."""
    with opened(person) as conn:
        row = act.get_event(conn, int(id))
        event, heir = shown(row), heir_of(conn, row)
    if event["direction"] != "out":
        raise LookupError("no such request")
    return {"event": event, "newer": heir and heir["id"]}


def heir_of(conn, row):
    """The living request that has the place of this one: a replaced request keeps its number behind its name (act.propose_event)."""
    name = (row["idem_key"] or "").removesuffix(f"#{row['id']}")
    return conn.execute("SELECT * FROM events WHERE idem_key = ? AND id != ? AND state IN ('proposed', 'approved', 'done')", (name, row["id"])).fetchone()


def check(person, id):
    with opened(person) as conn:
        return act.check(conn, int(id))


def start(person, id, not_sent=None):
    with opened(person) as conn:
        event = act.get_event(conn, int(id))
        card = json.loads(event["card"] or "{}")
        require_allowed(person, event["kind"], event["target"], card)
        gone = [other for other in same_application(conn, event) if other["state"] == "done" or other["started_at"]]
        if gone and not card.get("again"):
            raise Refused(f"request {gone[0]['id']} for this job {'was sent' if gone[0]['state'] == 'done' else 'is being sent'}: an application goes out once. jh act withdraw {id}")
        return act.start(conn, policy(person), int(id), not_sent)


def done(person, id, seen=None, shot=False):
    with opened(person) as conn:
        return act.done(conn, int(id), seen, shot)


def withdraw(person, id):
    with opened(person) as conn:
        result = act.withdraw(conn, int(id))
    store.run("DELETE FROM releases WHERE person = ? AND event = ?", person, int(id))
    return result


def list(person, state=None, kind=None):  # noqa: A001 - named like the jh command it answers
    with opened(person) as conn:
        return {"events": [shown(row) for row in act.list_events(conn, state, kind)["events"]]}


def about_job(person, job_id):
    """Everything that was sent, or asked to be sent, about one job, newest first."""
    return [event for event in list(person)["events"] if event["direction"] == "out" and event["state"] in ("proposed", "approved", "done")
            and (event["target"] == f"job:{job_id}" or (event["card"].get("job") or {}).get("id") == job_id)]


def about_contact(person, contact, who):
    """Every message and request to one person, newest first."""
    return [event for event in list(person)["events"] if event["direction"] == "out" and event["state"] != "expired" and is_to(event["kind"], event["target"], event["card"], str(contact), who)]


def count(person):
    with opened(person) as conn:
        return dict(conn.execute("SELECT state, COUNT(*) FROM events GROUP BY state").fetchall())


# ---------------------------------------------------------------- the person's side

def decide(person, event_id, yes, by, body=None, subject=None, plain=False, again=False):
    """The person's yes or no. `body` and `subject` are what was on their screen: if they changed the words, those are
    the words that go out. `plain`: a connection request without its note. `again`: they know that they applied to this job before."""
    now, left = utc_now(), notes_left(person)
    with opened(person) as conn:
        row = act.get_event(conn, event_id)
        act.require_state(row, "proposed")
        if not yes:
            act.move(conn, event_id, "proposed", {"state": "rejected", "approved_by": by, "approved_at": iso(now)})
            return shown(act.get_event(conn, event_id))
        require_allowed(person, row["kind"], row["target"], json.loads(row["card"] or "{}"))
        if now > parse(row["expires_at"]):
            raise Refused("this request ran out of time: ask for a fresh check first")
        others = [other for other in same_application(conn, row) if other["state"] != "proposed"]
        if others and not again:
            raise Refused(f"you already {'applied to' if others[0]['state'] == 'done' else 'said yes to'} this job: open it in the app to do it a second time")
        words, card = final_words(row, "" if plain and row["kind"] == "connect" else body, subject, left, plain)
        card |= {"again": True} if others else {}
        hold = iso(now + timedelta(seconds=HOLD_SECONDS))
        act.move(conn, event_id, "proposed", {"state": "approved", "approved_by": by, "approved_at": iso(now), "hold_until": hold,
                                              "body": words, "card": json.dumps(card, ensure_ascii=False)})
        store.run("INSERT OR REPLACE INTO releases VALUES (?, ?, ?)", person, event_id, time.time() + HOLD_SECONDS)
        return shown(act.get_event(conn, event_id))


# The notice period and the day they can start: what they say is a decision of the day, so each form asks them again (`toCheck` in pages.js).
EACH_TIME = re.compile(r"notice[ -]?period|notice \(|days?.{0,12}notice|how soon|when (can|could|would) you (start|join|be available)|(earliest|available|availability|preferred|expected|proposed|desired).{0,25}(start|join)|days to join", re.IGNORECASE)


def each_time(question):
    return bool(EACH_TIME.search(question)) and "privacy" not in question.lower()


def final_words(row, body, subject, left=None, plain=False):
    """The text and the facts exactly as approved, with the person's own changes in them. `left`: how many notes LinkedIn still allows this month."""
    card = json.loads(row["card"] or "{}")
    words = row["body"] if body is None else body.strip()
    if words != row["body"] or (subject is not None and subject.strip() != (card.get("subject") or "")):
        card["changed_by_person"] = True
    if subject is not None:
        card["subject"] = subject.strip()
    if row["kind"] == "connect" and plain:
        card["without_note"] = True
        return words, card
    if row["kind"] in act.WORDED and not words:
        raise Refused("there are no words to send yet")
    if row["kind"] == "connect" and len(words) > NOTE_CHARACTERS:
        raise Refused(f"LinkedIn allows {NOTE_CHARACTERS} characters; this has {len(words)}")
    if row["kind"] == "connect" and left == 0:
        raise Refused(f"LinkedIn allows {NOTES_A_MONTH} notes a month without Premium, and this month's are used: send it without a note")
    if row["kind"] == "email_send" and not card.get("subject"):
        raise Refused("an email needs a subject")
    if row["kind"] == "apply" and words:
        empty = [field["q"] for field in json.loads(words)["fields"] if not str(field.get("a") or "").strip() and not field.get("optional")]
        if empty:
            raise Refused(f"still empty: {', '.join(empty[:3])}")
        unsure = [field["q"] for field in json.loads(words)["fields"] if each_time(field["q"]) and str(field.get("a") or "").strip() and not field.get("sure")]
        if unsure:
            raise Refused(f"say first whether this is still right: {', '.join(unsure[:3])}")
    return words, card


def by_hand(person, event_id):
    """The person sent this application themselves, on the site: it is done, and never goes a second time."""
    now = iso(utc_now())
    with opened(person) as conn:
        row = act.get_event(conn, event_id)
        if row["kind"] != "apply":
            raise Refused("only an application can be sent by your own hand")
        act.move(conn, event_id, "proposed", {"state": "done", "approved_by": BY_HAND, "approved_at": now, "done_at": now})
        return shown(act.get_event(conn, event_id))


def undecide(person, event_id):
    """Call a yes back while it is held, or take back a no, or "I sent it myself" at any time: nothing went out by our hand."""
    now = utc_now()
    with opened(person) as conn:
        row = act.get_event(conn, event_id)
        if row["state"] == "approved":
            waits = store.one("SELECT 1 FROM releases WHERE person = ? AND event = ?", person, event_id)  # the bot has not heard of it: they are not signed in to the site
            if row["started_at"] or not row["hold_until"] or (now >= parse(row["hold_until"]) and not waits):
                raise Refused("too late: it is already on its way")
        elif row["state"] != "rejected" and row["approved_by"] != BY_HAND:
            raise Refused(f"it is {row['state']}: nothing to take back")
        heir = heir_of(conn, row)
        if heir:
            raise Refused(f"there is a newer version of this, request {heir['id']}")
        reopen(conn, person, row)
    store.run("DELETE FROM releases WHERE person = ? AND event = ?", person, event_id)


def reopen(conn, person, row):
    """It waits for their answer again, with time to give it, and it is the living one of its name."""
    name, soonest = (row["idem_key"] or "").removesuffix(f"#{row['id']}"), iso(utc_now() + timedelta(hours=policy(person)["approval_ttl_hours"]))
    conn.execute("UPDATE events SET idem_key = idem_key || '#' || id WHERE idem_key = ? AND id != ?", (name, row["id"]))
    act.move(conn, row["id"], row["state"], {"state": "proposed", "approved_by": None, "approved_at": None, "done_at": None, "hold_until": None, "idem_key": name or None,
                                             "expires_at": max(row["expires_at"] or "", soonest)})


def anew(person, event_id):
    """The person wants to apply to this job a second time: the same form and resume as a request of its own, for them to change and to approve."""
    with opened(person) as conn:
        row = act.get_event(conn, event_id)
        if row["kind"] != "apply" or row["state"] != "done":
            raise Refused("only an application that went out can be made again")
        if heir_of(conn, row):
            raise Refused("a second one is there already")
        card = {key: value for key, value in json.loads(row["card"] or "{}").items() if key not in ("seen", "shot", "again", "changed_by_person")}
        form = json.loads(row["body"] or "{}")
        form["fields"] = [{key: value for key, value in field.items() if key != "sure"} for field in form.get("fields", [])]
        conn.execute("UPDATE events SET idem_key = ? WHERE id = ?", (f"{row['idem_key']}#{row['id']}", row["id"]))
        fresh = act.insert_event(conn, {**{key: row[key] for key in ("direction", "kind", "target", "summary", "payload_path", "reason", "idem_key")}, "created_at": iso(utc_now()), "state": "proposed",
                                        "body": json.dumps({key: value for key, value in form.items() if not key.endswith(("_pdf", "_sha256"))}, ensure_ascii=False),
                                        "card": json.dumps({**card, "before": {"id": row["id"], "at": row["done_at"]}}, ensure_ascii=False),
                                        "expires_at": iso(utc_now() + timedelta(hours=policy(person)["approval_ttl_hours"]))})
        return shown(act.get_event(conn, fresh))


def tidy(person):
    """Requests that ran out long ago are closed, and a yes that was never acted on and is too old by now waits for a new one.
    Returns those the person should hear of."""
    now, lasts = utc_now(), timedelta(hours=policy(person)["approval_ttl_hours"])
    with opened(person) as conn:
        conn.execute("UPDATE events SET state = 'expired' WHERE direction = 'out' AND state = 'proposed' AND expires_at < ?", (iso(now - PUT_AWAY),))
        late = conn.execute("SELECT * FROM events WHERE direction = 'out' AND state = 'approved' AND started_at IS NULL AND approved_at < ?", (iso(now - lasts),)).fetchall()
        for row in late:
            if row["approved_at"] < iso(now - PUT_AWAY):
                act.move(conn, row["id"], "approved", {"state": "expired"})
            else:
                reopen(conn, person, row)
        numbers = [row["id"] for row in late]
        asked = [shown(act.get_event(conn, row["id"])) for row in late if row["approved_at"] >= iso(now - PUT_AWAY)]
    for number in numbers:
        store.run("DELETE FROM releases WHERE person = ? AND event = ?", person, number)
    return asked


def stopped(person, event_id):
    """The person stopped it before Send was pressed: it waits for their yes again."""
    with opened(person) as conn:
        row = act.get_event(conn, event_id)
        if row["state"] != "approved" or row["started_at"]:
            raise Refused("too late to stop it")
        act.move(conn, event_id, "approved", {"state": "proposed", "approved_by": None, "approved_at": None, "hold_until": None})


def send_own(person, by, kind, target, body, reason, card, subject=None, plain=False):
    """The person starts something themselves (a referral ask from a job): asked and answered in one step."""
    if kind not in OWN_KINDS:
        raise Refused(f"{kind} cannot be started from the app")
    require_allowed(person, kind, target, card)
    rules = {**policy(person), "modes": {}}
    with opened(person) as conn:
        result = act.propose_event(conn, rules, kind, target, reason, None, utc_now(), body.strip(), reason, json.dumps(card, ensure_ascii=False))
        if result["state"] != "proposed":
            raise Refused("You already sent this, or it is on its way.")
    return decide(person, result["id"], True, by, body, subject, plain)


def due_releases():
    return store.every("SELECT person, event FROM releases WHERE at <= ?", time.time())


def old_card(source, row):
    """The facts of a request made before requests carried them: who it was for, and the job named in it."""
    target = row["target"] or ""
    number = re.search(r"\bjob[ :](\d+)", f"{target} {row['summary'] or ''}", re.IGNORECASE)
    job = int(number[1]) if number else int(target) if row["kind"] == "apply" and target.isdigit() else None
    address = re.search(r"[\w.+-]+@[\w.-]+", target)
    extra = {"to": address[0]} if row["kind"] == "email_send" and address else {}
    return act.make_card(source, act.profiles.contact_for(source, target), job, extra)


def adopt(person, jh_db):
    """Bring in the outward events of a ledger that lived in the bot's own jh.db, with their ids. Once per person."""
    import sqlite3
    source = sqlite3.connect(f"file:{jh_db}?mode=ro", uri=True)
    source.row_factory = sqlite3.Row
    with opened(person) as conn:
        columns = [column[1] for column in conn.execute("PRAGMA table_info(events)")]
        rows = source.execute("SELECT * FROM events WHERE direction = 'out'").fetchall()
        for row in rows:
            values = [row[name] if name in row.keys() else None for name in columns]
            conn.execute(f"INSERT OR IGNORE INTO events ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})", values)
        for row in conn.execute("SELECT id, kind, target, summary FROM events WHERE card IS NULL AND direction = 'out'").fetchall():
            conn.execute("UPDATE events SET card = ? WHERE id = ?", (old_card(source, row), row["id"]))
        # New ids start well above every id the old ledger could still show in a chat.
        conn.execute("INSERT OR IGNORE INTO events (id, created_at, direction, kind, state) VALUES (1000, ?, 'in', 'moved_here', 'logged')", (iso(utc_now()),))
    source.close()
    return len(rows)
