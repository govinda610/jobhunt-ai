"""What a phone or laptop shows when it rings. A push itself is empty (push.py): the device wakes up and asks here what it has not shown
yet, so nothing personal passes through Google's or Apple's servers."""

import re
import time

from kabootar import store
from kabootar.signin import digest

KEEP = 200  # for each person
AT_ONCE = 3  # more than that since the device last asked: one notification for all of them
SHORT = 320  # words up to this long are shown whole on a phone, so they can be approved from there


def plain(text):
    """Words without the marks of bold, a link or a list."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text or "")
    text = re.sub(r"(?m)^\s*(#{1,6}|[-*>]|\d+\.)\s+", "", text)
    return re.sub(r"\s+", " ", re.sub(r"\*\*|__|`", "", text)).strip()


def add(person, title, body, page, tag, event=None, act=None):
    """`page`: where a tap leads. `tag`: a newer one with the same tag takes its place. `act`: the word on the button that says yes to `event`."""
    store.run("INSERT INTO notices (person, at, title, body, page, tag, event, act) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", person, time.time(), title[:120], body, page, tag, event, act)
    store.run("DELETE FROM notices WHERE person = ? AND id <= (SELECT MAX(id) FROM notices WHERE person = ?) - ?", person, person, KEEP)


def settled(person, event):
    """A request was answered or taken back: no device needs to hear of it any more."""
    store.run("DELETE FROM notices WHERE person = ? AND event = ?", person, event)


def settled_tag(person, tag):
    store.run("DELETE FROM notices WHERE person = ? AND tag = ?", person, tag)


def for_device(person, name):
    """What the device `name` (the digest of its push address) has not shown yet, oldest first."""
    device = next((row for row in store.every("SELECT * FROM push WHERE person = ?", person) if digest(row["endpoint"]) == name), None)
    after = device["told"] if device else (store.one("SELECT MAX(id) FROM notices WHERE person = ?", person)[0] or 1) - 1
    rows = [dict(row) for row in store.every("SELECT * FROM notices WHERE person = ? AND id > ? ORDER BY id", person, after)]
    if device and rows:
        store.run("UPDATE push SET told = ? WHERE endpoint = ?", rows[-1]["id"], device["endpoint"])
    newest = list({row["tag"]: row for row in rows}.values())
    if len(newest) <= AT_ONCE:
        return newest
    asks = sum(row["event"] is not None for row in newest)
    return [{"title": f"{len(newest)} new things", "body": ". ".join(row["title"] for row in newest[-4:]), "page": "#/approve/all" if asks else "#/chat/home", "tag": "many", "event": None, "act": None}]
