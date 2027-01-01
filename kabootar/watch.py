"""The person's browser on the server, live. Chrome sends a picture each time the page changes (Page.startScreencast); a still page
costs nothing, and nobody watching ends it. Beside the pictures it reads the form on the page, in a world of its own that the page
can't see: which boxes there are, what stands in them, which one is being filled in.

Events, one JSON object a line:
  {"at": "page", "url", "title", "tab", "tabs", "bot", "held", "doing", "box", "form"}   whenever one of them changed
  {"at": "picture", "picture": base64 JPEG, "width", "height"}                            only to those who asked for pictures
  {"at": "none", "why"}                                                                   there is no browser to look at"""

import json
import select
import threading
import time
import urllib.request

from jh import cdp

EVERY, SLOW = 0.12, 1  # seconds between two pictures at most: Chrome waits for our answer to the last one. Slow when only the cursor blinks
CALM = 4  # seconds without anything happening until it is slow
READ, SELDOM = 0.4, 1.5  # seconds between two looks at the form, and when the page doesn't change
STILL = 5  # seconds without a picture: one is asked for, in case another tab came to the front
QUIET = 15  # seconds until a sign of life, so that neither nginx nor a phone gives the line up
SHOTS = {"format": "jpeg", "quality": 62}

# what a page says about its form. Runs in an isolated world; passwords and codes are only "filled" or not.
READ_FORM = r"""(() => {
  const clean = (s) => (s || "").replace(/\s+/g, " ").replace(/\s*[*✱]\s*$/, "").trim().slice(0, 300);
  const seen = (e) => { const r = e.getBoundingClientRect(), c = getComputedStyle(e); return r.width > 0 && r.height > 0 && c.visibility !== "hidden" && c.display !== "none"; };
  const AROUND = '.application-question,[class*="fieldEntry"],[data-automation-id^="formField"],.field,.field-wrapper,fieldset,[role=group],[role=radiogroup],li';
  /* the words of a label without what the boxes inside it say: the choices of a list, the name on a button */
  const words = (label) => { const inside = label && [...label.querySelectorAll("select,textarea,button")].map((e) => e.innerText).filter(Boolean); return inside ? inside.reduce((all, one) => all.replace(one, " "), label.innerText) : ""; };
  const named = (e) => {
    const by = clean((e.getAttribute("aria-labelledby") || "").split(/\s+/).map((i) => i && document.getElementById(i)?.innerText).filter(Boolean).join(" "));
    const around = clean(e.closest(AROUND)?.querySelector('legend,.application-label,label,[class*="label"]')?.innerText);
    if (["radio", "checkbox"].includes(e.type)) return around || by || clean(words(e.labels?.[0]));
    const own = clean(words(e.labels?.[0])) || by || clean(e.getAttribute("aria-label"));
    return own && !/^(attach|upload|select\.*|choose file|drop.*)$/i.test(own) ? own : around || own || clean(e.placeholder) || e.name || "";
  };
  const must = (e, q) => e.required || e.getAttribute("aria-required") === "true" || /[*✱]\s*$/.test((words(e.labels?.[0]) || e.closest(AROUND)?.querySelector("legend,label")?.innerText || "").trim()) || /\(required\)/i.test(q);
  /* a password or a code: only that something stands there. A box that was a password once stays one, also when it shows its letters. */
  const hush = globalThis.hush ??= new WeakSet();
  const secret = (e) => { if (e.type === "password" || /one-time-code|cc-|password/.test(e.autocomplete || "") || /passw|passcode|one.?time|\botp\b|\bpin\b|\bcvv\b|(verification|security|access|login|confirmation|sms).{0,12}code|captcha|card number/i.test(named(e) + " " + e.name + " " + e.id)) hush.add(e); return hush.has(e); };
  const value = (e) => {
    if (e.type === "file") return [...e.files].map((f) => f.name).join(", ") || clean(e.closest(AROUND)?.innerText.match(/[\w ().-]+\.(pdf|docx?)\b/i)?.[0]);
    if (e.tagName === "SELECT") return e.selectedIndex > 0 || e.value ? clean(e.selectedOptions[0]?.text) : "";
    if (secret(e)) return e.value ? "filled" : "";
    if (e.value) return e.value.slice(0, 4000);
    if (e.isContentEditable) return e.innerText.trim().slice(0, 4000);
    if (e.getAttribute("role") === "combobox" || e.getAttribute("aria-haspopup") === "listbox") return clean(e.closest('[class*="control"],[class*="select"]')?.querySelector('[class*="singleValue"],[class*="single-value"],[class*="multiValue"]')?.innerText) || (e.tagName === "BUTTON" ? clean(e.innerText).replace(/^select one$/i, "") : "");
    return "";
  };
  const fields = new Map();
  for (const e of document.querySelectorAll('input,textarea,select,[contenteditable=true],button[aria-haspopup=listbox]')) {
    const tick = ["radio", "checkbox"].includes(e.type);
    if (["hidden", "submit", "button", "search", "image", "reset"].includes(e.type) && e.tagName === "INPUT" || /captcha/i.test(e.name + e.id) || !(tick || e.type === "file" || seen(e)) || e.closest("header,nav,footer,[role=search]")) continue;
    const q = named(e), key = tick ? "tick " + (e.name || q) : e, had = fields.get(key);
    const v = tick ? (e.checked ? clean(words(e.labels?.[0])) || "yes" : "") : value(e);
    if (had) { had.v = [had.v, v].filter(Boolean).join(", "); had.must ||= must(e, q); }
    else fields.set(key, { q, v, must: must(e, q) || e.type === "radio" && must(e.closest(AROUND) || e, q), kind: secret(e) ? "secret" : tick ? e.type : e.type === "file" ? "file" : e.tagName === "TEXTAREA" ? "long" : "text" });
  }
  let at = document.activeElement;
  while (at?.shadowRoot?.activeElement) at = at.shadowRoot.activeElement;
  const box = at?.matches?.('input,textarea,select,[contenteditable=true],button[aria-haspopup=listbox]') && seen(at) ? at.getBoundingClientRect() : null;
  const send = !!LAST_BUTTON(seen);
  return { fields: [...fields.values()].filter((f) => f.q), send, box: box && { x: box.x, y: box.y, w: box.width, h: box.height, q: named(at), top: scrollY } };
})()"""
# The button that hands a form in, in any language: one that says so, else the submit button after the boxes, unless it says there is more to come. Only for what the app shows; what leaves is judged at the door.
LAST_BUTTON = r"""((seen) => {
  const said = (b) => (b.innerText || b.value || b.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim();
  const ASIDE = "header,nav,footer,[role=search]", all = [...document.querySelectorAll('button,input[type=submit],[role=button]')].filter((b) => seen(b) && !b.closest(ASIDE));
  const boxes = [...document.querySelectorAll('input:not([type=hidden]):not([type=submit]):not([type=button]),textarea,select')].filter((e) => seen(e) && !e.closest(ASIDE)), last = boxes.at(-1);
  return all.findLast((b) => /^(submit|apply|send)( (my |your )?application)?$/i.test(said(b)))
    || last && all.find((b) => b.type === "submit" && b.form && b.form.contains(last) && last.compareDocumentPosition(b) & 4 && said(b) && !/^(next|continue|save|weiter|fortfahren|suivant|continuer|siguiente|continuar|avanti|volgende|search|sign in|log in)\b|^(次へ|下一步|继续|繼續|다음)|@/i.test(said(b)));
})"""
READ_FORM = READ_FORM.replace("LAST_BUTTON", LAST_BUTTON)
TO_THE_END = r"""(() => { const b = LAST_BUTTON((e) => e.getClientRects().length); b?.scrollIntoView({ block: "center" }); return !!b; })()""".replace("LAST_BUTTON", LAST_BUTTON)


class Watch:
    """`about()` is what the browser's own server says: who has it, and the tab the bot works in. `show(tab)` tells that server which
    tab the person's clicks go to, `start()` has it start Chrome."""

    def __init__(self, endpoint, about, show, start):
        self.endpoint, self.about, self.show, self.start = endpoint.rstrip("/"), about, show, start
        self.changed = threading.Condition()
        self.looking = {}  # who watches -> with pictures?
        self.wanted = ""  # the tab the person picked, until the bot goes to another
        self.bot = ""
        self.page, self.pages, self.picture, self.pictures = None, 0, None, 0
        self.stirred = 0  # when something last happened: a step of the bot, a click of the person
        self.thread = None

    # ------------------------------------------------------------ to the apps

    def events(self, pictures=True):
        me, page, picture = object(), 0, 0
        with self.changed:
            self.looking[me] = pictures
            if not self.thread:
                self.page = self.picture = None
                self.thread = threading.Thread(target=self.run, daemon=True)
                self.thread.start()
        try:
            while True:
                with self.changed:
                    self.changed.wait_for(lambda page=page, picture=picture: (self.page and self.pages != page) or (pictures and self.picture and self.pictures != picture), QUIET)
                    news = []
                    if self.page and self.pages != page:
                        page, news = self.pages, [self.page]
                    if pictures and self.picture and self.pictures != picture:  # always the newest: a slow line skips some, and never runs behind
                        picture = self.pictures
                        news.append(self.picture)
                yield from news or [None]
        finally:
            with self.changed:
                self.looking.pop(me, None)

    def tell(self, page=None, picture=None):
        with self.changed:
            if page and page != self.page:
                self.stir()
                self.page, self.pages = page, self.pages + 1
            if picture:
                self.picture, self.pictures = picture, self.pictures + 1
            self.changed.notify_all()

    def stir(self):
        self.stirred = time.monotonic()

    # ------------------------------------------------------------ from Chrome

    def tabs(self):
        with urllib.request.urlopen(f"{self.endpoint}/json/list", timeout=5) as answer:
            return [tab for tab in json.load(answer) if tab.get("type") == "page" and not tab["url"].startswith(("devtools:", "chrome-extension:"))]

    def choose(self, tabs, about):
        """The tab to show: the one they picked, the one the bot is in, else one with something on it."""
        bot = about.get("bot") or ""
        if bot and bot != self.bot and not about.get("held"):
            self.bot, self.wanted = bot, ""
        there = {tab["id"]: tab for tab in tabs}
        full = [tab for tab in tabs if tab["url"] not in ("", "about:blank") and not tab["url"].startswith("chrome://")]
        return there.get(self.wanted) or there.get(bot) or (self.page and there.get(self.page.get("tab"))) or (full or tabs or [None])[0]

    def run(self):
        while True:
            with self.changed:
                if not self.looking:
                    self.thread = None
                    return
            try:
                tabs = self.tabs()
                tab = self.choose(tabs, self.about() or {})
                if not tab:
                    raise OSError("no tab is open")
                self.watch(tab)
            except Exception as error:  # noqa: BLE001 - the tab was closed, or Chrome starts again; whatever it is, the next look is a new one
                if not isinstance(error, (OSError, ValueError, KeyError, RuntimeError)):
                    print(f"watch: {error!r}", flush=True)
                if not self.reachable():
                    self.tell({"at": "none", "why": str(error)[:200]})
                    self.wake_chrome()
                time.sleep(1)

    def wake_chrome(self):
        try:
            self.start()
        except Exception as error:  # noqa: BLE001 - tried again in a second
            print(f"watch: Chrome doesn't start: {error!r}", flush=True)

    def reachable(self):
        try:
            return bool(self.tabs())
        except Exception:  # noqa: BLE001
            return False

    def watch(self, tab):
        """One tab, until another is wanted or nobody watches."""
        self.show(tab["id"])
        with cdp.Connection(f"ws://{self.endpoint.partition('//')[2]}/devtools/page/{tab['id']}") as chrome:
            page = Page(chrome)
            page.ask("Page.enable")
            page.ask("Page.bringToFront")  # Chrome draws only the tab in front
            page.ask("Target.setAutoAttach", autoAttach=True, waitForDebuggerOnStart=False, flatten=True)  # forms inside a frame of another site
            casting, last, looked, owed, new = False, 0, 0, None, True
            while True:
                now = time.monotonic()
                with self.changed:
                    if not self.looking:
                        return
                    pictures = any(self.looking.values())
                if pictures != casting:
                    page.ask("Page.startScreencast", **SHOTS, maxWidth=1600, maxHeight=1200) if pictures else page.ask("Page.stopScreencast")
                    casting, last = pictures, 0
                if casting and now - last > STILL or not last and casting:
                    shot = page.call("Page.captureScreenshot", **SHOTS)["data"]
                    size = page.read("[innerWidth, innerHeight, Math.round(scrollY)]") or [0, 0, 0]
                    if not self.picture or self.picture["picture"] != shot:
                        self.tell(picture={"at": "picture", "picture": shot, "width": size[0], "height": size[1], "top": size[2]})
                    last = now = time.monotonic()
                if owed and now - last > (EVERY if now - self.stirred < CALM else SLOW):
                    page.ask("Page.screencastFrameAck", sessionId=owed)
                    owed = None
                if now - looked > (READ if new else SELDOM):
                    looked, new = now, False
                    if not self.look(tab["id"], page):
                        return
                for said in page.heard(0.05 if owed else 0.2):
                    if said.get("method") == "Page.screencastFrame":
                        frame = said["params"]
                        about = frame["metadata"]
                        last = time.monotonic()
                        self.tell(picture={"at": "picture", "picture": frame["data"], "width": round(about["deviceWidth"]), "height": round(about["deviceHeight"]), "top": round(about["scrollOffsetY"])})
                        owed, new = frame["sessionId"], True
                    elif said.get("method") == "Inspector.detached":
                        return

    def look(self, tab_id, page):
        """Who has the browser, the tabs, and the form on the page. False: another tab is to be shown."""
        about, tabs = self.about() or {}, self.tabs()
        now = self.choose(tabs, about)
        if not now or now["id"] != tab_id:
            return False
        form = page.form()
        self.tell({"at": "page", "url": now["url"], "title": now.get("title", ""), "tab": tab_id,
                   "tabs": [{"id": tab["id"], "title": (tab.get("title") or tab["url"])[:60]} for tab in tabs if tab["url"] not in ("", "about:blank") or tab["id"] == tab_id],
                   "bot": about.get("bot", ""), "held": bool(about.get("held")), "doing": about.get("doing", ""), "ago": min(about["ago"], 60) // 15 * 15 if about.get("ago") is not None else None,
                   "box": form["box"], "form": {"fields": form["fields"], "send": form["send"]}})
        return True

    # ------------------------------------------------------------ what the person does

    def pick(self, tab_id):
        self.wanted = tab_id

    def follow(self):
        """They gave it back: the picture goes where the bot goes."""
        self.wanted = ""

    def opened(self, before):
        """They opened a page, in a tab that was not there `before`: that one is shown."""
        new = [tab["id"] for tab in self.tabs() if tab["id"] not in before]
        self.wanted = new[0] if new else self.wanted

    def filled(self, tab):
        """(address, {question: what stands there}) of a tab, read afresh. Passwords and codes are left out."""
        url = next((one["url"] for one in self.tabs() if one["id"] == tab), "")
        if not url:
            return "", {}
        with cdp.Connection(f"ws://{self.endpoint.partition('//')[2]}/devtools/page/{tab}") as chrome:
            return url, {field["q"]: field["v"] for field in Page(chrome).form()["fields"] if field["kind"] != "secret"}

    def to_the_end(self):
        """Their Submit button comes into view, for them to press."""
        with cdp.Connection(f"ws://{self.endpoint.partition('//')[2]}/devtools/page/{self.page['tab']}") as chrome:
            page = Page(chrome)
            return any(page.read(TO_THE_END, session) for session in (None, *page.frames()))


class Page:
    """One tab over one connection: questions with an answer, and what Chrome says by itself in between."""

    def __init__(self, chrome):
        self.chrome, self.waiting, self.worlds, self.inside = chrome, [], {}, {}

    def ask(self, method, session=None, **params):
        """Without waiting for the answer."""
        self.chrome.next_id += 1
        self.chrome.send(json.dumps({"id": self.chrome.next_id, "method": method, "params": params, **({"sessionId": session} if session else {})}).encode())
        return self.chrome.next_id

    def call(self, method, session=None, **params):
        number = self.ask(method, session, **params)
        while True:
            said = self.next()
            if said.get("id") == number:
                if "error" in said:
                    raise RuntimeError(f"{method}: {said['error'].get('message')}")
                return said.get("result", {})
            if "method" in said:
                self.waiting.append(said)

    def next(self):
        said = json.loads(self.chrome.receive())
        method, params = said.get("method"), said.get("params", {})
        if method == "Target.attachedToTarget" and params["targetInfo"]["type"] == "iframe":
            self.inside[params["sessionId"]] = params["targetInfo"]["targetId"]
        elif method == "Target.detachedFromTarget":
            self.inside.pop(params["sessionId"], None)
        elif method == "Page.frameNavigated":
            self.worlds.clear()
        return said

    def heard(self, wait):
        """What came meanwhile, after at most `wait` seconds."""
        if not self.waiting and (self.chrome.buffer or select.select([self.chrome.sock], [], [], wait)[0]):
            said = self.next()
            if "method" in said:
                self.waiting.append(said)
        found, self.waiting = self.waiting, []
        return found

    def frames(self):
        """The sessions of frames that belong to other sites (Greenhouse inside an employer's page)."""
        if not self.inside:
            self.call("Target.setAutoAttach", autoAttach=True, waitForDebuggerOnStart=False, flatten=True)
        return list(self.inside)

    def read(self, code, session=None):
        """What `code` says about the page, in a world the page's own scripts can't see. None: the page is just changing."""
        for _ in range(2):
            try:
                if session not in self.worlds:
                    frame = self.call("Page.getFrameTree", session)["frameTree"]["frame"]["id"]
                    self.worlds[session] = self.call("Page.createIsolatedWorld", session, frameId=frame, worldName="kabootar")["executionContextId"]
                return self.call("Runtime.evaluate", session, expression=code, contextId=self.worlds[session], returnByValue=True)["result"].get("value")
            except RuntimeError:  # another page is there now
                self.worlds.pop(session, None)
        return None

    def form(self):
        found = self.read(READ_FORM) or {"fields": [], "send": False, "box": None}
        for session, frame in list(self.inside.items()):
            more = self.read(READ_FORM, session)
            if not more:
                continue
            found["fields"] += more["fields"]
            found["send"] = found["send"] or more["send"]
            if more["box"]:
                left, top = self.corner(frame)
                found["box"] = {key: value for key, value in more["box"].items() if key != "top"} | {"x": more["box"]["x"] + left, "y": more["box"]["y"] + top}
        return found

    def corner(self, frame):
        try:
            owner = self.call("DOM.getFrameOwner", frameId=frame)["backendNodeId"]
            return self.call("DOM.getBoxModel", backendNodeId=owner)["model"]["content"][:2]
        except RuntimeError:
            return 0, 0
