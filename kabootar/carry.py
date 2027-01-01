"""Send an approved LinkedIn message without a model. A program opens the person's own thread, compares who is on top of it with
who was approved, types the words, reads them back, looks at the top once more, and only then presses Send. Afterwards it finds the
message in that same thread and takes a picture. Whatever doesn't match stops it before anything went out. (On 2026-12-29 a model
clicked a name in LinkedIn's list, the open thread stayed another person's, and the words went to the wrong one.)"""

import base64
import json
import os
import re
import time
import unicodedata
import urllib.request

from jh import cdp

THREAD = re.compile(r"https://www\.linkedin\.com/messaging/thread/[\w=-]+/?")
PROFILE = re.compile(r"https://(?:\w+\.)?linkedin\.com/in/([^/?#\s]+)")
KINDS = ("message", "referral_ask", "first_message_known", "follow_up")

# Read in one go, so the name, the box and the messages belong to the same moment.
LOOK = """(() => {
  const seen = (all) => [...document.querySelectorAll(all)].filter((e) => e.getClientRects().length);
  const tops = seen('.msg-thread .msg-thread__link-to-profile, .msg-thread [class*="msg-thread__link-to-pro"]');
  const names = seen('.msg-thread .msg-entity-lockup__entity-title'), boxes = seen('.msg-thread .msg-form__contenteditable'), sends = seen('.msg-thread .msg-form__send-button');
  const spot = (e) => { const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; };
  let from = '';
  const said = [...document.querySelectorAll('.msg-thread .msg-s-event-listitem')].map((e) => {
    from = e.querySelector('.msg-s-message-group__name')?.innerText.trim() || from;
    return { from, text: e.querySelector('.msg-s-event-listitem__body')?.innerText || '' };
  });
  return { at: location.href, names: names.map((e) => e.innerText.trim()), links: tops.map((e) => e.href), box: boxes.length === 1 ? spot(boxes[0]) : null, typed: boxes[0]?.innerText || '',
    send: sends.length === 1 && !sends[0].disabled ? spot(sends[0]) : null, said };
})()"""


class NotSent(Exception):
    """Stopped before Send: nothing went out."""


class Lost(NotSent):
    """The page isn't built as this program knows it. Nothing is wrong with the person or the words: a model may find the way."""


class Stopped(NotSent):
    """By the person, who took the browser over."""


class Unsure(Exception):
    """Send was pressed, and the message is not to be seen: somebody has to look."""


def plain(name):
    """A name to compare: small letters without accents, titles in brackets and emoji gone."""
    name = unicodedata.normalize("NFKD", re.sub(r"\(.*?\)", " ", name or ""))
    return " ".join(re.sub(r"[^\w\s]|_", " ", "".join(c for c in name if not unicodedata.combining(c))).lower().split())


def words(text):
    return " ".join((text or "").split())


def way_to(card):
    """The page a message to this person starts from: their thread, else their profile. None: neither is known."""
    if THREAD.match(card.get("thread") or ""):
        return card["thread"]
    return card.get("url") if PROFILE.match(card.get("url") or "") else None


class Tab:
    """A tab of its own in the person's browser, beside those the agent uses."""

    def __init__(self):
        with urllib.request.urlopen(f"{os.environ.get('JH_CHROME_CDP', cdp.DEFAULT_ENDPOINT)}/json/version", timeout=10) as answer:
            self.chrome = cdp.Connection(json.load(answer)["webSocketDebuggerUrl"])
        self.id = self.chrome.call("Target.createTarget", url="about:blank", background=True)["targetId"]
        self.session = self.chrome.call("Target.attachToTarget", targetId=self.id, flatten=True)["sessionId"]
        self.call("Emulation.setFocusEmulationEnabled", enabled=True)
        self.call("Emulation.setDeviceMetricsOverride", width=1400, height=900, deviceScaleFactor=1, mobile=False)

    def call(self, method, **params):
        return self.chrome.call(method, session=self.session, **params)

    def open(self, url):
        self.call("Page.navigate", url=url)
        time.sleep(3)

    def read(self, script=LOOK):
        return self.call("Runtime.evaluate", expression=script, returnByValue=True, awaitPromise=True)["result"].get("value")

    def until(self, fits, seconds=30, script=LOOK):
        """What the page shows once `fits` is happy with it, else what it showed last."""
        end = time.time() + seconds
        while True:
            seen = self.read(script)
            if seen and fits(seen) or time.time() > end:
                return seen
            time.sleep(1)

    def click(self, spot):
        for kind, button, count in (("mouseMoved", "none", 0), ("mousePressed", "left", 1), ("mouseReleased", "left", 1)):
            self.call("Input.dispatchMouseEvent", type=kind, x=spot[0], y=spot[1], button=button, clickCount=count)

    def picture(self):
        return base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"])

    def close(self):
        try:
            self.chrome.call("Target.closeTarget", targetId=self.id)
        finally:
            self.chrome.sock.close()


def member(link):
    match = PROFILE.match(link or "")
    return match[1].lower() if match else ""


def require_them(seen, name, who=None):
    """Exactly one person on top of the thread, by the approved name, and by the member number found before."""
    names, links = {plain(one) for one in seen["names"]}, {member(link) for link in seen["links"]}
    if len(names) != 1 or len(links) != 1:
        raise Lost(f"I can't tell whose thread is open (it says: {', '.join(seen['names']) or 'nobody'})")
    if names != {plain(name)}:
        raise NotSent(f"the open thread is with {seen['names'][0]}, not with {name}")
    if who and links != {who}:
        raise NotSent(f"the open thread is with another {name} than before")
    return links.pop()


def send(tab, card, body, go, stopped=lambda: False):
    """Put `body` into the person's thread. `go()` is called right before Send and returns the approved words. Returns what was seen."""
    name, start = card["who"], way_to(card)
    if not start:
        raise NotSent(f"I know neither {name}'s profile nor the thread")
    open_thread(tab, name, start)
    seen = tab.until(lambda page: page["box"] and page["names"])
    if not seen["box"]:
        raise Lost("LinkedIn shows no box to write in there")
    who = require_them(seen, name)
    if PROFILE.match(card.get("url") or "") and who != member(card["url"]):  # the thread knows them by number, the list by address: LinkedIn itself says whether that is one person
        thread = seen["at"]
        tab.open(seen["links"][0])
        landed = tab.until(lambda url: member(url) and member(url) != who, 20, "location.href")
        if member(landed) != member(card["url"]):
            raise NotSent(f"the {name} of this thread has another profile ({landed}) than the one you approved")
        tab.open(thread)
        seen = tab.until(lambda page: page["box"] and page["names"])
        require_them(seen, name, who)
    if any(words(line["text"]) == words(body) for line in seen["said"]):
        go()
        return f"It stands in the thread with {seen['names'][0]} already."
    write(tab, seen, body)
    seen = tab.until(lambda page: page["send"] and words(page["typed"]) == words(body), 10)
    try:
        if words(seen["typed"]) != words(body) or not seen["send"]:
            raise Lost("the box doesn't hold exactly the approved words")
        require_them(seen, name, who)
        if stopped():
            raise Stopped("you stopped me")
        if words(go()) != words(body):
            raise NotSent("the approved words changed meanwhile")
    except Exception:
        empty(tab)
        raise
    before = len(seen["said"])
    tab.click(seen["send"])
    seen = tab.until(lambda page: len(page["said"]) > before and words(page["said"][-1]["text"]) == words(body), 25)
    try:
        require_them(seen, name, who)
        if len(seen["said"]) <= before or words(seen["said"][-1]["text"]) != words(body):
            raise NotSent("it is not in the thread")
    except NotSent as error:
        raise Unsure(str(error)) from None
    return f"It stands last in the thread with {seen['names'][0]}."


def open_thread(tab, name, start):
    tab.open(start)
    if THREAD.match(start):
        return
    link = tab.until(bool, 25, f"""(() => {{
      const main = document.querySelector('main'), title = main?.querySelector('h1, h2');
      const to = [...(main?.querySelectorAll('a[href*="/messaging/compose"]') || [])].find((e) => e.getClientRects().length);
      return title && to && {{ name: title.innerText.trim(), to: to.href }};
    }})()""")
    if not link:
        raise Lost(f"{name}'s profile has no Message button that I can find: you may not be connected")
    if plain(link["name"]) != plain(name):
        raise NotSent(f"that profile is {link['name']}'s, not {name}'s")
    tab.open(link["to"])


def write(tab, seen, body):
    tab.click(seen["box"])
    time.sleep(0.5)
    if words(seen["typed"]):
        empty(tab)
    tab.call("Input.insertText", text=body)
    time.sleep(1.5)


def empty(tab):
    """Nothing half written is left in their box."""
    tab.call("Runtime.evaluate", expression="document.querySelector('.msg-thread .msg-form__contenteditable')?.focus(); document.execCommand('selectAll'); document.execCommand('delete')")
