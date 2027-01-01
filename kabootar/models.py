"""Which model does what, chosen by the person in the app, and what it costs. The choice stands in the [models] table of
profile/preferences.toml; `tend` carries it to where models are used, and puts the spare one in for a while when the chosen one
costs too much this month or doesn't answer. Nothing here calls a model.

What is in place now is kept in the workspace, .models.json: {"spare": {kind: {"why", "until"}}, "month", "usd", "requests": the last one counted,
"now": {kind: model}, "thinking"}. bot/live/index.js reads the last two, to keep the bot's own helpers on these models."""

import json
import os
import re
import subprocess
import threading
import time
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jh import prefs
from kabootar import workspace

KINDS = ("chat", "write", "quick", "work", "sort")
USUAL = prefs.DEFAULTS["models"]
BEST, SPARE = USUAL["chat"], USUAL["spare"]
THINKING = ("low", "medium", "high")
FIRST_TO_SAVE = ("work", "sort")  # these change to the spare model at SAVE_AT of the month's money, the others only when it is gone
SAVE_AT = 0.7
LONG_PAGE = 100_000  # tokens of the bot's conversation: a model paid by use reads them all again at every step, and at 40 times the price after an hour's pause
QUIET = 600  # seconds since the last message before it is asked to turn the page
COOLING = (50_000, 2700, 3400)  # a page of this many tokens is turned after this long without a word, and before the hour is over: what wakes the bot next (a routine, often) reads it anew at the full price
TRY_AGAIN = 3600  # seconds until a model that did not answer is tried again
PLANS = ("zai", "qwen-token-plan-individual", "minimax", "kimi-coding", "antigravity", "agy", "claude-bridge", "openai-codex")  # paid by the month, whatever is used
IST = timezone(timedelta(hours=5, minutes=30))
NAME = re.compile(r"[a-z0-9-]+/[\w.:/-]{2,80}")
LOCK = threading.Lock()


def chosen(home):
    path = home / prefs.PREFERENCES_RELATIVE_PATH
    said = tomllib.loads(path.read_text()).get("models", {}) if path.exists() else {}
    return {**USUAL, **said}


def choose(home, changes):
    path = home / prefs.PREFERENCES_RELATIVE_PATH
    text = path.read_text()
    for key, value in changes.items():
        if key in (*KINDS, "spare") and NAME.fullmatch(str(value)):
            value = str(value)
        elif key == "thinking" and value in THINKING:
            pass
        elif key == "cap_usd" and 0 <= float(value) <= 5000:
            value = round(float(value))
        else:
            raise ValueError(f"no such choice: {key}")
        text = prefs.set_toml(text, "models", key, value)
    path.write_text(text)
    with LOCK:
        keep(home, {**state(home), "spare": {}})  # a new choice gets its chance at once


def state(home):
    try:
        return json.loads((home / ".models.json").read_text())
    except (OSError, ValueError):
        return {}


def keep(home, found):
    draft = home / ".models.json.new"
    draft.write_text(json.dumps(found))
    draft.replace(home / ".models.json")


def now(home, kind):
    """The model for this kind of work at this moment."""
    use = chosen(home)
    away = state(home).get("spare", {}).get(kind)
    return use["spare"] if away and away["until"] > time.time() else use[kind]


# ---------------------------------------------------------------- what there is

CATALOG = {"at": 0, "found": []}


def catalog():
    """[{"id", "models": [{"id", "images"}]}] of every provider this account is signed in to, as pi lists them."""
    if time.time() - CATALOG["at"] > 6 * 3600 or not CATALOG["found"]:
        done = subprocess.run(["pi", "--list-models"], capture_output=True, text=True, timeout=60, check=False, stdin=subprocess.DEVNULL)
        found = {}
        for row in (line.split() for line in done.stdout.splitlines()[1:]):
            if len(row) >= 6 and not re.search(r"-\d{8}$", row[1]):  # a dated copy of a model that is there already
                found.setdefault(row[0], []).append({"id": row[1], "images": row[-1] == "yes"})
        CATALOG.update(at=time.time(), found=[{"id": provider, "plan": provider in PLANS, "models": sorted(models, key=lambda model: newest(model["id"]), reverse=True)} for provider, models in sorted(found.items())])
    return CATALOG["found"]


def newest(name):
    return [int(number) for number in re.findall(r"\d+", name)] or [0]


# ---------------------------------------------------------------- what it costs

def month():
    return datetime.now(IST).strftime("%Y-%m")


def count(home, bot_dir):
    """Dollars this month at the providers that charge for each use, from Pots' own list of every request to a model: also those that only keep
    its cache warm, which the conversation doesn't show. Pots keeps the list for a week; it is read here every two minutes. Under LOCK."""
    found = state(home)
    if found.get("month") != month():
        found |= {"month": month(), "usd": 0}
    begin = datetime.now(IST).replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000
    newest = next((row["n"] or 0 for row in workspace.ask_log(bot_dir, "SELECT MAX(rowid) AS n FROM gw_spans WHERE name = 'pi.ai.request'")), 0)
    seen = found.pop("seen", None)  # until 30 Dec 2026 this was counted from the conversation: what came before is in `usd` already
    since = found.get("requests", 0 if seen is None else newest)
    if newest > since:
        found["usd"] += workspace.ask_log(bot_dir, """SELECT COALESCE(SUM(json_extract(attributes, '$."cost.total"')), 0) AS usd FROM gw_spans
                                                      WHERE name = 'pi.ai.request' AND rowid > ? AND rowid <= ? AND start_at >= ? AND json_extract(attributes, '$.provider') NOT IN (SELECT value FROM json_each(?))""",
                                          since, newest, begin, json.dumps(PLANS))[0]["usd"]
    keep(home, {**found, "requests": newest})
    return found["usd"]


def add_cost(home, usd):
    """A small call the app made itself (kabootar/words.py)."""
    with LOCK:
        found = state(home)
        if found.get("month") == month():
            keep(home, {**found, "usd": found["usd"] + usd})


# ---------------------------------------------------------------- carrying it out

def tend(home, bot_dir, ask_bot, stuck):
    """Put the right model everywhere. `ask_bot(method, path, body)`: Pots' own socket. `stuck`: why the bot's model doesn't answer, or None.
    Returns sentences the person should hear."""
    with LOCK:
        use, usd = chosen(home), count(home, bot_dir)
        found = state(home)
        before, away = found.get("spare", {}), {}
        for kind in KINDS:
            was = before.get(kind)
            costs = use[kind].split("/")[0] not in PLANS
            if costs and usd >= use["cap_usd"] * (SAVE_AT if kind in FIRST_TO_SAVE else 1):
                away[kind] = {"why": "money", "until": time.time() + 40 * 86400}  # the count starts anew each month
            elif was and was["why"] == "silent" and was["until"] > time.time():
                away[kind] = was
        if stuck and "chat" not in away and use["chat"] != use["spare"] and in_place(bot_dir) == use["chat"]:
            for kind in KINDS:  # no credit left, or their servers are down: what else goes there would fail as well
                if use[kind].split("/")[0] == use["chat"].split("/")[0]:
                    away.setdefault(kind, {"why": "silent", "until": time.time() + TRY_AGAIN})
        keep(home, {**found, "spare": away, "thinking": use["thinking"], "now": {kind: use["spare"] if kind in away else use[kind] for kind in KINDS}})
    put_in_place(bot_dir, now(home, "chat"), use["thinking"])
    follow_routines(ask_bot, now(home, "work"))
    shorten(bot_dir, ask_bot)
    return news(use, before, away, usd)


def shorten(bot_dir, ask_bot):
    """A long page is turned: the bot writes its notes and begins a fresh one; its log and memory stay. Pots itself would wait until the model can't hold more."""
    if in_place(bot_dir).split("/")[0] in PLANS or (ask_bot("GET", "/status", None) or {"busy": True}).get("busy"):
        return
    used, quiet = (ask_bot("GET", "/context", None) or {}).get("used", 0), time.time() - last_word(bot_dir) / 1000
    cooling = used >= COOLING[0] and COOLING[1] <= quiet <= COOLING[2]
    if not cooling and (used < LONG_PAGE or quiet < QUIET):
        return
    ask_bot("POST", "/wake", {"from": "kabootar", "id": f"long-page-{int(time.time() // TRY_AGAIN)}", "note":  # the same name within an hour is one wake
            f"Housekeeping, nothing for the person: your page has about {used // 1000},000 tokens and every step reads all of it, at their cost. Turn the page now. First bring notes.md up to date: "
            "what is open and true now, whom you wait for, what you promised (short; leave out what is over or stands in jh). What must last goes into memory. "
            "Then pots turn-page with a short note to yourself. Don't write to the person about it."})


def last_word(bot_dir):
    rows = workspace.ask_log(bot_dir, "SELECT MAX(at) AS at FROM gw_events")
    return rows[0]["at"] or 0 if rows else 0


def news(use, before, away, usd):
    new = {kind: gone["why"] for kind, gone in away.items() if kind not in before}
    spare = use["spare"]
    if not use["cap_usd"]:  # they want nothing that costs by use: no news
        new = {kind: why for kind, why in new.items() if why != "money"}
    if new.get("chat") == "silent":
        return [f"{use['chat']} doesn't answer right now. I go on with {spare} and try it again in an hour."]
    if new.get("chat") == "money":
        return [f"This month's ${use['cap_usd']} for models is used up. I go on with {spare} until the 1st, or until you raise the limit: Me, Models."]
    if new.get("work") == "money":
        return [f"${usd:.0f} of this month's ${use['cap_usd']} for models is used. What I do while you're away now runs on {spare}, so that our talks and your letters keep the better one."]
    return []


def in_place(bot_dir):
    return json.loads((bot_dir / "bot.json").read_text())["model"]


def put_in_place(bot_dir, model, thinking):
    """Pots reads bot.json again by itself."""
    path = bot_dir / "bot.json"
    bot = json.loads(path.read_text())
    if (bot["model"], bot.get("thinking")) == (model, thinking):
        return
    draft = path.with_name(".bot.json.new")
    draft.write_text(json.dumps({**bot, "model": model, "thinking": thinking}, indent=2))
    os.chmod(draft, path.stat().st_mode & 0o777)
    draft.replace(path)


def follow_routines(ask_bot, model):
    """Helpers that start by the clock name their model in the routine."""
    for routine in (ask_bot("GET", "/routines", None) or {}).get("routines", []):
        if routine.get("child") and routine.get("model") != model:
            again = {"name": routine["name"], "child": routine["child"], "model": model, "cron": routine.get("cron"), "every": routine.get("every_ms"), "thinking": routine.get("thinking")}  # no timeout: Pots reports one for helpers too, and refuses it back
            ask_bot("POST", "/routines/add", {key: value for key, value in again.items() if value is not None})


def overview(home):
    found = state(home)
    return {"use": chosen(home), "now": {kind: now(home, kind) for kind in KINDS}, "usd": round(found.get("usd", 0), 2) if found.get("month") == month() else 0, "providers": catalog()}


def for_words(kind):
    """The model of a small call (kabootar/words.py) in this process's workspace."""
    home = os.environ.get("JH_HOME")
    return now(Path(home), kind) if home else SPARE


def spare():
    home = os.environ.get("JH_HOME")
    return chosen(Path(home))["spare"] if home else SPARE
