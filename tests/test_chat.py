"""What stands behind the chat: the words as they come and Stop, the models the person picks, the form read from the page, the page of a
document. Nothing here reaches a real bot, browser or model."""

import json
import os
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

for name in [name for name in os.environ if name.startswith(("JH_", "KABOOTAR_"))]:  # whoever runs this, a bot in its own workspace too
    del os.environ[name]

from jh import prefs, resume, templating  # noqa: E402
from kabootar import live, models, paper, watch, workspace  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
CHROME = next((path for path in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", shutil.which("google-chrome"), shutil.which("chromium")) if path and Path(path).exists()), None)


def folder(test):
    found = tempfile.TemporaryDirectory(dir="/tmp", prefix="kc")  # short: a Unix socket's path has a limit
    test.addCleanup(found.cleanup)
    return Path(found.name)


class LiveTests(unittest.TestCase):
    def setUp(self):
        self.top = folder(self)
        self.bot = self.top / "bots" / "career"
        self.bot.mkdir(parents=True)
        self.addon = socket.socket(socket.AF_UNIX)
        self.addCleanup(self.addon.close)
        self.addon.bind(str(self.top / "live.sock"))
        self.addon.listen()
        for name, answer in {"working_in": ["home"], "main_is_busy": False, "newest_line": (1, 1)}.items():
            patch = mock.patch.object(workspace, name, return_value=answer)
            patch.start()
            self.addCleanup(patch.stop)
        self.live = live.Live(self.bot)
        self.link = self.addon.accept()[0]
        self.addCleanup(self.link.close)
        self.heard = []
        threading.Thread(target=lambda: [self.heard.append(event) for event in self.live.events()], daemon=True).start()

    def bot_says(self, *events):
        self.link.sendall("".join(json.dumps(event) + "\n" for event in events).encode())

    def wait(self, true):
        end = time.time() + 5
        while not true() and time.time() < end:
            time.sleep(0.02)
        self.assertTrue(true(), self.heard)

    def test_words_reach_the_app_and_one_who_comes_later_gets_what_was_missed(self):
        self.bot_says({"at": "begin", "run": 1}, {"at": "text", "run": 1, "n": 0, "from": 0, "text": "Hel"}, {"at": "text", "run": 1, "n": 0, "from": 3, "text": "lo", "whole": True, "to": "terminal:#dm-asha"})
        self.wait(lambda: any(event and event.get("whole") for event in self.heard))
        self.assertEqual([event["at"] for event in self.heard], ["idle", "begin", "text", "text"])
        late = self.live.events()
        self.assertEqual([next(late)["at"], next(late)["text"]], ["begin", "Hello"])
        self.bot_says({"at": "end", "run": 1, "stopped": False})
        self.wait(lambda: self.heard[-1]["at"] == "end")

    def test_stop_ends_the_answer_and_the_helpers(self):
        calls = []
        with mock.patch.object(live.shutil, "which", return_value=None):
            said = self.live.stop(lambda *asked: calls.append(asked) or {"result": "Stopped 3. Stopped 4."})
        self.assertEqual(json.loads(self.link.recv(200)), {"do": "stop"})
        self.assertEqual((said, calls[0][:2]), ({"stopped": True, "helpers": 2}, ("POST", "/children/stop")))

    def test_without_the_add_on_stop_says_that_it_reached_nobody(self):
        self.live.link = None
        with mock.patch.object(live.shutil, "which", return_value=None):
            self.assertFalse(self.live.stop(lambda *asked: "No children are running")["stopped"])


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.home = folder(self) / "workspace"
        (self.home / "profile").mkdir(parents=True)
        (self.home / "profile" / "preferences.toml").write_text(prefs.TEMPLATE)
        self.bot = self.home.parent
        (self.bot / "bot.json").write_text(json.dumps({"model": "zai/glm-5.3-flash", "thinking": "low", "channels": []}))
        self.routines, self.usd = [{"name": "prepare", "child": "x", "model": "old/one", "cron": "0 10 * * *", "timeout_ms": 600000}, {"name": "backup", "run": "y"}], 0
        self.busy, self.used, self.woken = False, 40_000, []
        patch = mock.patch.object(models, "count", side_effect=lambda home, bot: self.usd)
        patch.start()
        self.addCleanup(patch.stop)

    def pots(self, method, path, body):
        if method == "POST":
            if "timeout" in body and "child" in body:
                return None  # Pots: "--timeout is for --run"
            if path == "/wake":
                self.woken.append(body)
                return {}
            self.routines[0] = {**self.routines[0], **body}
        if path in ("/status", "/context"):
            return {"busy": self.busy, "used": self.used}
        return {"routines": self.routines}

    def tend(self, stuck=None):
        return models.tend(self.home, self.bot, self.pots, stuck)

    def test_the_choice_is_put_where_models_are_used(self):
        models.choose(self.home, {"chat": "zai/glm-5.3", "thinking": "high"})
        self.assertEqual(self.tend(), [])
        bot = json.loads((self.bot / "bot.json").read_text())
        self.assertEqual((bot["model"], bot["thinking"], bot["channels"]), ("zai/glm-5.3", "high", []))
        self.assertEqual((self.routines[0]["model"], self.routines[0]["cron"]), (models.SPARE, "0 10 * * *"))
        self.assertEqual(models.state(self.home)["now"], {"chat": "zai/glm-5.3", "write": models.BEST, "quick": models.BEST, "work": models.SPARE, "sort": models.SPARE})  # for bot/live/index.js
        self.assertIn("# which model does what", (self.home / "profile" / "preferences.toml").read_text())

    def test_a_long_page_is_turned_when_it_costs_and_nobody_is_talking(self):
        self.tend()
        self.assertEqual(self.woken, [])
        self.used = 420_000
        for busy, last, wanted in ((True, 0, 0), (False, time.time() * 1000, 0), (False, 0, 1)):
            self.busy = busy
            with mock.patch.object(models, "last_word", return_value=last):
                self.tend()
            self.assertEqual(len(self.woken), wanted)
        self.assertIn("420,000 tokens", self.woken[0]["note"])
        models.choose(self.home, {"chat": "zai/glm-5.3"})  # paid by the month: Pots' own limit is enough
        self.tend()
        self.assertEqual(len(self.woken), 1)

    def test_a_middling_page_is_turned_just_before_reading_it_gets_dear(self):
        for used, minutes, wanted in ((95_000, 20, 0), (95_000, 50, 1), (95_000, 90, 0), (40_000, 50, 0)):
            self.used, self.woken = used, []
            with mock.patch.object(models, "last_word", return_value=(time.time() - minutes * 60) * 1000):
                self.tend()
            self.assertEqual(len(self.woken), wanted, (used, minutes))

    def test_nonsense_is_refused(self):
        for wrong in ({"chat": "a b"}, {"thinking": "wild"}, {"cap_usd": -1}, {"colour": "red"}):
            with self.assertRaises(ValueError):
                models.choose(self.home, wrong)

    def test_the_work_done_alone_saves_first_then_everything(self):
        models.choose(self.home, {"work": models.BEST, "cap_usd": 100})
        self.usd = 71
        self.assertIn("$71", self.tend()[0])
        self.assertEqual([models.now(self.home, kind) for kind in ("chat", "write", "work")], [models.BEST, models.BEST, models.SPARE])
        self.assertEqual(self.tend(), [])  # said once
        self.usd = 101
        self.assertIn("used up", self.tend()[0])
        self.assertEqual({models.now(self.home, kind) for kind in models.KINDS}, {models.SPARE})
        models.choose(self.home, {"cap_usd": 300})
        self.tend()
        self.assertEqual(models.now(self.home, "chat"), models.BEST)

    def test_a_model_that_does_not_answer_rests_for_an_hour(self):
        self.tend()
        self.assertIn("doesn't answer", self.tend("overloaded")[0])
        self.assertEqual(json.loads((self.bot / "bot.json").read_text())["model"], models.SPARE)
        self.assertEqual({models.now(self.home, kind) for kind in models.KINDS}, {models.SPARE})  # no credit: the others would fail too
        with mock.patch.object(models.time, "time", return_value=time.time() + models.TRY_AGAIN + 5):
            self.tend()
            self.assertEqual(models.now(self.home, "chat"), models.BEST)


class MoneyTests(unittest.TestCase):
    def test_every_request_that_costs_is_counted_once(self):
        with tempfile.TemporaryDirectory() as folder:
            bot, home = Path(folder), Path(folder) / "workspace"
            home.mkdir()
            log = sqlite3.connect(bot / "bot.sqlite")
            self.addCleanup(log.close)
            log.execute("CREATE TABLE gw_spans (span_id TEXT PRIMARY KEY, name TEXT, start_at INTEGER, end_at INTEGER, attributes TEXT)")
            now = time.time() * 1000

            def asked(provider, usd, at=now, name="pi.ai.request"):
                log.execute("INSERT INTO gw_spans VALUES (hex(randomblob(8)), ?, ?, ?, ?)", (name, at, at, json.dumps({"provider": provider, "cost.total": usd})))
                log.commit()
            self.assertEqual(models.count(home, bot), 0)
            for one in (("anthropic", 1.5), ("anthropic", 0.25), ("zai", 9), ("anthropic", 40, now - 32 * 86400e3), ("anthropic", 7, now, "wake")):
                asked(*one)
            self.assertEqual(models.count(home, bot), 1.75)
            self.assertEqual(models.count(home, bot), 1.75)
            models.add_cost(home, 0.5)
            asked("anthropic", 1)
            self.assertEqual(models.count(home, bot), 3.25)
            models.keep(home, {"month": models.month(), "usd": 11, "seen": 21562})  # as it was counted before: not counted again
            self.assertEqual(models.count(home, bot), 11)
            asked("anthropic", 2)
            self.assertEqual(models.count(home, bot), 13)


class PaperTests(unittest.TestCase):
    data = json.loads((REPO / "jh" / "resume_templates" / "sample.json").read_text())

    def filled(self, design, content):
        ready = {**content, "page": "A4", "paper": "a4"}
        return templating.fill((resume.GALLERY / design / "template.html").read_text(), ready, "html", ("{{", "}}"))

    def test_the_page_with_places_is_the_page_that_is_printed(self):
        for design in ("modern", "serif"):
            marked = self.filled(design, paper.joined(templating.prepare(paper.mark(self.data)), self.data))
            self.assertEqual(paper.without_marks(marked), self.filled(design, templating.prepare(self.data)), design)
            shown = paper.spans(marked)
            self.assertFalse(set(shown) & {paper.BEGIN, paper.THEN, paper.END})
            for place in ("basics.summary", "work.0.highlights.0", "skills.0.keywords"):
                self.assertIn(f'class="blk" data-p="{place}"', shown)
            self.assertIn('class="when" data-p="work.0"', shown)

    def test_words_with_marks_of_their_own_stay_words(self):
        content = {**self.data, "basics": {**self.data["basics"], "summary": "<script>alert(1)</script> a & b"}}
        shown = paper.spans(self.filled("modern", paper.joined(templating.prepare(paper.mark(content)), content)))
        self.assertNotIn("<script>alert", shown)

    def test_margins_as_the_printer_takes_them(self):
        self.assertEqual(paper.margins("@page { size: A4; margin: 1in 0.5in }"), [96, 48, 96, 48])
        self.assertEqual(paper.margins("p { margin: 3px }"), [37.8] * 4)

    def test_only_fonts_are_handed_out(self):
        for name in ("../../etc/passwd-00", "nothing-like-it-00", "x"):
            with self.assertRaises((workspace.NotFound, FileNotFoundError)):
                paper.font(name)


@unittest.skipUnless(shutil.which("node"), "no node here")
class MergeTests(unittest.TestCase):
    """docs.js, run by node: the person and the bot change one document at the same time."""

    def run_js(self, code):
        source = (REPO / "kabootar" / "web" / "docs.js").read_text()
        head = "const D = {docs: {}}, esc = (s) => s, S = {}, icon = () => '', KB = {}, addEventListener = () => {};"
        done = subprocess.run(["node", "-e", f"{head}\n{source}\nconsole.log(JSON.stringify({code}))"], capture_output=True, text=True, timeout=20, check=True)
        return json.loads(done.stdout)

    def both(self, was, mine, theirs):
        """The list both made, and the number each of my lines has in it."""
        return self.run_js(f"(() => {{ const moved = new Map(); const all = threeWay({json.dumps({'l': was})}, {json.dumps({'l': mine})}, {json.dumps({'l': theirs})}, '', moved).l; "
                           f"return [all, {json.dumps(mine)}.map((_, n) => +newPlace('l.' + n, moved).slice(2))]; }})()")

    def test_lines_cut_joined_and_removed_while_the_bot_changes_others(self):
        for name, mine, theirs, wanted in (
            ("joined two", ["A", "B C", "D"], ["A", "B", "C", "D new"], ["A", "B C", "D new"]),
            ("removed one", ["A", "C", "D"], ["A new", "B", "C", "D"], ["A new", "C", "D"]),
            ("removed the last", ["A", "B", "C"], ["A new", "B", "C", "D"], ["A new", "B", "C"]),
            ("cut one in two", ["A", "B1", "B2", "C", "D"], ["A", "B", "C new", "D"], ["A", "B1", "B2", "C new", "D"]),
            ("typed below a new line", ["A", "B typed", "C", "D"], ["zero", "A", "B", "C", "D"], ["zero", "A", "B typed", "C", "D"]),
            ("both changed one", ["A", "mine", "C", "D"], ["A", "theirs", "C", "D"], ["A", "mine", "C", "D"]),
            ("both added", ["A", "B", "C", "D", "mine"], ["A", "B", "C", "D", "theirs"], ["A", "B", "C", "D", "theirs", "mine"]),
        ):
            with self.subTest(name):
                self.assertEqual(self.both(["A", "B", "C", "D"], mine, theirs)[0], wanted)

    def test_any_two_changes_keep_what_each_did_and_every_line_its_number(self):
        wrong = self.run_js("""(() => {
          let seed = 7; const dice = (n) => (seed = (seed * 48271) % 2147483647) % n, wrong = [];
          const edit = (list, who) => { list = [...list]; for (let i = dice(3) + 1; i--; ) { const n = dice(list.length + 1), d = dice(3); d === 0 ? list.splice(n, 0, who + dice(1e6)) : list.length && (d === 1 ? list.splice(n % list.length, 1) : (list[n % list.length] = who + dice(1e6))); } return list; };
          for (let run = 0; run < 4000 && wrong.length < 3; run++) {
            const was = Array.from({ length: dice(7) }, (_, i) => "w" + i), mine = edit(was, "m"), theirs = edit(was, "t"), moved = new Map(), all = threeWay(was, mine, theirs, "l", moved);
            const mineNew = mine.filter((x) => x[0] === "m"), back = threeWay(was, mine, was, "l"), other = threeWay(was, was, theirs, "l");
            const numbered = mine.every((x, n) => x[0] !== "m" || all[+newPlace("l." + n, moved).slice(2)] === x);
            if (!mineNew.every((x) => all.includes(x)) || !equal_(back, mine) || !equal_(other, theirs) || !numbered || new Set(all).size !== all.length) wrong.push({ was, mine, theirs, all });
          }
          return wrong; })()""")
        self.assertEqual(wrong, [])

    def test_what_was_typed_goes_on_top_of_what_the_bot_wrote(self):
        was = {"basics": {"summary": "old"}, "work": [{"highlights": ["one", "two", "three"]}]}
        mine = {"basics": {"summary": "old"}, "work": [{"highlights": ["one", "two!", "three"]}]}
        theirs = {"basics": {"summary": "new"}, "work": [{"highlights": ["zero", "one", "two", "three"]}]}
        self.assertEqual(self.run_js(f"threeWay({json.dumps(was)}, {json.dumps(mine)}, {json.dumps(theirs)})"), {"basics": {"summary": "new"}, "work": [{"highlights": ["zero", "one", "two!", "three"]}]})

    def test_a_page_belongs_to_one_posting_only(self):
        source = (REPO / "kabootar" / "web" / "run.js").read_text()
        rule = source[source.index("function samePosting"):source.index("/* the field of the application")]
        for page, posting, wanted in (
            ("https://boards.greenhouse.io/embed/job_app?for=acme&token=2", "https://boards.greenhouse.io/embed/job_app?for=acme&token=1", False),
            ("https://boards.greenhouse.io/embed/job_app?for=acme&token=1&utm_source=x", "https://boards.greenhouse.io/embed/job_app?for=acme&token=1", True),
            ("https://jobs.lever.co/other/abc", "https://jobs.lever.co/acme/123", False),
            ("https://jobs.lever.co/", "https://jobs.lever.co/acme/123", False),
            ("https://jobs.lever.co/acme/123/apply", "https://jobs.lever.co/acme/123?lever-source=LinkedIn", True),
            ("https://jobs.lever.co/acme/1234", "https://jobs.lever.co/acme/123", False),
            ("https://acme.example/careers", "https://acme.example/", False),
        ):
            done = subprocess.run(["node", "-e", f"{rule}\nconsole.log(samePosting({json.dumps(page)}, {json.dumps(posting)}))"], capture_output=True, text=True, timeout=20, check=True)
            self.assertEqual(done.stdout.strip(), json.dumps(wanted), page)

    def test_bold_marks_stay_whole(self):
        self.assertEqual(self.run_js('["a **b****c** d", "x** y**", "** **", "n**o**p"].map(tidy)'), ["a **bc** d", "x **y**", " ", "n**o**p"])


FORM = """<!doctype html><title>Apply</title><body><form>
<label>Full name * <input id="name" required></label><label>Email <input type="email" value="a@example.com"></label>
<label>Password <input type="password" value="very secret"></label><label>Verification code <input value="very secret too"></label>
<fieldset><legend>Can you start in Pune? *</legend><label><input type="radio" name="p" value="y" required> Yes</label><label><input type="radio" name="p" value="n"> No</label></fieldset>
<label>Notice period * <select required><option value="">Select</option><option>30 days</option></select></label>
<input type="hidden" name="token" value="t"><button>Submit application</button></form></body>"""


@unittest.skipUnless(CHROME, "no Chrome here")
class WatchTests(unittest.TestCase):
    def test_a_form_is_read_from_the_page_and_pictures_come(self):
        top = folder(self)
        (top / "form.html").write_text(FORM)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        chrome = subprocess.Popen([CHROME, "--headless=new", "--no-first-run", "--disable-gpu", f"--remote-debugging-port={port}", f"--user-data-dir={top}/p", (top / "form.html").as_uri()],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: (chrome.terminate(), chrome.wait(10)))
        looking = watch.Watch(f"http://127.0.0.1:{port}", lambda: {}, lambda tab: None, lambda: None)
        page = picture = None
        end = time.time() + 30
        for event in looking.events():
            if event and event["at"] == "picture":
                picture = event
            if event and event["at"] == "page" and event["form"]["fields"]:
                page = event
            if page and picture or time.time() > end:
                break
        fields = {field["q"]: field for field in page["form"]["fields"]}
        self.assertEqual({q: (field["v"], bool(field["must"])) for q, field in fields.items()},
                         {"Full name": ("", True), "Email": ("a@example.com", False), "Password": ("filled", False), "Verification code": ("filled", False), "Can you start in Pune?": ("", True), "Notice period": ("", True)})
        self.assertNotIn("very secret", json.dumps(page))
        self.assertTrue(page["form"]["send"])
        self.assertEqual(looking.filled(page["tab"])[1], {"Full name": "", "Email": "a@example.com", "Can you start in Pune?": "", "Notice period": ""})
        self.assertEqual(looking.filled("no such tab"), ("", {}))
        self.assertGreater(len(picture["picture"]), 1000)


if __name__ == "__main__":
    unittest.main()
