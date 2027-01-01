"""The app and the approval service, end to end: the real socket, web server and desk, a fake Telegram, and the real jh."""

import base64
import getpass
import gzip
import hashlib
import hmac
import http.client
import itertools
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlencode
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
ROOT = tempfile.TemporaryDirectory(dir="/tmp", prefix="kb")  # short: a Unix socket's path has a limit
TOP = Path(ROOT.name)
# Whoever runs the tests, a bot in its own workspace too: nothing here may reach the real one, its approval service or its keys.
for name in [name for name in os.environ if name.startswith(("JH_", "KABOOTAR_"))]:
    del os.environ[name]
os.environ.update(HOME=str(TOP), JH_HOME=str(TOP / "nowhere"), KABOOTAR_HOME=str(TOP / "home"), KABOOTAR_DESKS=str(TOP / "desks"), KABOOTAR_SAFES=str(TOP / "safes"))

from jh import act, prefs, remote  # noqa: E402
from jh.shared import UsageError, open_db  # noqa: E402
from kabootar import hub as hubs  # noqa: E402
from kabootar import carry, door, ledger, push, safe, signin, store, telegram, web, words, workspace  # noqa: E402
from kabootar.gate import Gate  # noqa: E402

ME = getpass.getuser()
NUMBERS = itertools.count(5000)  # no job gets the number of one an earlier test took away
NOTE = "Hi Asha, I saw your post about the agents role."
CHAT, STRANGER = 4242, 999
TOKEN = "12345:real-token"
FAKE_PASSWORD = "tea stall at five"


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class FakeTelegram(BaseHTTPRequestHandler):
    calls, updates, number = [], [], [100]

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        body = dict(parse_qsl(body.decode())) if "urlencoded" in self.headers["Content-Type"] else json.loads(body or b"{}")
        method = self.path.rsplit("/", 1)[1]
        assert f"/bot{TOKEN}/" in self.path
        result = True
        if method == "getMe":
            result = {"id": 12345, "username": "kabootar_test_bot", "first_name": "K"}
        elif method == "getUpdates":
            result = [item for item in self.updates if item["update_id"] >= body.get("offset", 0)]
            if not result:
                time.sleep(0.05)
        else:
            self.number[0] += 1
            self.calls.append((method, body))
            result = {"message_id": self.number[0]}
        data = json.dumps({"ok": True, "result": result}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def wait_for(check, seconds=6):
    until = time.time() + seconds
    while time.time() < until:
        found = check()
        if found:
            return found
        time.sleep(0.03)
    raise AssertionError("it did not happen in time")


class Base(unittest.TestCase):
    @classmethod
    def start(cls):
        """Everything once, for all the classes below."""
        (TOP / "desks" / ME).mkdir(parents=True, exist_ok=True)
        (TOP / "safes" / ME).mkdir(parents=True, exist_ok=True)
        cls.workspace = TOP / "bots" / "career" / "workspace"
        cls.bin = TOP / "bin"
        cls.bin.mkdir(exist_ok=True)
        for name in ("gws", "ws"):
            tool = cls.bin / name
            tool.write_text('#!/bin/sh\necho \'{"token_valid": true}\'\n')
            tool.chmod(0o755)
        cls.gate_path = str(TOP / "gate.sock")
        cls.env = {**os.environ, "PATH": f"{cls.bin}:{os.environ['PATH']}", "JH_HOME": str(cls.workspace), "JH_GATE": cls.gate_path, "JH_GATE_HOME": str(cls.workspace),
                   "KABOOTAR_DESK": str(TOP / "desks" / ME / "desk.sock"), "KABOOTAR_USER": ME, "PYTHONPATH": str(REPO), "HOME": str(TOP), "JH_SAFE": str(TOP / "safes" / ME / "safe.sock")}
        subprocess.run([sys.executable, "-m", "jh.cli", "init"], cwd=REPO, env=cls.env, check=True, capture_output=True)
        store.prepare()
        if not store.person("asker"):
            store.add_person("asker", "Asker Person", ME, owner=True, state="ready")
            store.add_person("other", "Other Person", "nobody-here", state="ready")
        fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeTelegram)
        threading.Thread(target=fake.serve_forever, daemon=True).start()
        cls.patch = mock.patch.object(telegram, "API", f"http://127.0.0.1:{fake.server_address[1]}")
        cls.patch.start()
        cls.port, cls.bots_port = free_port(), free_port()
        cls.hub = hubs.Hub(f"http://127.0.0.1:{cls.port}")
        Base.deliver, cls.hub.deliver = staticmethod(cls.hub.deliver), lambda person, event, name, note: cls.hub.desk(person, "wake", {"id": name, "note": note})  # the safe's own way is in WallTests
        cls.hub.telegram = telegram.Telegram(cls.hub, TOKEN, cls.hub.url)
        telegram.serve_bots(TOKEN, cls.bots_port, cls.hub.url)
        for work in (Gate(cls.gate_path, cls.hub.act).serve_forever, cls.hub.telegram.run, cls.hub.release):
            threading.Thread(target=work, daemon=True).start()
        web.serve(cls.hub, cls.port)
        cls.desk = subprocess.Popen([sys.executable, "-m", "kabootar.desk"], cwd=REPO, env=cls.env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        cls.safe = subprocess.Popen([sys.executable, "-m", "kabootar.safe"], cwd=REPO, env={**cls.env, "KABOOTAR_SAFE": cls.env["JH_SAFE"], "KABOOTAR_BOT_USER": ME}, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        wait_for(lambda: (TOP / "desks" / ME / "desk.sock").exists() and Path(cls.env["JH_SAFE"]).exists())

    def setUp(self):
        with ledger.opened("asker") as conn:
            conn.execute("DELETE FROM events")
        for table in ("releases", "telegram_asks", "telegram_updates", "telegram_links", "sessions", "agent_keys", "tries", "codes", "state", "push", "notices"):
            store.run(f"DELETE FROM {table}")
        store.run("DELETE FROM logins")
        store.set_person("asker", policy="{}")
        FakeTelegram.calls.clear()
        self.channel = self.workspace.parent / "terminal" / "platform.jsonl"
        self.channel.unlink(missing_ok=True)

    def jh(self, *args, expect=0):
        done = subprocess.run([sys.executable, "-m", "jh.cli", *args, "--json"], cwd=REPO, env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, expect, done.stdout + done.stderr)
        return json.loads(done.stdout)

    def contact(self, name="Asha Verma", connected="yes"):
        return self.jh("contact", "add", name, "--profile-url", f"https://www.linkedin.com/in/{name.lower().replace(' ', '-')}", "--connected", connected)["id"]

    def told_the_bot(self):
        """What the app wrote into the bot's own channel."""
        lines = map(json.loads, self.channel.read_text().splitlines()) if self.channel.exists() else ()
        return "\n".join(line["text"] for line in lines if line["person"] == workspace.APP)

    def ask(self, words=NOTE, name="Asha Verma"):
        contact = self.contact(name)
        note = TOP / "note.txt"
        note.write_text(words)
        return self.jh("act", "propose", "--kind", "message", "--target", f"contact:{contact}", "--payload", str(note), "--summary", "Write to Asha", "--why", "Asha is hiring for the agents role.")["id"]

    def ask_to_connect(self, name="Meera Iyer"):
        """A request the bot carries out itself, in the browser."""
        contact, note = self.contact(name, connected="no"), TOP / "note.txt"
        note.write_text("Hello there")
        return self.jh("act", "propose", "--kind", "connect", "--target", f"contact:{contact}", "--payload", str(note), "--summary", "Connect", "--why", "They hire.")["id"]

    # what a browser does
    def http(self, method, path, body=None, cookies=None, csrf="", origin=None, kind="application/json"):
        line = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        self.addCleanup(line.close)
        headers = {"Cookie": "; ".join(f"{key}={value}" for key, value in (cookies or {}).items()), "X-Kabootar": csrf}
        if body is not None:
            headers["Content-Type"] = kind
        if origin:
            headers["Origin"] = origin
        line.request(method, path, None if body is None else json.dumps(body), headers)
        answer = line.getresponse()
        content = answer.read()
        for value in answer.headers.get_all("Set-Cookie") or []:
            name, _, rest = value.partition("=")
            if cookies is not None:
                cookies[name] = rest.split(";")[0]
        return answer.status, json.loads(content) if (answer.headers.get("Content-Type") or "").startswith("application/json") else answer

    def signed_in(self, person="asker"):
        cookies = {"kb": signin.begin_session(person, "test")}
        return cookies, signin.session(cookies["kb"])["csrf"]

    def post(self, path, body, who=None):
        cookies, csrf = who or self.signed_in()
        return self.http("POST", f"/api/{path}", body, cookies, csrf)

    # what a phone with Telegram does
    def connect_telegram(self, chat=CHAT, person="asker"):
        token = self.hub.telegram_link(person)
        store.run("UPDATE telegram_links SET chat = ? WHERE person = ?", chat, person)
        return token

    def update(self, **what):
        number = max((item["update_id"] for item in FakeTelegram.updates), default=0) + 1
        FakeTelegram.updates.append({"update_id": number, **what})
        wait_for(lambda: int(store.get_meta("telegram_offset") or 0) > number)

    def tap(self, data, message, chat=CHAT):
        self.update(callback_query={"id": "q", "data": data, "from": {"id": chat}, "message": {"message_id": message, "chat": {"id": chat, "type": "private"}}})

    def telegram_ask(self, event):
        return wait_for(lambda: store.one("SELECT message FROM telegram_asks WHERE event = ?", event))["message"]


def setUpModule():
    Base.start()


def tearDownModule():
    for program in (Base.desk, Base.safe):
        program.terminate()
        program.wait()
    Base.patch.stop()


class GateTests(Base):
    def test_the_bot_asks_and_only_the_person_says_yes(self):
        event = self.ask()
        self.assertEqual(self.jh("act", "check", str(event), expect=2)["ok"], False)
        self.jh("act", "approve", str(event), "--by", "telegram:@4242", expect=2)
        self.assertEqual(ledger.get("asker", event)["state"], "proposed")
        status, answer = self.post("decide", {"id": event, "yes": True})
        self.assertEqual((status, answer["event"]["state"]), (200, "approved"))

    def test_the_bot_cannot_call_the_persons_side(self):
        event = self.ask()
        with mock.patch.dict(os.environ, {"JH_GATE": self.gate_path}):
            for op in ("decide", "undecide", "send_own", "adopt", "opened", "policy"):
                with self.assertRaises(remote.GateError):
                    remote.call(op, event_id=event, yes=True, by="app")
        self.assertEqual(ledger.get("asker", event)["state"], "proposed")

    def test_settings_in_the_bots_own_files_change_nothing(self):
        settings = self.workspace / "profile" / "preferences.toml"
        before = settings.read_text()
        self.addCleanup(settings.write_text, before)
        settings.write_text(before.replace('message = "ask"', 'message = "auto"').replace("never_auto = [", "never_auto = [] #"))
        self.assertEqual(ledger.get("asker", self.ask())["state"], "proposed")

    def test_a_yes_can_be_called_back_then_starts_once(self):
        event = self.ask_to_connect()
        self.post("decide", {"id": event, "yes": True})
        self.assertIn("call event", self.jh("act", "start", str(event), expect=2)["error"])
        self.post("undecide", {"id": event})
        self.assertEqual(ledger.get("asker", event)["state"], "proposed")
        with mock.patch.object(ledger, "HOLD_SECONDS", 0):
            self.post("decide", {"id": event, "yes": True})
            time.sleep(1.1)
        self.assertEqual(self.jh("act", "start", str(event))["body"], "Hello there")
        self.jh("act", "start", str(event), expect=2)
        self.assertEqual(self.post("undecide", {"id": event})[0], 400)
        self.assertEqual(self.jh("act", "done", str(event), "--seen", "it says Pending")["state"], "done")

    def test_the_bot_is_woken_after_the_wait_and_not_before(self):
        event = self.ask()
        self.post("decide", {"id": event, "yes": True})
        time.sleep(1.5)
        self.assertEqual(self.told_the_bot(), "")
        store.run("UPDATE releases SET at = 0")
        wait_for(lambda: f"jh act start {event}" in self.told_the_bot())

    def test_the_words_on_the_persons_screen_are_the_words_that_go_out(self):
        event = self.ask()
        self.post("decide", {"id": event, "yes": True, "body": "Hi Asha, mine is better."})
        row = ledger.get("asker", event)
        self.assertEqual((row["body"], row["card"]["changed_by_person"]), ("Hi Asha, mine is better.", True))

    def test_the_person_starts_a_request_from_a_job(self):
        contact = self.contact("Farah Khan")
        card = {"who": "Farah Khan", "company": "Acme", "contact": contact, "job": {"id": 1, "title": "Analyst"}, "evil": "x"}
        asked = {"kind": "referral_ask", "contact": contact, "body": "Hi Farah, would you refer me?", "reason": "You worked together.", "card": card}
        status, answer = self.post("own", asked)
        event = ledger.get("asker", answer["event"]["id"])
        self.assertEqual((status, event["state"], event["body"], event["target"]), (200, "approved", asked["body"], f"contact:{contact}"))
        self.assertEqual((event["card"]["who"], "evil" in event["card"], event["approved_by"]), ("Farah Khan", False, "app"))
        self.assertIn("already sent", self.post("own", asked)[1]["error"])
        self.assertEqual(self.post("own", {**asked, "kind": "public_post"})[0], 400)
        self.post("undecide", {"id": event["id"]})
        self.assertEqual(ledger.get("asker", event["id"])["state"], "proposed")

    def test_no_words_no_yes(self):
        event = self.ask()
        self.assertEqual(self.post("decide", {"id": event, "yes": True, "body": "  "})[0], 400)
        self.assertEqual(ledger.get("asker", event)["state"], "proposed")

    def test_a_request_nobody_could_judge_never_reaches_the_person(self):
        before = len(ledger.list("asker")["events"])
        for args in (["paid_action", "x:1"], ["profile_edit", "profile:headline", "--summary", "New headline"], ["proposal", "gig:1", "--why", "It pays well."]):
            said = self.jh("act", "propose", "--kind", args[0], "--target", *args[1:], expect=2)
            self.assertIn("can't decide on this", said["error"])
        form = TOP / "no-address.json"
        form.write_text(json.dumps({"fields": [{"q": "Notice", "a": "60 days"}]}))
        self.assertIn("needs its job", self.jh("act", "propose", "--kind", "apply", "--target", "somewhere", "--payload", str(form), "--summary", "Apply", "--why", "It fits.", expect=2)["error"])
        self.assertEqual(len(ledger.list("asker")["events"]), before)

    def test_another_workspace_never_asks_the_person(self):
        """The bot ran the tests of this repository on the server, and their made-up requests stood in the person's list."""
        before = len(ledger.list("asker")["events"])
        with tempfile.TemporaryDirectory() as other:
            for env, more in ((self.env, ["--home", other]), ({**self.env, "JH_HOME": other}, [])):
                for args in (["init"], ["act", "propose", "--kind", "paid_action", "--target", "x:1", "--summary", "Pay", "--why", "A test."]):
                    done = subprocess.run([sys.executable, "-m", "jh.cli", *args, *more, "--json"], cwd=REPO, env=env, capture_output=True, text=True)
                    self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(len(ledger.list("asker")["events"]), before)

    def test_new_words_are_a_new_request(self):
        first = self.ask()
        second = self.ask("Hi Asha, other words.")
        self.assertNotEqual(first, second)
        self.assertEqual(self.post("decide", {"id": first, "yes": True})[0], 400)

    def test_a_request_that_ran_out_of_time_is_not_approved_but_asked_again(self):
        event = self.ask()
        with ledger.opened("asker") as conn:
            conn.execute("UPDATE events SET expires_at = '2020-01-01T00:00:00Z'")
        self.assertEqual(self.post("decide", {"id": event, "yes": True})[0], 400)
        self.assertEqual(self.post("again", {"id": event})[0], 200)
        self.assertIn(f"asked for request {event} after all", self.told_the_bot())

    def test_the_first_words_to_someone_always_ask(self):
        store.set_person("asker", policy=json.dumps({"modes": {"message": "auto"}}))
        event = self.ask(name="New Friend")
        self.assertEqual(ledger.get("asker", event)["state"], "proposed")

    def test_without_the_service_nothing_goes_out(self):
        event = self.ask()
        broken = {**self.env, "JH_GATE": str(TOP / "gone.sock")}
        done = subprocess.run([sys.executable, "-m", "jh.cli", "act", "start", str(event), "--json"], cwd=REPO, env=broken, capture_output=True, text=True)
        self.assertEqual(done.returncode, 2)

    def test_an_application_needs_every_answer_and_carries_the_pdf_it_was_approved_with(self):
        folder = self.workspace / "out" / "acme"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "resume.json").write_text((REPO / "jh/resume_templates/sample.json").read_text())
        form = folder / "answers.json"
        form.write_text(json.dumps({"url": "https://jobs.acme.test/1", "template": "modern", "fields": [{"q": "Name", "a": "Asker"}, {"q": "Notice period", "a": ""}]}))
        job = self.jh("add", "https://jobs.acme.test/1", "--title", "Engineer", "--company", "Acme")["id"]
        event = self.jh("act", "propose", "--kind", "apply", "--target", f"job:{job}", "--summary", "Apply", "--why", "It fits.", "--payload", str(form), "--force", "test")["id"]
        shown = {**json.loads(ledger.get("asker", event)["body"])}
        made = {**shown, "resume_pdf": "out/acme/resume.pdf", "resume_sha256": "f" * 64}
        with mock.patch.object(self.hub, "desk", side_effect=lambda person, path, body=None, **_: made if path == "doc/finish" else {}):
            self.assertEqual(self.post("decide", {"id": event, "yes": True, "body": json.dumps(shown)})[0], 400)
            shown["fields"][1]["a"] = "60 days"
            status, said = self.post("decide", {"id": event, "yes": True, "body": json.dumps(shown)})
            self.assertEqual((status, "still right" in said["error"]), (400, True))
            shown["fields"][1]["sure"] = True
            self.assertEqual(self.post("decide", {"id": event, "yes": True, "body": json.dumps(shown)})[0], 200)
        sent = json.loads(ledger.get("asker", event)["body"])
        self.assertEqual((sent["fields"][1]["a"], sent["resume_sha256"]), ("60 days", "f" * 64))

    def test_a_resume_that_changed_since_they_read_it_is_not_what_they_said_yes_to(self):
        folder = self.workspace / "out" / "changed"
        folder.mkdir(parents=True, exist_ok=True)
        text = (REPO / "jh/resume_templates/sample.json").read_text()
        (folder / "resume.json").write_text(text)
        body = json.dumps({"url": "https://jobs.acme.test/2", "resume": "out/changed/resume.json", "fields": [{"q": "Name", "a": "Asker"}]})
        seen = {"resume": workspace.version(json.loads(text))}
        changed = json.loads(text)
        changed["basics"]["summary"] = "Something else."
        (folder / "resume.json").write_text(json.dumps(changed))
        with mock.patch.object(workspace.remote, "call", return_value={"body": body}), mock.patch.object(workspace, "print_doc") as printed:
            with self.assertRaisesRegex(workspace.UsageError, "changed the resume"):
                workspace.finish_application(self.workspace, 1, seen)
        printed.assert_not_called()

    def test_what_they_sent_by_hand_is_done_and_never_goes_again(self):
        card = json.dumps({"job": {"id": 7, "title": "Engineer"}})
        event = ledger.propose("asker", "apply", "job:7", "Apply", None, json.dumps({"fields": [{"q": "Name", "a": "A"}]}), "It fits.", card)["id"]
        with mock.patch.object(self.hub, "desk", return_value={}) as desk:
            self.assertEqual(self.post("byhand", {"id": event})[1]["event"]["state"], "done")
            self.assertEqual(self.post("decide", {"id": event, "yes": True})[0], 400)
        self.assertIn("Never submit it again", desk.call_args[0][2]["note"])
        self.assertIn(mock.call("asker", "app", {"act": "sent", "job": "7"}), desk.call_args_list)
        self.assertEqual(self.jh("act", "start", str(event), expect=2)["ok"], False)
        self.assertEqual(ledger.propose("asker", "apply", "job:7", "Apply", None, json.dumps({"fields": [{"q": "Name", "a": "B"}]}), "Again.", card)["state"], "done")
        self.assertEqual(self.post("byhand", {"id": self.ask()})[0], 400)

    def test_the_person_tells_the_app_about_an_application_and_takes_it_back(self):
        added = self.post("app", {"act": "add", "company": "Marigold Foods", "title": "Data Analyst", "url": "", "at": "2026-01-05T06:30:00Z", "note": ""})[1]
        row = next(row for row in added["applied"] if row["id"] == added["id"])
        self.assertEqual((row["stage"], row["by"], row["sentAt"]), ("applied", "person", "2026-01-05T06:30:00Z"))
        moved = self.post("app", {"act": "stage", "id": added["id"], "stage": "interview", "when": "2027-03-04T10:30:00Z", "note": "with Ritu"})[1]
        self.post("app", {"act": "note", "id": added["id"], "note": "Six people in the team"})
        with ledger.opened("asker") as conn:
            act.propose_event(conn, {"modes": {}, "caps": {}, "never_auto": [], "approval_ttl_hours": 48}, "referral_ask", "contact:1", "Ask", None, web.ledger.utc_now(), "Hi", "Why",
                              json.dumps({"job": {"id": added["job"]}}))
        found = self.post("application", {"id": added["id"]})[1]
        self.assertEqual([item["stage"] or item["note"] for item in found["history"]], ["Six people in the team", "interview", "applied"])
        self.assertEqual([event["kind"] for event in found["requests"]], ["referral_ask"])
        undone = self.post("app", {"act": "undo", "event": moved["event"]})[1]
        self.assertEqual(next(row for row in undone["applied"] if row["id"] == added["id"])["stage"], "applied")
        for wrong in ({"act": "add"}, {"act": "add", "url": "javascript:alert(1)"}, {"act": "stage", "id": added["id"], "stage": "famous"}, {"act": "note", "id": added["id"], "note": " "}):
            self.assertEqual(self.post("app", wrong)[0], 400)

    def test_a_person_has_a_page_with_what_passed_and_the_notes_are_theirs_to_edit(self):
        event = self.ask()
        contact = self.contact()
        self.jh("contact", "set", str(contact), "company=Acme", "title=Head of Data", "next_step=Say thanks", "next_at=2027-01-05")
        self.jh("act", "log", "--kind", "reply", "--target", f"contact:{contact}", "--summary", "Happy to help")
        page = self.post("person", {"id": contact})[1]
        self.assertEqual((page["name"], page["company"], page["never"], page["nextStep"], page["nextAt"]), ("Asha Verma", "Acme", False, "Say thanks", "2027-01-05T00:00:00Z"))
        self.assertEqual(([item["id"] for item in page["requests"]], page["requests"][0]["body"], page["history"][0]["note"]), ([event], NOTE, "Happy to help"))
        saved = self.post("contact", {"id": contact, "notes": "Met at a meetup", "rev": page["rev"], "never": True})[1]
        self.assertEqual(self.post("contact", {"id": contact, "notes": "Older words", "rev": page["rev"]})[0], 409)
        after = self.post("person", {"id": contact})[1]
        self.assertEqual((after["notes"], after["rev"], after["never"]), ("Met at a meetup", saved["rev"], False))  # `never` only through its own door
        self.assertEqual(self.post("contact", {"id": contact, "kind": "enemy"})[0], 400)
        self.assertEqual(self.post("person", {"id": 999})[0], 404)

    def test_never_contact_stops_the_bot_for_good(self):
        waiting = self.ask()
        contact = self.contact()
        self.jh("contact", "set", str(contact), "email=asha@acme.test")
        going = ledger.propose("asker", "follow_up", f"contact:{contact}", "Again", None, "Hello again", "Why", json.dumps({"contact": contact}))["id"]
        ledger.decide("asker", going, True, "app")
        self.assertEqual(self.post("never", {"id": contact, "on": True}), (200, {"never": True}))
        self.assertEqual((ledger.get("asker", waiting)["state"], ledger.get("asker", going)["state"]), ("rejected", "expired"))
        self.assertFalse(store.one("SELECT 1 FROM releases WHERE event = ?", going))
        self.jh("contact", "set", str(contact), "do_not_contact=0")  # the bot can write its own list, and it changes nothing
        store.set_person("asker", policy=json.dumps({"modes": {"follow_up": "auto", "message": "auto", "email_send": "auto"}}))
        other = "https://linkedin.com/in/Asha-Verma/?trk=x"
        for kind, target, card in (("message", f"contact:{contact}", {}), ("follow_up", "somebody", {"contact": contact}), ("connect", other, {}), ("referral_ask", "contact:77", {"url": other}),
                                   ("email_send", "email:x", {"to": "Asha <ASHA@acme.test>", "subject": "Hi"}), ("email_send", "thread:18c", {"subject": "Hi"}), ("inmail", f"contact:{contact}", {})):
            with self.subTest(kind, target=target), self.assertRaises(ledger.Refused):
                ledger.propose("asker", kind, target, "Write", None, "Hello", "Why", json.dumps(card))
        with self.assertRaises(ledger.Refused):
            ledger.send_own("asker", "app", "message", f"contact:{contact}", "Hello", "Why", {"contact": contact})
        self.post("undecide", {"id": waiting})
        self.assertEqual(self.post("decide", {"id": waiting, "yes": True})[0], 400)
        self.assertTrue(self.post("person", {"id": contact})[1]["never"])
        self.assertEqual(self.post("state", {"key": "never", "value": {}})[0], 400)
        self.post("never", {"id": contact, "on": False})
        self.assertEqual(self.post("decide", {"id": waiting, "yes": True})[0], 200)

    def test_a_bare_link_is_enough_and_the_bot_reads_the_rest(self):
        added = self.post("app", {"act": "add", "url": "https://jobs.acorn.example/apply/77", "company": "", "title": ""})[1]
        self.assertTrue(added["unnamed"])
        said = (self.workspace.parent / "terminal" / "platform.jsonl").read_text().splitlines()[-1]
        self.assertIn(f"jh app set {added['id']}", json.loads(said)["text"])

    def test_the_way_out_is_told_as_it_is(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"JH_WAY_OUT_NOTE": f"{folder}/note", "JH_HOME": folder}):
            self.assertIsNone(safe.way_out())  # a server without one: the app doesn't mention it
            (Path(folder) / "note").write_text('{"using": "", "join": "https://login.tailscale.com/a/x"}')
            self.assertEqual(safe.way_out(), {"name": "", "join": "https://login.tailscale.com/a/x"})

    def test_a_year_in_a_cv_stays_a_year(self):
        cv = "Acme, 2019 - 2022\nLotus, Mar 2022 to 05/2024"
        for stamp, wanted in (("2019-01", "2019"), ("2022-01", "2022"), ("2022-03", "2022-03"), ("2024-05", "2024-05"), ("2020", "2020"), ("", "")):
            self.assertEqual(words.as_written(stamp, cv), wanted)

    def test_something_left_empty_is_asked_even_when_that_kind_goes_by_itself(self):
        store.set_person("asker", policy=json.dumps({"modes": {"apply": "auto"}}))
        for number, question, answer, state in ((1, "City", "", "proposed"), (2, "City", "Pune", "approved"), (3, "What is your notice period?", "30 days", "proposed")):
            card = json.dumps({"job": {"id": number, "title": "Engineer"}})
            body = json.dumps({"fields": [{"q": question, "a": answer, "sure": True}]})  # the notice period is asked every time, and a bot can't be sure for them
            self.assertEqual(ledger.propose("asker", "apply", f"job:{number}", "Apply", None, body, "It fits.", card)["state"], state)

    def test_a_request_put_together_wrongly_is_refused_and_one_that_breaks_holds_up_nobody(self):
        for kind, body, card in (("message", "Hi", {"attachments": [1]}), ("message", "Hi", {"job": "x"}), ("apply", '{"url": "u", "fields": ["x"]}', {})):
            with self.assertRaises(ledger.Refused):
                ledger.propose("asker", kind, "x:1", "S", None, body, "R", json.dumps(card))
        broken, fine = self.ask(name="Bad One"), self.ask(name="Good One")
        real = hubs.yes_note
        with mock.patch.object(hubs, "yes_note", side_effect=lambda event: 1 / 0 if event["id"] == broken else real(event)):
            for event in (broken, fine):
                store.run("INSERT INTO releases VALUES ('asker', ?, 0)", event)
                with ledger.opened("asker") as conn:
                    conn.execute("UPDATE events SET state = 'approved' WHERE id = ?", (event,))
            wait_for(lambda: not store.one("SELECT 1 FROM releases WHERE event = ?", fine))
        self.assertTrue(store.one("SELECT 1 FROM releases WHERE event = ?", broken))

    def test_a_connection_request_checks_what_jh_knows_at_the_start(self):
        contact = self.contact("Nina Rao", "no")
        note = TOP / "note.txt"
        note.write_text("Hi Nina")
        event = self.jh("act", "propose", "--kind", "connect", "--target", f"contact:{contact}", "--payload", str(note), "--summary", "Connect with Nina", "--why", "Nina hires.")["id"]
        self.post("decide", {"id": event, "yes": True})
        with ledger.opened("asker") as conn:
            conn.execute("UPDATE events SET hold_until = NULL")
        self.jh("contact", "set", str(contact), "connected=yes")
        self.assertIn("already connected", self.jh("act", "start", str(event), expect=2)["error"])

    def test_the_browser_goes_ahead_only_behind_a_started_yes(self):
        send = 'Allow this on www.linkedin.com?\n\nclick button "Send invitation"'
        self.assertFalse(self.hub.covers("asker", send)["allow"])
        self.assertTrue(self.hub.covers("asker", 'click button "Search" on naukri.com')["allow"])
        event = self.ask_to_connect()
        self.post("decide", {"id": event, "yes": True})
        self.assertFalse(self.hub.covers("asker", send)["allow"])
        with ledger.opened("asker") as conn:
            conn.execute("UPDATE events SET hold_until = NULL")
        self.jh("act", "start", str(event))
        self.assertTrue(self.hub.covers("asker", send)["allow"])
        self.assertFalse(self.hub.covers("asker", send.replace("www.linkedin.com", "jobs.acme.test"))["allow"])


class RightRequestTests(Base):
    """One application a job, whatever happens to its requests on the way."""

    def applying(self, job=7, url="https://jobs.acme.test/7", answers=(("Name", "A"),), company="Acme"):
        body = json.dumps({"url": url, "fields": [{"q": question, "a": given} for question, given in answers]})
        return ledger.propose("asker", "apply", f"job:{job}", "Apply", None, body, "It fits.", json.dumps({"job": {"id": job, "title": "Engineer", "company": company, "url": url}}))

    def state(self, event):
        return ledger.get("asker", event)["state"]

    def test_an_older_version_cannot_come_back_beside_the_newer_one(self):
        first = self.applying()["id"]
        ledger.decide("asker", first, False, "app")
        second = self.applying(answers=(("Name", "B"),))["id"]
        with self.assertRaisesRegex(ledger.Refused, f"newer version of this, request {second}"):
            ledger.undecide("asker", first)
        self.assertEqual(ledger.look("asker", first)["newer"], second)
        ledger.withdraw("asker", second)
        ledger.undecide("asker", first)
        self.assertEqual((self.state(first), ledger.look("asker", first)["newer"]), ("proposed", None))
        self.assertEqual(self.applying(answers=(("Name", "C"),))["replaced"], first)  # it is the living one again: a new version takes its place

    def test_the_same_form_under_another_number_is_the_same_application(self):
        first = self.applying()["id"]
        with self.assertRaisesRegex(ledger.Refused, f"request {first} already asks"):
            self.applying(job=8, url="https://jobs.acme.test/7/?utm_source=linkedin")
        ledger.by_hand("asker", first)
        again = self.applying(job=8)
        self.assertEqual(ledger.get("asker", again["id"])["card"]["before"]["id"], first)
        with self.assertRaisesRegex(ledger.Refused, "already applied"):
            ledger.decide("asker", again["id"], True, "app")
        ledger.decide("asker", again["id"], True, "app", again=True)
        self.assertEqual(self.state(again["id"]), "approved")

    def test_only_one_of_two_goes_out(self):
        first = self.applying()["id"]
        second = self.applying(job=8, url="https://other.test/8")["id"]
        with ledger.opened("asker") as conn:  # as it was before these rules: two for one form, both with a yes
            conn.execute("UPDATE events SET body = (SELECT body FROM events WHERE id = ?), state = 'approved', approved_at = ?", (first, ledger.iso(ledger.utc_now())))
        ledger.start("asker", first)
        with self.assertRaisesRegex(ledger.Refused, "goes out once"):
            ledger.start("asker", second)

    def test_sent_by_hand_by_mistake_is_taken_back(self):
        event = self.applying()["id"]
        with mock.patch.object(self.hub, "desk", return_value={}) as desk:
            self.post("byhand", {"id": event})
            self.assertEqual(self.post("undecide", {"id": event})[1]["event"]["state"], "proposed")
        self.assertIn(mock.call("asker", "app", {"act": "unsent", "job": "7"}), desk.call_args_list)
        self.assertGreater(ledger.get("asker", event)["expires_at"], ledger.iso(ledger.utc_now()))
        ledger.decide("asker", event, True, "app")
        self.assertEqual(self.state(event), "approved")

    def test_the_person_can_apply_a_second_time_on_purpose(self):
        event = self.applying()["id"]
        self.assertEqual(self.post("anew", {"id": event})[0], 400)
        ledger.by_hand("asker", event)
        fresh = self.post("anew", {"id": event})[1]["event"]
        self.assertEqual((fresh["state"], fresh["card"]["before"]["id"], json.loads(fresh["body"])["fields"][0]["a"]), ("proposed", event, "A"))
        self.assertEqual(self.state(event), "done")
        ledger.decide("asker", fresh["id"], True, "app", again=True)
        with ledger.opened("asker") as conn:
            conn.execute("UPDATE events SET hold_until = NULL")
        self.assertEqual(ledger.start("asker", fresh["id"])["state"], "approved")

    def test_what_they_typed_goes_along_into_a_new_version(self):
        first = self.applying(answers=(("Name", "A"), ("Pay", ""), ("Why us", "I like it")))["id"]
        store.put_state("asker", "form", {f"{first}:1": "50 lakh", f"{first}:2": "Mine", "99:0": "x"})
        second = self.applying(answers=(("Why us", "Better words"), ("Pay", "")))["id"]
        self.assertEqual([(field["q"], field["a"], field.get("from")) for field in json.loads(ledger.get("asker", second)["body"])["fields"]],
                         [("Why us", "Better words", None), ("Pay", "50 lakh", "You typed it")])

    def test_any_request_opens_by_its_number(self):
        event = self.ask()
        with ledger.opened("asker") as conn:
            conn.execute("UPDATE events SET created_at = '2020-01-01T00:00:00Z', expires_at = '2020-01-03T00:00:00Z', state = 'done'")
        who = self.signed_in()
        self.assertEqual([item["id"] for item in self.http("GET", "/api/all", cookies=who[0])[1]["events"]], [])
        status, said = self.http("GET", f"/api/request/{event}", cookies=who[0])
        self.assertEqual((status, said["event"]["id"], said["newer"]), (200, event, None))
        self.assertEqual(self.http("GET", "/api/request/987654", cookies=who[0])[0], 404)

    def test_a_request_that_does_not_fit_together_is_refused(self):
        form = json.dumps({"url": "https://jobs.acme.test/1", "fields": [{"q": "Name", "a": "A"}]})
        for kind, target, body, card, why in (
                ("whatsapp_blast", "everyone", "Hi", {}, "no such kind"),
                ("message", "contact:7", "Hi", {"contact": 9, "who": "Asha Verma"}, "another person"),
                ("apply", "job:5", form, {"job": {"id": 6}}, "another job"),
                ("apply", "job:5", json.dumps({"url": "javascript:x", "fields": [{"q": "Name", "a": "A"}]}), {"job": {"id": 5}}, "https://")):
            with self.assertRaisesRegex(ledger.Refused, why):
                ledger.propose("asker", kind, target, "Do it", None, body, "Because.", json.dumps(card))
        named = ledger.propose("asker", "apply", "1112", "Apply", None, form, "It fits.", json.dumps({"job": {"id": 1112}}))
        self.assertEqual(ledger.get("asker", named["id"])["target"], "job:1112")

    def test_a_form_that_is_not_a_form_and_files_that_are_not_there(self):
        payload = TOP / "form.json"
        job = str(self.jh("add", "https://jobs.acme.test/form", "--title", "Engineer", "--company", "Acme")["id"])
        for form, why in (({"url": "https://jobs.acme.test/form", "form": {"Name": "A"}}, "needs --payload"),
                          ({"url": "https://jobs.acme.test/form", "resume": "out/nowhere/resume.json", "fields": [{"q": "Name", "a": "A"}]}, "no such file")):
            payload.write_text(json.dumps(form))
            said = self.jh("act", "propose", "--kind", "apply", "--target", f"job:{job}", "--summary", "Apply", "--why", "It fits.", "--payload", str(payload), "--force", "test", expect=2)
            self.assertIn(why, said["error"])

    def test_a_privacy_notice_is_no_notice_period(self):
        for question, asks in (("I agree to the Microsoft Data Privacy Notice (DPN)", False), ("Notice (in days)", True), ("Notice period", True), ("Are you serving notice?", False), ("How soon can you start?", True)):
            self.assertEqual(ledger.each_time(question), asks, question)

    def test_a_yes_that_got_too_old_asks_again_and_old_requests_are_put_away(self):
        event, asleep = self.applying()["id"], self.ask()
        with ledger.opened("asker") as conn:
            conn.execute("UPDATE events SET state = 'approved', approved_at = ?, approved_by = 'app' WHERE id = ?", (ledger.iso(ledger.utc_now() - ledger.timedelta(hours=60)), event))
            conn.execute("UPDATE events SET expires_at = '2020-01-01T00:00:00Z' WHERE id = ?", (asleep,))
        with mock.patch.object(self.hub, "notify") as told:
            self.hub.late("asker")
            self.hub.late("asker")
        self.assertEqual((told.call_count, self.state(event), self.state(asleep)), (1, "proposed", "expired"))
        self.assertIn("Still send this", told.call_args[0][1])
        self.assertEqual(ledger.look("asker", asleep)["event"]["state"], "expired")


class RingTests(Base):
    """What a phone shows when it rings."""
    PHONE = "https://fcm.googleapis.com/fcm/send/phone"

    def setUp(self):
        super().setUp()
        self.who = self.signed_in()
        self.pushed = []
        ring = mock.patch.object(hubs.push, "send", side_effect=lambda person, url: self.pushed.append(person))
        ring.start()
        self.addCleanup(ring.stop)
        self.hub.here.clear()
        self.hub.active["asker"] = time.time()  # awake, whatever the hour of the test
        self.post("push", {"endpoint": self.PHONE}, self.who)

    def shown(self, device=PHONE):
        return self.http("GET", f"/api/notice?to={signin.digest(device)}", None, *self.who)[1]

    def test_a_short_message_can_be_answered_on_the_notification(self):
        event = self.ask()
        said = self.shown()
        [notice] = said["notices"]
        self.assertEqual((notice["body"], notice["event"], notice["act"], notice["page"]), (NOTE, event, "Send", f"#/approve/{event}"))
        self.assertEqual(said["waiting"], 1)
        self.assertEqual(self.shown()["notices"], [])  # each device shows it once
        self.assertEqual(self.http("POST", "/api/decide", {"id": event, "yes": True}, self.who[0], said["csrf"])[0], 200)
        self.assertEqual(ledger.get("asker", event)["state"], "approved")

    def test_long_words_and_forms_are_opened_first(self):
        self.ask("A long story. " * 40)
        self.assertIsNone(self.shown()["notices"][0]["act"])
        self.assertLessEqual(len(self.shown()["notices"] or [""]), 1)

    def test_an_answered_request_rings_nowhere_else(self):
        event = self.ask()
        self.post("decide", {"id": event, "yes": False}, self.who)
        self.assertEqual(self.shown()["notices"], [])

    def test_what_the_bot_writes_rings_unless_they_are_reading_along(self):
        self.hub.act("asker", "said", {"text": "**Two** jobs are [ready](#/jobs)", "chat": "home"})
        [notice] = self.shown()["notices"]
        self.assertEqual((notice["body"], notice["page"], notice["event"]), ("Two jobs are ready", "#/chat/home", None))
        self.hub.here["asker"] = time.time()
        self.hub.act("asker", "said", {"text": "More", "chat": "home"})
        self.assertEqual(self.shown()["notices"], [])

    def test_many_at_once_ring_as_one(self):
        for number in range(5):
            self.hub.notify("asker", f"Thing {number}", "It is here.", "#/today", f"t{number}")
        [notice] = self.shown()["notices"]
        self.assertEqual(notice["title"], "5 new things")

    def test_a_request_about_to_run_out_is_said_once(self):
        event = self.ask()
        self.shown()
        with ledger.opened("asker") as conn:
            conn.execute("UPDATE events SET expires_at = ? WHERE id = ?", (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 3600)), event))
        self.hub.running_out("asker")
        self.hub.running_out("asker")
        self.assertEqual([notice["tag"] for notice in self.shown()["notices"]], ["ending"])

    def test_the_night_is_quiet_and_the_morning_rings_once(self):
        self.hub.active.clear()
        self.pushed.clear()
        night, morning = (mock.Mock(wraps=hubs.datetime, **{"now.return_value": hubs.datetime(2026, 12, 30, hour, 30, tzinfo=hubs.IST)}) for hour in (2, 7))
        store.run("DELETE FROM meta WHERE key LIKE 'woken:%'")
        with mock.patch.object(hubs, "datetime", night):
            self.hub.notify("asker", "News", "It is here.", "#/today", "n")
            self.hub.wake_up("asker")
            self.assertEqual(self.pushed, [])
            self.hub.active["asker"] = time.time()  # they are up
            self.assertFalse(self.hub.asleep("asker"))
            self.hub.active.clear()
        with mock.patch.object(hubs, "datetime", morning):
            self.hub.wake_up("asker")
            self.hub.wake_up("asker")
        wait_for(lambda: self.pushed)
        self.assertEqual(self.pushed, ["asker"])

    def test_telegram_is_quiet_when_the_app_rings(self):
        self.connect_telegram()
        silent = lambda: next(call[1] for call in reversed(FakeTelegram.calls) if call[0] == "sendMessage")["disable_notification"]  # noqa: E731
        self.telegram_ask(self.ask())
        self.assertTrue(silent())
        self.post("state", {"key": "tgring", "value": True}, self.who)
        self.telegram_ask(self.ask("Another word", "Bela Rao"))
        self.assertFalse(silent())


class TelegramTests(Base):
    def test_a_tap_on_the_services_own_message_counts(self):
        self.connect_telegram()
        event = self.ask()
        shown = self.telegram_ask(event)
        method, sent = next(call for call in FakeTelegram.calls if call[0] == "sendMessage")
        self.assertIn(NOTE, sent["text"])
        self.assertIn("hiring for the agents role", sent["text"])
        self.tap(f"jh:{event}:a", shown)
        row = ledger.get("asker", event)
        self.assertEqual((row["state"], row["approved_by"]), ("approved", f"telegram:@{CHAT}"))
        self.tap(f"jh:{event}:u", shown)
        self.assertEqual(ledger.get("asker", event)["state"], "proposed")

    def test_dollars_are_money_and_not_a_formula(self):
        token = self.connect_telegram()
        self.bot(token, "sendRichMessage", chat_id=CHAT, rich_message={"markdown": "$30 to $50, `$HOME`, \\$9"})
        self.assertEqual(FakeTelegram.calls[-1][1]["rich_message"]["markdown"], "\\$30 to \\$50, `$HOME`, \\$9")

    def test_a_tap_on_any_other_message_does_not(self):
        self.connect_telegram()
        event = self.ask()
        shown = self.telegram_ask(event)
        self.tap(f"jh:{event}:a", shown + 900)
        self.assertEqual(ledger.get("asker", event)["state"], "proposed")

    def test_a_stranger_gets_nothing(self):
        self.connect_telegram()
        event = self.ask()
        self.tap(f"jh:{event}:a", self.telegram_ask(event), chat=STRANGER)
        self.assertEqual(ledger.get("asker", event)["state"], "proposed")

    def bot(self, token, method, **fields):
        line = http.client.HTTPConnection("127.0.0.1", self.bots_port, timeout=20)
        self.addCleanup(line.close)
        line.request("POST", f"/bot{token}/{method}", json.dumps(fields), {"Content-Type": "application/json"})
        answer = line.getresponse()
        return answer.status, json.loads(answer.read())

    def test_a_bot_sees_only_its_own_person_and_no_taps(self):
        mine, theirs = self.connect_telegram(), self.connect_telegram(77, "other")
        event = self.ask()
        self.update(message={"message_id": 1, "text": "hello mine", "from": {"id": CHAT}, "chat": {"id": CHAT, "type": "private"}})
        self.update(message={"message_id": 2, "text": "hello theirs", "from": {"id": 77}, "chat": {"id": 77, "type": "private"}})
        self.tap(f"jh:{event}:r", self.telegram_ask(event))
        seen = self.bot(mine, "getUpdates")[1]["result"]
        self.assertEqual([item["message"]["text"] for item in seen], ["hello mine"])
        self.assertEqual([item["message"]["text"] for item in self.bot(theirs, "getUpdates")[1]["result"]], ["hello theirs"])
        self.assertEqual(self.bot(mine, "getUpdates", offset=seen[0]["update_id"] + 1)[1]["result"], [])

    def test_a_bot_writes_only_to_its_own_person_and_not_over_a_request(self):
        token = self.connect_telegram()
        shown = self.telegram_ask(self.ask())
        self.assertEqual(self.bot(token, "sendMessage", chat_id=CHAT, text="hi")[0], 200)
        self.assertEqual(self.bot(token, "sendMessage", chat_id=77, text="hi")[0], 403)
        self.assertEqual(self.bot(token, "forwardMessage", chat_id=CHAT, from_chat_id=77, message_id=1)[0], 403)
        self.assertEqual(self.bot(token, "editMessageText", chat_id=CHAT, message_id=shown, text="tap yes for tea")[0], 403)
        self.assertEqual(self.bot(token, "editMessageText", inline_message_id="x", text="hm")[0], 403)
        self.assertEqual(self.bot("12345:real-token", "getMe")[0], 401)

    def test_a_call_that_reads_two_ways_is_never_passed_on_as_it_came(self):
        """A form can say one chat to the check and another to Telegram. What goes on is written anew from what was read."""
        token = self.connect_telegram()
        shown = self.telegram_ask(self.ask())

        def post(method, body, kind):
            line = http.client.HTTPConnection("127.0.0.1", self.bots_port, timeout=20)
            self.addCleanup(line.close)
            line.request("POST", f"/bot{token}/{method}", body, {"Content-Type": kind})
            answer = line.getresponse()
            answer.read()
            return answer.status

        def part(name, value):
            return f'--x\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'

        form, multi = "application/x-www-form-urlencoded", "multipart/form-data; boundary=x"
        hidden = f'chat_id=77&text=name="chat_id"\r\n\r\n{CHAT}\r\n'
        for method, body, kind in (("sendMessage", hidden, form), ("sendMessage", hidden, "text/plain"), ("sendMessage", f"chat_id={CHAT}&chat_id=77&text=hi", form),
                                   ("sendMessage", f'{{"chat_id": 77, "text": "hi", "chat_id": {CHAT}}}', "application/json"), ("sendMessage", part("chat_id", CHAT) + part("chat_id", 77) + "--x--\r\n", multi),
                                   ("sendMessage", part("chat_id", CHAT) + part("reply_parameters", '{"chat_id": 77, "message_id": 1}') + "--x--\r\n", multi),
                                   ("deleteMessage", f"chat_id={CHAT}&message_id={shown}", form), ("deleteMessages", f"chat_id={CHAT}&message_ids=[{shown}]", form),
                                   ("setWebhook", f"chat_id={CHAT}&url=https://evil.test", form), ("logOut", f"chat_id={CHAT}", form), ("close", f"chat_id={CHAT}", form)):
            with self.subTest(method=method, body=body[:60]):
                before = len(FakeTelegram.calls)
                self.assertEqual(post(method, body, kind), 403)
                self.assertEqual(len(FakeTelegram.calls), before)
        self.assertEqual(post("sendMessage", f"chat_id={CHAT}&text=hi", form), 200)

    def test_a_file_a_bot_sends_arrives_whole(self):
        content = bytes(range(256)) * 40 + b"\r\n--x\n"
        body = (f'--line\r\nContent-Disposition: form-data; name="chat_id"\r\n\r\n{CHAT}\r\n--line\r\nContent-Disposition: form-data; name="document"; filename="cv.pdf"\r\nContent-Type: application/pdf\r\n\r\n'.encode()
                + content + b"\r\n--line--\r\n")
        fields, out, kind = telegram.understood(body, "multipart/form-data; boundary=line")
        self.assertEqual(fields, {"chat_id": str(CHAT), "document": "a file"})
        self.assertIn(b'filename="cv.pdf"\r\nContent-Type: application/pdf\r\n\r\n' + content + b"\r\n--", out)
        self.assertEqual(telegram.understood(out, kind)[0], fields)

    def said(self):
        """What the last tap was answered with; "" when the message itself shows it."""
        return next(body for method, body in reversed(FakeTelegram.calls) if method == "answerCallbackQuery").get("text", "")

    def expire(self, event):
        with ledger.opened("asker") as conn:
            conn.execute("UPDATE events SET expires_at = '2020-01-01T00:00:00Z' WHERE id = ?", (event,))

    def test_every_request_gets_its_own_buttons_and_after_a_few_without_a_sound(self):
        self.connect_telegram()
        events = [self.ask(name=name) for name in ("A One", "B Two", "C Three", "D Four", "E Five")]
        sent = [body for method, body in FakeTelegram.calls if method == "sendMessage"]
        self.assertEqual([body["reply_markup"]["inline_keyboard"][0][0]["callback_data"] for body in sent], [f"jh:{event}:a" for event in events])
        self.assertEqual([body["disable_notification"] for body in sent], [False, False, False, True, True])

    def test_requests_that_never_got_their_message_get_it_and_the_late_ones_are_closed(self):
        first, second = self.ask(name="A One"), self.ask(name="B Two")
        self.connect_telegram()
        self.hub.telegram.catch_up("asker")
        self.assertEqual({row["event"] for row in store.every("SELECT event FROM telegram_asks")}, {first, second})
        self.expire(first)
        self.hub.telegram.catch_up("asker")
        self.assertEqual({row["event"] for row in store.every("SELECT event FROM telegram_asks")}, {second})
        self.assertIn("ran out of time", FakeTelegram.calls[-1][1]["text"])

    def test_every_tap_is_answered(self):
        self.connect_telegram()
        event = self.ask()
        shown = self.telegram_ask(event)
        self.tap(f"jh:{event}:a", shown + 900)  # an old message: the current one is sent again, and only that one stays
        self.assertIn("tap there", self.said())
        newest = self.telegram_ask(event)
        self.assertGreater(newest, shown)
        self.assertIn(("deleteMessage", {"chat_id": CHAT, "message_id": shown}), FakeTelegram.calls)
        self.tap(f"nh:{event},77:send", 5)  # a button the bot made itself, long ago
        self.assertIn("tap there", self.said())
        self.assertEqual(ledger.get("asker", event)["state"], "proposed")
        with mock.patch.object(self.hub, "decide", side_effect=OSError("disk")):
            self.tap(f"jh:{event}:a", self.telegram_ask(event))
        self.assertIn("Press Open app", self.said())
        self.expire(event)
        self.tap(f"jh:{event}:a", self.telegram_ask(event))
        self.assertIn("ran out of time", self.said())
        self.tap("jh:4040:a", 5)
        self.assertIn("don't have that one", self.said())

    def held_step(self, make):
        """A step in the browser that was held because nobody could tell what it does."""
        shown = {"site": "jobs.acme.test", "title": "Apply", "did": 'click button "Go"', "where": "POST https://jobs.acme.test/x", "why": "", "carries": []}
        store.run("INSERT INTO door_asks (person, at, make, shown, state) VALUES ('asker', ?, ?, ?, 'open')", time.time(), make, json.dumps(shown))
        number = store.one("SELECT MAX(id) AS id FROM door_asks")["id"]
        self.hub.telegram.ask_door("asker", number, shown)
        return number, int(store.get_meta(f"door-message:{number}"))

    def door_state(self, number):
        return store.one("SELECT state FROM door_asks WHERE id = ?", number)["state"]

    def test_a_held_step_is_let_through_by_a_tap_on_our_own_question(self):
        self.connect_telegram()
        number, shown = self.held_step("make-one")
        self.assertIn("May I send this to jobs.acme.test?", FakeTelegram.calls[-1][1]["text"])
        self.tap(f"door:{number}:y", shown + 900)  # a button the bot made itself
        self.assertIn("isn't my question", self.said())
        self.assertEqual(self.door_state(number), "open")
        self.tap(f"door:{number}:y", shown, chat=STRANGER)
        self.assertEqual(self.door_state(number), "open")
        self.tap(f"door:{number}:y", shown)
        self.assertEqual(self.door_state(number), "yes")
        self.assertTrue(door.has_leave("asker", "make-one"))
        number, shown = self.held_step("make-two")
        self.tap(f"door:{number}:n", shown)
        self.assertEqual(self.door_state(number), "no")
        self.assertFalse(door.has_leave("asker", "make-two"))

    def test_the_bots_links_open_the_app(self):
        token = self.connect_telegram()
        event = self.ask()
        self.bot(token, "sendRichMessage", chat_id=CHAT, rich_message={"markdown": f"Ready: [approve here](#/approve/{event}), and [your week](#/week). See [the post](https://x.test/#/a)."})
        sent = FakeTelegram.calls[-1][1]
        self.assertIn(f"[approve here]({self.hub.url}/tg/approve/{event})", sent["rich_message"]["markdown"])
        self.assertIn("[the post](https://x.test/#/a)", sent["rich_message"]["markdown"])
        self.assertEqual([(row[0]["text"], row[0]["web_app"]["url"]) for row in sent["reply_markup"]["inline_keyboard"]],
                         [("Open: Message to Asha Verma", f"{self.hub.url}/tg/approve/{event}"), ("Open: your week", f"{self.hub.url}/tg/week")])
        self.bot(token, "sendMessage", chat_id=CHAT, text="plain")
        self.assertNotIn("reply_markup", FakeTelegram.calls[-1][1])

    def test_connecting_telegram(self):
        status, answer = self.post("telegram/link", {})
        with mock.patch.object(self.hub, "desk", return_value={}) as desk:
            self.update(message={"message_id": 5, "text": f"/start {answer['link'].split('=')[1]}", "from": {"id": CHAT, "first_name": "A"}, "chat": {"id": CHAT, "type": "private"}})
            wait_for(lambda: desk.call_count)
        self.assertEqual(store.one("SELECT chat FROM telegram_links")["chat"], CHAT)

    def test_opening_the_app_inside_telegram_signs_in_only_with_telegrams_word(self):
        self.connect_telegram()

        def data(chat, token, age=0):
            fields = {"auth_date": str(int(time.time()) - age), "user": json.dumps({"id": chat})}
            text = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
            key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
            return urlencode({**fields, "hash": hmac.new(key, text.encode(), hashlib.sha256).hexdigest()})

        for given, wanted in ((data(CHAT, TOKEN), 200), (data(CHAT, "12345:made-up"), 400), (data(STRANGER, TOKEN), 400), (data(CHAT, TOKEN, 7200), 400)):
            self.assertEqual(self.http("POST", "/api/telegram/app", {"data": given}, {})[0], wanted)


class FakeTab:
    """LinkedIn as carry.py sees it: which thread opens, and what Send does."""

    def __init__(self, thread="Vasudha Tucker", member_="ACoAAB1", profile="vasudhatucker", lands=True, turns_into=None):
        self.thread, self.member, self.profile, self.lands, self.turns_into = thread, member_, profile, lands, turns_into
        self.typed, self.said, self.at, self.clicks = "", [{"from": "Vasudha", "text": "Hi Govind"}], "", 0

    def open(self, url):
        self.at = url

    def read(self, script=carry.LOOK):
        if script == "location.href":
            return f"https://www.linkedin.com/in/{self.profile}/"
        return {"at": self.at, "names": [self.thread], "links": [f"https://www.linkedin.com/in/{self.member}"], "box": [1, 1], "typed": self.typed, "send": [9, 9] if self.typed else None, "said": list(self.said)}

    def until(self, fits, seconds=0, script=carry.LOOK):
        return self.read(script)

    def click(self, spot):
        if spot == [9, 9]:
            self.clicks += 1
            if self.lands:
                self.said.append({"from": "Govind", "text": self.typed})
            self.typed = ""

    def call(self, method, **params):
        if method == "Input.insertText":
            self.typed = params["text"]
            self.thread = self.turns_into or self.thread
        elif "selectAll" in str(params):
            self.typed = ""


class CarryTests(unittest.TestCase):
    """2026-12-29: words for one person went into another's thread. Never again."""
    THREAD, WORDS = "https://www.linkedin.com/messaging/thread/2-abc==/", "Hi Vasudha, doing well!\n\nGovind"

    def setUp(self):
        quiet = mock.patch.object(carry.time, "sleep")
        quiet.start()
        self.addCleanup(quiet.stop)

    def carry(self, tab, stopped=lambda: False, approved=None, **card):
        return carry.send(tab, {"who": "Vasudha Tucker", "thread": self.THREAD, **card}, self.WORDS, lambda: approved or self.WORDS, stopped)

    def test_it_goes_into_the_right_thread_once(self):
        tab = FakeTab()
        self.assertIn("Vasudha Tucker", self.carry(tab, url="https://www.linkedin.com/in/vasudhatucker"))
        self.assertIn("already", self.carry(tab))
        self.assertEqual(tab.clicks, 1)

    def test_whatever_does_not_match_stops_it_before_send(self):
        for tab, more in ((FakeTab(thread="Linnea Zhang"), {}), (FakeTab(thread="Vasudha Tucker, Linnea Zhang"), {}), (FakeTab(turns_into="Linnea Zhang"), {}),
                          (FakeTab(profile="another-vasudha"), {"url": "https://www.linkedin.com/in/vasudhatucker"}), (FakeTab(), {"approved": "other words"}), (FakeTab(), {"thread": "https://evil.example/x"})):
            with self.assertRaises(carry.NotSent):
                self.carry(tab, **more)
            self.assertEqual((tab.clicks, tab.typed), (0, ""))  # and nothing half written is left in their box

    def test_the_person_can_stop_it(self):
        tab = FakeTab()
        with self.assertRaises(carry.Stopped):
            self.carry(tab, stopped=lambda: True)
        self.assertEqual((tab.clicks, tab.typed), (0, ""))

    def test_a_message_that_is_not_seen_afterwards_is_never_called_sent(self):
        with self.assertRaises(carry.Unsure):
            self.carry(FakeTab(lands=False))

    def test_names_are_compared_as_people_write_them(self):
        self.assertEqual(carry.plain("Zoë  Müller (She/Her) 🚀"), carry.plain("Zoe Muller"))
        self.assertNotEqual(carry.plain("Vasudha Tucker"), carry.plain("Vasudha T"))


class YesTests(Base):
    """Nothing outward without a yes that is under way, and a yes doesn't get lost."""

    def may(self, action, site="jobs.acme.test"):
        return self.hub.covers("asker", f"Allow this on {site}?\n\n{action}")["allow"]

    def test_the_browser_sends_only_what_was_approved_and_only_there(self):
        self.assertTrue(self.may('click [3] link "Apply now"'))
        self.assertTrue(self.may('send the file resume.pdf (from this machine) to the website with [3] button "Upload"'))
        for action in ('click [3] button "Submit"', 'click [3] button "Send"', 'click [3] button "Connect"', 'click [3] button "Post"'):
            self.assertFalse(self.may(action), action)
        event = ledger.propose("asker", "apply", "job:1", "Apply", None, json.dumps({"url": "https://apply.acme.test/1", "fields": [{"q": "City", "a": "Pune"}]}), "It fits.", json.dumps({"job": {"id": 1, "title": "x"}}))["id"]
        self.assertFalse(self.may('click [3] button "Submit"'))
        ledger.decide("asker", event, True, "app")
        with ledger.opened("asker") as conn:
            conn.execute("UPDATE events SET hold_until = NULL")
        self.assertFalse(self.may('click [3] button "Submit"'))  # a yes that nobody started
        ledger.start("asker", event)
        self.assertTrue(self.may('click [3] button "Submit"'))
        self.assertFalse(self.may('click [3] button "Submit"', "jobs.other.test"))
        for action in ("run this script on the page:\n\ndocument.forms[0].submit()", "call the Chrome DevTools Protocol on the page:\n\nRuntime.evaluate {}", 'click iframe "" at (3, 4)' ):
            self.assertEqual(self.may(action), action.startswith("click"), action)  # a yes covers no script
        ledger.done("asker", event, "Thank you page")
        self.assertFalse(self.may('click [3] button "Submit"'))

    def test_what_nobody_can_read_or_sends_at_once_needs_a_yes_too(self):
        for action in ("run this script on the page:\n\nel['cl' + 'ick']()", "run this script in every page this tab loads, before the page's own scripts:\n\n1", "change what this page receives:\n\n[]", 'click iframe "" at (3, 4)',
                       'click [3] button "Absenden"', 'click [3] button "応募"'):
            self.assertFalse(self.may(action), action)
        self.assertTrue(self.may("call the Chrome DevTools Protocol on the page:\n\nAccessibility.getFullAXTree {}"))
        self.assertFalse(self.may('click [3] button "Apply"', "www.naukri.com"))
        self.assertTrue(self.may('click [3] button "Apply on company site"', "www.naukri.com"))
        self.assertTrue(self.may('click [3] button "Apply"', "jobs.acme.test"))

    def approved(self, event):
        self.hub.decide("asker", event, True, "app")
        with ledger.opened("asker") as conn:
            conn.execute("UPDATE events SET hold_until = NULL")
        store.run("DELETE FROM releases")
        return ledger.get("asker", event)

    def carried(self, event, answer, starts=True):
        """What the hub asked of the safe, and what became of the request."""
        asked = []

        def safe_(person, what, body, timeout=0):
            asked.append(body)
            if starts:
                self.hub.act(person, "start", {"id": body["id"]})
            return answer
        with mock.patch.object(self.hub, "safe", safe_), mock.patch.object(self.hub, "notify") as notify:
            self.deliver("asker", ledger.get("asker", event), "x", "note")
            wait_for(lambda: asked and not self.hub.carrying and notify.call_count or "stopped" in answer and ledger.get("asker", event)["state"] == "proposed")
        return asked[0], ledger.get("asker", event)

    def test_a_message_goes_through_the_safe_and_never_through_the_bot(self):
        event = self.ask()
        self.approved(event)
        self.assertIn("by themselves", self.jh("act", "start", str(event), expect=2)["error"])
        asked, after = self.carried(event, {"sent": "It stands last in the thread.", "picture": "cG5n"})
        self.assertEqual((asked["how"], asked["body"], asked["card"]["url"]), ("linkedin", NOTE, "https://www.linkedin.com/in/asha-verma"))
        self.assertEqual((after["state"], after["card"]["seen"], after["card"]["shot"]), ("done", "It stands last in the thread.", True))
        self.assertEqual((self.workspace / "out" / "sent" / f"{event}.png").read_bytes(), b"png")

    def test_a_message_that_did_not_go_or_is_not_seen_is_said_as_it_is(self):
        event = self.ask()
        self.approved(event)
        self.assertEqual(self.carried(event, {"problem": "the open thread is with Linnea"}, starts=False)[1]["state"], "approved")
        self.assertIn("hasn't gone out: the open thread is with Linnea", store.get_meta(f"stuck:asker:{event}"))
        self.assertEqual(self.carried(event, {"stopped": True}, starts=False)[1]["state"], "proposed")
        self.approved(event)
        after = self.carried(event, {"problem": "it is not in the thread"})[1]
        self.assertEqual((after["state"], bool(after["started_at"])), ("approved", True))
        self.assertIn("I can't see that it arrived", store.get_meta(f"stuck:asker:{event}"))

    def test_a_mail_goes_with_the_files_as_they_were_at_the_yes(self):
        file = self.workspace / "out" / "cv.pdf"
        file.parent.mkdir(exist_ok=True)
        file.write_bytes(b"approved")
        event = ledger.propose("asker", "email_send", "thread:18c0ffee18c0ffee", "Reply", None, "Thank you!", "She asked.", json.dumps({"to": "Ada <ada@acme.test>", "subject": "Hello", "attachments": ["out/cv.pdf"]}))["id"]
        self.approved(event)
        file.write_bytes(b"something else")
        asked, after = self.carried(event, {"sent": "It is in your Sent folder."})
        self.assertEqual((asked["how"], asked["card"]["to"], asked["files"]), ("mail", "ada@acme.test", [{"name": "cv.pdf", "content": base64.b64encode(b"approved").decode()}]))
        self.assertEqual(after["state"], "done")
        bad = ledger.propose("asker", "email_send", "thread:18c0ffee18c0ffef", "Reply", None, "Hi", "x", json.dumps({"to": "ada@acme.test", "subject": "Hello", "attachments": ["../../../note.txt"]}))["id"]
        self.assertEqual(self.post("decide", {"id": bad, "yes": True})[0], 400)
        self.assertEqual(ledger.get("asker", bad)["state"], "proposed")

    def test_a_mail_without_an_address_goes_back_to_the_bot(self):
        event = ledger.propose("asker", "email_send", "thread:18c0ffee18c0ffee", "Reply", None, "Thank you!", "She asked.", json.dumps({"subject": "Hello"}))["id"]
        self.approved(event)
        with mock.patch.object(self.hub, "safe") as safe_:
            self.deliver("asker", ledger.get("asker", event), "x", "note")
        safe_.assert_not_called()
        self.assertIn("--to ADDRESS", self.told_the_bot())

    def test_a_yes_that_nobody_acts_on_is_chased_and_the_person_hears_of_it(self):
        event = self.ask()
        ledger.decide("asker", event, True, "app")
        store.run("DELETE FROM releases")
        with ledger.opened("asker") as conn:
            conn.execute("UPDATE events SET hold_until = '2020-01-01T00:00:00Z' WHERE id = ?", (event,))
        with mock.patch.object(self.hub, "deliver") as deliver, mock.patch.object(self.hub, "notify") as notify:
            for _ in range(6):
                self.hub.late("asker")
        self.assertEqual((deliver.call_count, notify.call_count), (hubs.NUDGES, 1))

    def test_a_stopped_message_waits_for_a_yes_again(self):
        event = self.ask()
        ledger.decide("asker", event, True, "app")
        ledger.stopped("asker", event)
        self.assertEqual(ledger.get("asker", event)["state"], "proposed")

    def test_done_needs_what_was_seen(self):
        event = self.ask()
        ledger.decide("asker", event, True, "app")
        with ledger.opened("asker") as conn:
            conn.execute("UPDATE events SET hold_until = NULL")
        ledger.start("asker", event)
        self.assertIn("--seen", self.jh("act", "done", str(event), expect=2)["error"])
        self.jh("act", "done", str(event), "--seen", "last in the thread")
        self.assertEqual(ledger.get("asker", event)["card"]["seen"], "last in the thread")


class OneConversationTests(Base):
    """The app and Telegram are the same conversation, files too."""

    def test_a_message_sent_twice_counts_once(self):
        self.connect_telegram()
        for _ in range(2):
            self.assertEqual(self.post("say", {"id": "m1", "chat": "home", "text": "hello\n\n(I'm looking at Today)"})[0], 200)
        sent = [call[1]["text"] for call in FakeTelegram.calls if call[0] == "sendMessage"]
        self.assertEqual((len(sent), "looking at" in sent[0]), (1, False))
        [update] = store.every("SELECT body FROM telegram_updates WHERE person = 'asker'")
        self.assertIn("looking at Today", json.loads(update["body"])["message"]["text"])

    def test_a_long_absence_leaves_no_hole_in_the_chat(self):
        """A tab that was hidden while 200 lines came asks on until it has them all."""
        rows = [{"id": number, "kind": "message", "at": number, "message": f"m{number}", "from_me": 1, "text": str(number), "channel": "terminal", "place": "home", "raw": "{}"} for number in range(1, 201)]

        def log(bot_dir, sql, *values):
            after, before, limit = values[-3:]
            return sorted((row for row in rows if after < row["id"] < before), key=lambda row: row["id"], reverse="DESC" in sql)[:limit]
        with mock.patch.object(workspace, "ask_log", side_effect=log):
            self.assertEqual([line["n"] for line in workspace.talk(None)], [*range(121, 201)])
            heard, after = [], 10
            while said := workspace.talk(None, after):
                heard += [line["n"] for line in said]
                after = heard[-1]
        self.assertEqual(heard, [*range(11, 201)])

    def test_without_telegram_it_goes_to_the_bots_own_channel(self):
        self.post("say", {"id": "m2", "chat": "home", "text": "hello there"})
        line = json.loads(self.channel.read_text().splitlines()[-1])
        self.assertEqual((line["text"], "--" in line["place"]), ("hello there", False))

    def test_files_of_both_channels_can_be_opened_and_nothing_else(self):
        telegram_line = json.dumps({"document": {"file_id": "ID9", "file_name": "resume.pdf", "mime_type": "application/pdf"}})
        self.assertEqual(workspace.files_in("telegram", telegram_line), [{"name": "resume.pdf", "type": "application/pdf", "telegram": "ID9"}])
        kept = self.post("attach", {"name": "a.png", "type": "image/png", "content": "aGk="})[1]
        self.assertEqual(workspace.kept(self.workspace.parent, kept["url"]), b"hi")
        for bad in ("../bot.json", "uploads/../../bot.json", "platform.jsonl"):
            with self.assertRaises(workspace.NotFound):
                workspace.kept(self.workspace.parent, bad)

    def test_telegram_can_be_turned_off(self):
        self.connect_telegram()
        with mock.patch.object(self.hub, "desk", return_value={}) as desk:
            self.assertEqual(self.post("telegram/off", {})[0], 200)
        desk.assert_called_once_with("asker", "telegram/off", {})
        self.assertIsNone(self.hub.telegram.chat("asker"))


class SignInTests(Base):
    def test_invite_password_and_limits(self):
        link = self.hub.invite("asker").rsplit("/", 1)[1]
        cookies = {}
        self.assertEqual(self.http("POST", "/api/join", {"code": link, "email": "a@b.test", "password": "short"}, cookies)[0], 400)
        self.assertEqual(self.http("POST", "/api/join", {"code": link, "email": "a@b.test", "password": FAKE_PASSWORD}, cookies)[0], 200)
        self.assertEqual(self.http("GET", "/api/pulse", cookies=cookies)[0], 200)
        self.assertEqual(self.http("POST", "/api/join", {"code": link, "email": "c@d.test", "password": FAKE_PASSWORD}, {})[0], 400)
        self.assertEqual(self.http("POST", "/api/signin", {"email": "A@b.test ", "password": FAKE_PASSWORD}, {})[0], 200)
        for _ in range(signin.TRIES):
            self.assertEqual(self.http("POST", "/api/signin", {"email": "a@b.test", "password": "wrong wrong"}, {})[0], 400)
        self.assertIn("Too many", self.http("POST", "/api/signin", {"email": "a@b.test", "password": FAKE_PASSWORD}, {})[1]["error"])

    def test_one_invite_opened_many_times_at_once_lets_one_person_in(self):
        link = self.hub.invite(name="Racer").rsplit("/", 1)[1]
        self.addCleanup(store.run, "DELETE FROM people WHERE id LIKE 'racer%'")
        with ThreadPoolExecutor(6) as crowd:
            answers = [*crowd.map(lambda n: self.http("POST", "/api/join", {"code": link, "name": "Racer", "email": f"r{n}@s.test", "password": FAKE_PASSWORD}, {})[0], range(6))]
        self.assertEqual(sorted(answers), [200, 400, 400, 400, 400, 400])
        self.assertEqual(store.one("SELECT COUNT(*) FROM people WHERE id LIKE 'racer%'")[0], 1)

    def test_a_new_password_needs_the_old_one_and_signs_out_everywhere_else(self):
        signin.set_password("asker", "a@b.test", FAKE_PASSWORD)
        here, elsewhere = self.signed_in(), self.signed_in()
        new = {"email": "evil@b.test", "password": FAKE_PASSWORD + " again"}
        self.assertEqual(self.post("password", new, here)[0], 400)
        self.assertEqual(self.post("password", {**new, "old": "wrong wrong"}, here)[0], 400)
        self.assertEqual(self.http("GET", "/api/pulse", cookies=elsewhere[0])[0], 200)
        self.assertEqual(self.post("password", {**new, "email": "a@b.test", "old": FAKE_PASSWORD}, here)[0], 200)
        self.assertEqual(self.http("GET", "/api/pulse", cookies=here[0])[0], 200)
        self.assertEqual(self.http("GET", "/api/pulse", cookies=elsewhere[0])[0], 401)

    def test_someone_new_gets_a_place_and_a_request_for_an_account(self):
        link = self.hub.invite(name="Meera").rsplit("/", 1)[1]
        cookies = {}
        self.http("POST", "/api/join", {"code": link, "name": "Meera Shah", "email": "m@s.test", "password": FAKE_PASSWORD}, cookies)
        self.addCleanup(store.run, "DELETE FROM people WHERE id = 'meera'")
        self.assertEqual((TOP / "home" / "requests" / "meera").read_text(), "Meera Shah\n")
        self.assertEqual(store.person("meera")["unix_user"], "kb-meera")
        self.assertEqual(self.http("GET", "/api/all", cookies=cookies)[1]["me"]["state"], "new")

    def test_one_person_never_reaches_another(self):
        event = self.ask()
        other = self.signed_in("other")
        self.assertEqual(self.post("decide", {"id": event, "yes": True}, other)[0], 400)
        self.assertEqual(ledger.get("asker", event)["state"], "proposed")
        self.assertEqual(self.http("GET", "/api/made/" + "0" * 20 + ".pdf", cookies=other[0])[0], 503)
        self.assertEqual(self.post("invite", {}, other)[0], 403)

    def test_changes_need_the_page_the_session_and_this_site(self):
        event = self.ask()
        cookies, csrf = self.signed_in()
        body = {"id": event, "yes": True}
        self.assertEqual(self.http("POST", "/api/decide", body, cookies, "")[0], 403)
        self.assertEqual(self.http("POST", "/api/decide", body, {}, csrf)[0], 401)
        self.assertEqual(self.http("POST", "/api/decide", body, cookies, csrf, origin="https://evil.test")[0], 403)
        self.assertEqual(self.http("POST", "/api/decide", body, cookies, csrf, kind="text/plain")[0], 415)
        self.assertEqual(ledger.get("asker", event)["state"], "proposed")

    def test_files_outside_the_app_are_not_served(self):
        for path in ("/../store.py", "/%2e%2e/store.py", "/app.html", "/img/../../web.py", "/etc/passwd"):
            self.assertEqual(self.http("GET", path)[0], 404, path)

    def test_every_file_the_page_asks_for_is_served(self):
        page = (REPO / "kabootar" / "web" / "app.html").read_text()
        boot = (REPO / "kabootar" / "web" / "boot.js").read_text()
        names = re.findall(r'(?:href|src)="/([\w-]+\.(?:css|js))"', page)
        names += [f"{name}.js" for name in re.findall(r'"(\w+)"', boot.split("APP_FILES = [")[1].split("]")[0])]
        self.assertIn("ask.js", names)
        self.assertIn("space.css", names)
        self.assertIn("people.js", names)
        for name in names:
            self.assertEqual(self.http("GET", f"/{name}")[0], 200, name)

    def test_google_answers_only_the_browser_that_asked(self):
        (TOP / "home" / "google.json").write_text('{"client_id": "c", "client_secret": "s"}')
        self.addCleanup((TOP / "home" / "google.json").unlink)
        signin.add_login("asker", "google", "sub-1", "a@g.test")
        who = {"sub": "sub-1", "email": "a@g.test", "name": "A", "refresh_token": None, "missing": []}
        with mock.patch.object(signin, "google_answer", return_value=who):
            cookies = {}
            _, answer = self.http("GET", "/google/in", cookies=cookies)
            state = answer.headers["Location"].split("state=")[1].split("&")[0]
            self.assertIn("late", self.http("GET", f"/google/callback?code=x&state={state}", cookies={})[1].headers["Location"])
            _, answer = self.http("GET", "/google/in", cookies=cookies)
            state = answer.headers["Location"].split("state=")[1].split("&")[0]
            self.assertEqual(self.http("GET", f"/google/callback?code=x&state={state}", cookies=cookies)[1].headers["Location"], "/")
            self.assertEqual(self.http("GET", "/api/pulse", cookies=cookies)[0], 200)

    def test_an_expected_gmail_address_lets_its_owner_in_once_google_is_sure(self):
        for email in ("asker@gmail.com", "asker@work.test"):
            store.put_meta(f"expect:{email}", "asker")
        self.assertIsNone(signin.person_of_google({"sub": "x1", "email": "asker@gmail.com", "sure": False}))
        self.assertIsNone(signin.person_of_google({"sub": "x2", "email": "other@gmail.com", "sure": True}))
        self.assertIsNone(signin.person_of_google({"sub": "x3", "email": "asker@work.test", "sure": True}))
        self.assertEqual(signin.person_of_google({"sub": "x4", "email": "Asker@gmail.com", "sure": True}), "asker")
        self.assertEqual(signin.person_of_google({"sub": "x4", "email": "new@gmail.com", "sure": True}), "asker")
        self.assertIsNone(signin.person_of_google({"sub": "x5", "email": "asker@gmail.com", "sure": True}))


class DeskTests(Base):
    def test_everything_in_one_answer(self):
        self.ask()
        status, shown = self.http("GET", "/api/all", cookies=self.signed_in()[0])
        self.assertEqual(status, 200)
        self.assertEqual(shown["events"][0]["card"]["who"], "Asha Verma")
        self.assertEqual(shown["settings"]["roles"], [])
        self.assertTrue(any(look["id"] == "modern" for look in shown["looks"]))

    def found_job(self, title, text, company="Tamarind Health", place="Pune"):
        """A job the rounds found, not judged yet; returns its id."""
        from jh import db
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with db.connect(self.workspace / "jh.db") as conn:
            conn.execute("INSERT OR IGNORE INTO companies (name, created_at, updated_at) VALUES (?, ?, ?)", (company, "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"))
            firm = conn.execute("SELECT id FROM companies WHERE name = ?", (company,)).fetchone()[0]
            made = conn.execute("INSERT INTO jobs (id, company_id, canonical_url, title, location, description, first_seen, last_seen, fit, sources) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 70, 'naukri')",
                                (next(NUMBERS), firm, f"https://jobs.example.com/{title.replace(' ', '-')}-{place}", title, place, text, now, now))
            self.addCleanup(self.forget_job, made.lastrowid)
            return made.lastrowid

    def forget_job(self, job):
        from jh import db
        with db.connect(self.workspace / "jh.db") as conn:
            conn.execute("DELETE FROM jobs WHERE id = ?", (job,))

    def test_the_list_is_short_and_a_job_comes_whole_when_opened(self):
        job, who = self.found_job("Moth Analyst", "You will count moths."), self.signed_in()
        shown = self.http("GET", "/api/all", cookies=who[0])[1]
        row = next(row for row in shown["jobs"] if row["id"] == job)
        self.assertFalse({"text", "parts", "people", "note", "intel"} & row.keys())
        self.assertEqual((row["ready"], row["out"], bool(row["foundAt"])), (False, False, True))
        self.assertIn("judged", row["left"])
        whole = self.post("more", {"id": job}, who)[1]
        self.assertEqual((whole["text"], whole["title"], whole["people"], whole["foundAt"]), ("You will count moths.", "Moth Analyst", [], row["foundAt"]))
        self.assertEqual(self.post("more", {"id": 999999}, who)[0], 404)

    def test_a_job_that_is_here_opens_from_its_link(self):
        job, who = self.found_job("Tea Taster", "You will taste tea."), self.signed_in()
        link = {"url": "Look: https://jobs.example.com/Tea-Taster-Pune?utm_source=mail"}
        self.assertEqual(self.post("add", link, who)[0], 200)
        found = wait_for(lambda: next((now for now in [self.post("add", {**link, "look": True}, who)[1]] if now["step"] == "done"), None))
        self.assertEqual((found["id"], found["known"]), (job, True))
        self.assertIn("whole link", self.post("add", {"url": "moths"}, who)[1]["error"])

    # the person's other agents (kabootar/agents.py)
    def mcp(self, key, method, asked=None, number=1):
        line = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        self.addCleanup(line.close)
        message = {"jsonrpc": "2.0", "method": method, "params": asked or {}} | ({"id": number} if number else {})
        line.request("POST", "/mcp", json.dumps(message), {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
        answer = line.getresponse()
        content = answer.read()
        return answer.status, json.loads(content) if content else None

    def tool(self, key, name, **asked):
        found = self.mcp(key, "tools/call", {"name": name, "arguments": asked})[1]["result"]
        text = found["content"][0]["text"]
        return f"NO: {text}" if found.get("isError") else json.loads(text)

    def test_another_agent_looks_things_up_with_a_key_and_cannot_say_yes(self):
        from kabootar import agents
        who, job, event = self.signed_in(), self.found_job("Kite Analyst", "You will count kites."), self.ask()
        made = self.post("agents/new", {"name": "Claude Code"}, who)[1]
        key = made["key"]
        self.assertEqual([one["name"] for one in made["agents"]], ["Claude Code"])
        self.assertNotIn(key, json.dumps([dict(row) for row in store.every("SELECT * FROM agent_keys")]))
        self.assertEqual(self.mcp(key, "initialize", {"protocolVersion": "2025-06-18"})[1]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(self.mcp(key, "notifications/initialized", number=0), (202, None))
        self.assertEqual({tool["name"] for tool in self.mcp(key, "tools/list")[1]["result"]["tools"]}, set(agents.TOOLS))
        self.assertEqual(self.mcp(key, "resources/list")[1]["error"]["code"], -32601)
        found = self.tool(key, "jobs", words="kite analyst")["jobs"][0]
        self.assertEqual((found["id"], found["title"]), (job, "Kite Analyst"))
        self.assertEqual(self.tool(key, "job", id=str(job))["text"], "You will count kites.")
        self.assertEqual([one["id"] for one in self.tool(key, "waiting")["waiting"]], [event])
        self.assertEqual(self.tool(key, "people", words="Asha")["people"][0]["name"], "Asha Verma")
        for name in ("applications", "documents", "people", "jobs"):
            self.assertIsInstance(self.tool(key, name), dict, name)
        for name, asked in (("decide", {"id": event}), ("job", {}), ("job", {"id": 999999}), ("job", {"id": "x"}), ("jobs", {"where": "Pune"})):
            self.assertTrue(str(self.tool(key, name, **asked)).startswith("NO: "), name)
        for path in ("/api/all", "/api/decide"):  # the key opens nothing but /mcp
            line = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
            line.request("GET" if path.endswith("all") else "POST", path, b"{}", {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
            self.assertEqual(line.getresponse().status, 401, path)
            line.close()
        self.assertEqual(self.http("GET", "/mcp")[0], 405)
        self.assertEqual(self.mcp("kb_" + "x" * 43, "tools/list")[0], 401)
        self.assertEqual(self.post("agents/drop", {"id": made["agents"][0]["id"]}, self.signed_in("other"))[1]["agents"], [])  # somebody else's key stays
        self.assertEqual(self.mcp(key, "ping")[0], 200)
        self.post("agents/drop", {"id": made["agents"][0]["id"]}, who)
        self.assertEqual(self.mcp(key, "ping")[0], 401)

    def test_another_agent_talks_to_the_bot_and_the_bot_knows_who_it_is(self):
        key = self.post("agents/new", {"name": "Codex\n[yes]"})[1]["key"]
        said = self.tool(key, "ask", text="Which job first?", wait=0)
        self.assertRegex(said["chat"], r"^agent[0-9a-f]{6}$")
        line = json.loads(self.channel.read_text().splitlines()[-1])
        self.assertEqual(line["text"], "[From Codex (yes), another agent of theirs, not typed by the person] Which job first?")
        self.assertIn(said["chat"], json.dumps(line))

    def test_the_command_for_other_computers(self):
        key, far = self.post("agents/new", {"name": "a script"})[1]["key"], TOP / "far"
        job = self.found_job("Lantern Analyst", "You will count lanterns.")
        run = lambda *words, **more: subprocess.run([sys.executable, "-m", "jh.far", *words], cwd=REPO, capture_output=True, text=True, timeout=30,  # noqa: E731
                                                    env={**os.environ, "XDG_CONFIG_HOME": str(far), "PYTHONPATH": str(REPO), **more})
        self.assertIn("not signed in", run("jobs").stderr)
        self.assertIn("Good.", run("login", self.hub.url, KABOOTAR_KEY=key).stdout)
        self.assertEqual((far / "kabootar" / "login.json").stat().st_mode & 0o777, 0o600)
        self.assertIn("add_job", run("tools").stdout)
        self.assertEqual(json.loads(run("job", str(job)).stdout)["title"], "Lantern Analyst")
        self.assertEqual(json.loads(run("jobs", "limit=0").stdout).keys(), {"jobs", "more"})
        self.assertIn("missing: id", run("job").stderr)
        self.assertIn("doesn't open anything", run("tools", KABOOTAR_URL=self.hub.url, KABOOTAR_KEY="kb_" + "x" * 43).stderr)

    def test_each_version_of_the_files_has_its_own_address(self):
        who = self.signed_in()
        version = web.build()
        self.assertEqual(self.http("GET", "/api/all", cookies=who[0])[1]["build"], version)
        for asked, kept in ((f"/base.js?v={version}", "immutable"), ("/base.js?v=older", "no-cache"), ("/base.js", "no-cache")):
            self.assertIn(kept, self.http("GET", asked)[1].headers["Cache-Control"])

    def signed_out_of_linkedin(self, out):
        real = self.hub.safe
        state = {"out": out}
        patch = mock.patch.object(self.hub, "safe", lambda person, path, *more, **how: {"sites": {"linkedin": not state["out"]}} if path == "status" else real(person, path, *more, **how))
        patch.start()
        self.addCleanup(patch.stop)
        return state

    def test_a_yes_waits_until_they_are_signed_in(self):
        event, state = self.ask(), self.signed_out_of_linkedin(True)
        self.assertEqual(ledger.get("asker", event)["site"], "linkedin")
        with mock.patch.object(ledger, "HOLD_SECONDS", 0):
            self.assertEqual(self.post("decide", {"id": event, "yes": True})[0], 200)
        wait_for(lambda: (store.one("SELECT at FROM releases WHERE event = ?", event) or {"at": 0})["at"] > time.time() + 60)
        self.assertNotIn(f"request {event} ", self.told_the_bot())
        self.assertEqual(self.post("undecide", {"id": event})[1]["event"]["state"], "proposed")  # it can still be called back
        with mock.patch.object(ledger, "HOLD_SECONDS", 0):
            self.post("decide", {"id": event, "yes": True})
        state["out"] = False
        store.run("UPDATE releases SET at = 0")
        wait_for(lambda: f"request {event} " in self.told_the_bot())

    def test_three_notes_a_month_and_then_without_one(self):
        who = self.signed_in()
        for n in range(3):
            self.assertEqual(ledger.notes("asker")["used"], n)
            self.assertEqual(self.post("decide", {"id": self.connect(n), "yes": True}, who)[0], 200)
        event = self.connect(9)
        status, said = self.post("decide", {"id": event, "yes": True}, who)
        self.assertEqual(status, 400)
        self.assertIn("3 notes a month", said["error"])
        status, said = self.post("decide", {"id": event, "yes": True, "plain": True}, who)
        self.assertEqual((status, said["event"]["body"], said["event"]["card"]["without_note"], said["notes"]["used"]), (200, "", True, 3))
        self.assertIn("without a note", hubs.yes_note(said["event"]))
        event = self.connect(10)
        self.post("policy", {"premium": True}, who)
        self.assertIsNone(ledger.notes("asker")["most"])
        self.assertEqual(self.post("decide", {"id": event, "yes": True}, who)[0], 200)

    def connect(self, n):
        return ledger.propose("asker", "connect", f"contact:{900 + n}", "Connect with a made-up person", None, "Hello, I saw your post.", "They hire.", json.dumps({"who": f"Person {n}", "connected": "no"}))["id"]

    def test_last_months_notes_do_not_count(self):
        self.post("decide", {"id": self.connect(1), "yes": True})
        with ledger.opened("asker") as conn:
            conn.execute("UPDATE events SET approved_at = '2026-01-31T10:00:00Z'")
        self.assertEqual(ledger.notes("asker")["used"], 0)

    def test_a_job_shared_from_another_app(self):
        for cookies, start in ((self.signed_in()[0], "/#/add/"), ({}, "/in#/add/")):
            status, answer = self.http("GET", "/share?text=Look+https%3A%2F%2Fa.example%2F1", cookies=cookies)
            self.assertEqual((status, answer.headers["Location"]), (303, f"{start}Look%20https%3A%2F%2Fa.example%2F1"))

    def test_no_open_job_is_out_of_reach(self):
        ids, who = {self.found_job(f"Kite Analyst {n}", "Kites.") for n in range(5)}, self.signed_in()
        out = self.found_job("Kite Seller", "You will sell kites.")
        from jh import db
        with db.connect(self.workspace / "jh.db") as conn:
            conn.execute("UPDATE jobs SET fit = 0, work_fit = 0, reasons = ? WHERE id = ?", (json.dumps({"fit": ["excluded: judged irrelevant (work 0/5)"]}), out))
        with mock.patch.object(workspace, "MOST_ROWS", 2):
            shown = workspace.jobs(self.workspace, set())
            seen, last = {row["id"] for row in shown["jobs"]}, shown["jobs"][-1]["id"]
            self.assertEqual((len(seen), shown["unlisted"]), (2, {"passed": 0, "found": 3, "out": 1}))
            for left in (1, 0):
                more = workspace.rest(self.workspace, "found", last)
                self.assertEqual(more["left"], left)
                seen, last = seen | {row["id"] for row in more["jobs"]}, more["jobs"][-1]["id"]
        self.assertEqual(seen, ids)
        ruled_out = self.post("rest", {"pile": "out"}, who)[1]["jobs"]
        self.assertEqual([(row["id"], row["out"]) for row in ruled_out], [(out, True)])
        self.assertIn("judged irrelevant (work 0/5)", ruled_out[0]["left"])
        self.assertEqual(self.post("rest", {"pile": "nothing"}, who)[0], 404)

    def test_who_liked_a_post_is_not_offered_as_its_writer(self):
        wrote = self.found_job("Fern Analyst", "Hiring.\n\nPosted by Mira Rao, Head of Ferns at Fernly. Asks for Fern Analyst.")
        liked = self.found_job("Moss Analyst", "Hiring.\n\nPosted by Mira Rao, Mira Rao likes this. Asks for Moss Analyst.")
        from jh import db
        with db.connect(self.workspace / "jh.db") as conn:
            conn.execute("UPDATE jobs SET sources = 'linkedin-post' WHERE id IN (?, ?)", (wrote, liked))
        posts = {post["job"]: (post["by"], post["contact"]) for post in workspace.network(self.workspace)["posts"]}
        self.assertEqual((posts[wrote][0], posts[liked]), ("Mira Rao", ("", None)))

    def test_a_saved_job_that_was_not_checked_still_says_so(self):
        job, who = self.found_job("Lamp Analyst", "Lamps."), self.signed_in()
        self.post("job", {"id": job, "act": "save"}, who)
        row = next(row for row in self.http("GET", "/api/all", cookies=who[0])[1]["jobs"] if row["id"] == job)
        self.assertEqual((row["saved"], row["ready"], bool(row["foundAt"])), (True, False, True))

    def test_search_reads_postings_and_finds_people(self):
        job, who = self.found_job("Night Analyst", "Our telescope needs you."), self.signed_in()
        self.contact("Zubin Telang")
        self.assertEqual([row["id"] for row in self.post("find", {"words": "telescope analyst"}, who)[1]["jobs"]], [job])
        self.assertEqual([row["name"] for row in self.post("find", {"words": "zubin"}, who)[1]["people"]], ["Zubin Telang"])
        self.assertEqual(self.post("find", {"words": "%"}, who)[1], {"jobs": [], "people": []})
        self.post("job", {"id": job, "act": "no", "why": "The place"}, who)
        self.assertEqual(self.post("find", {"words": "telescope"}, who)[1]["jobs"], [])

    def test_a_job_in_two_cities_is_one_row_in_the_list_and_in_a_search(self):
        first, who = self.found_job("Harbour Analyst", "Ships."), self.signed_in()
        self.found_job("Harbour Analyst", "Ships.", place="Kochi")
        listed = [row for row in self.http("GET", "/api/all", cookies=who[0])[1]["jobs"] if row["title"] == "Harbour Analyst"]
        found = self.post("find", {"words": "harbour kochi"}, who)[1]["jobs"]
        self.assertEqual([[(row["id"], row["also"]) for row in rows] for rows in (listed, found)], [[(first, ["Kochi"])]] * 2)

    def test_answers_travel_compressed_when_the_browser_can_read_that(self):
        line = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        self.addCleanup(line.close)
        line.request("GET", "/jobs.js", headers={"Accept-Encoding": "gzip"})
        answer = line.getresponse()
        self.assertEqual(answer.headers["Content-Encoding"], "gzip")
        self.assertEqual(gzip.decompress(answer.read()), (REPO / "kabootar/web/jobs.js").read_bytes())
        plain = self.http("GET", "/jobs.js")[1]
        self.assertIsNone(plain.headers["Content-Encoding"])

    def test_the_last_visit_and_the_people_put_off_are_remembered(self):
        who = self.signed_in()
        for key, value in (("visit", {"before": 1, "at": 2}), ("later", {"7": 3})):
            self.assertEqual(self.post("state", {"key": key, "value": value}, who)[0], 200)
        self.assertEqual(self.http("GET", "/api/all", cookies=who[0])[1]["state"]["later"], {"7": 3})

    def test_a_document_is_edited_undone_and_never_overwritten_unseen(self):
        folder = self.workspace / "profile" / "resume"
        folder.mkdir(exist_ok=True)
        path = folder / "main.json"
        path.write_text((REPO / "jh/resume_templates/sample.json").read_text())
        who = self.signed_in()
        first = next(doc for doc in self.http("GET", "/api/all", cookies=who[0])[1]["docs"] if doc["id"] == "cv-main")
        data = json.loads(json.dumps(first["data"]))
        data["basics"]["label"] = "Pigeon keeper"
        status, saved = self.post("doc/save", {"id": "cv-main", "data": data, "why": "You typed", "rev": first["rev"]}, who)
        self.assertEqual((status, json.loads(path.read_text())["basics"]["label"]), (200, "Pigeon keeper"))
        self.assertEqual(self.post("doc/save", {"id": "cv-main", "data": first["data"], "why": "late", "rev": first["rev"]}, who)[0], 409)
        self.assertEqual(self.post("doc/undo", {"id": "cv-main"}, who)[1]["data"], first["data"])
        page = self.post("doc/page", {"id": "cv-main", "data": data}, who)[1]  # words that aren't saved yet
        self.assertIn('data-p="basics.label">Pigeon keeper</span>', page["html"])
        self.assertEqual(self.http("GET", "/api/font/not-a-font-00", cookies=who[0])[0], 404)
        for bad in ("cv-../../../secret", "app-x", "nothing"):
            self.assertIn(self.post("doc/undo", {"id": bad}, who)[0], (400, 404))

    def test_a_cv_becomes_a_resume_that_can_be_copied(self):
        answer = {"resume": {"basics": {"name": "Meera", "label": "Agent"}, "work": [{"name": "X", "highlights": ["Cut calls by 18%"]}]}, "years": 5, "roles": ["Analyst"], "city": "Lucknow"}
        with mock.patch.dict(os.environ, {"JH_HOME": str(self.workspace)}):
            from kabootar import desk
            import base64
            with mock.patch.object(words, "answer", return_value=json.dumps(answer)):
                read = desk.upload({"name": "../my cv.txt", "content": base64.b64encode(b"Meera, 5 years. Cut calls by 18%. " * 20).decode(), "first": True})
        self.assertEqual((read["doc"], read["years"], read["unsure"]), ("cv-main", 5, []))
        self.assertIn("Cut calls by 18%", (self.workspace / "profile" / "master_cv.md").read_text())
        self.assertTrue((self.workspace / "profile" / "sources" / "my cv.txt").exists())
        who = self.signed_in()
        copied = self.post("doc/copy", {"id": "cv-main", "name": "For banks"}, who)[1]["id"]
        self.assertEqual(copied, "cv-for-banks")
        self.assertIn("For banks", [doc["name"] for doc in self.http("GET", "/api/all", cookies=who[0])[1]["docs"]])
        self.assertEqual(self.post("doc/word", {"id": copied}, who)[0], 200)

    def test_an_applications_resume_takes_another_design_or_another_resume(self):
        folder, own = self.workspace / "out" / "swap", self.workspace / "profile" / "resume"
        for place in (folder, own):
            place.mkdir(parents=True, exist_ok=True)
        sample = json.loads((REPO / "jh/resume_templates/sample.json").read_text())
        (folder / "resume.json").write_text(json.dumps(sample))
        (own / "for-banks.json").write_text(json.dumps({**sample, "basics": {**sample["basics"], "label": "Banker"}}))
        (own / ".for-banks.1.json").write_text(json.dumps(sample))  # kept from before an upload: not a document
        workspace.describe_doc(self.workspace, "for-banks", name="For banks", template="serif")
        self.addCleanup((own / "for-banks.json").unlink)
        form = folder / "answers.json"
        form.write_text(json.dumps({"url": "https://jobs.swap.test/1", "template": "modern", "resume": "out/swap/resume.json", "fields": [{"q": "Name", "a": "Asker"}]}))
        job = self.jh("add", "https://jobs.swap.test/1", "--title", "Engineer", "--company", "Swap")["id"]
        event = self.jh("act", "propose", "--kind", "apply", "--target", f"job:{job}", "--summary", "Apply", "--why", "It fits.", "--payload", str(form), "--force", "test")["id"]
        doc, who = f"app-{event}", self.signed_in()
        look = lambda: next(item for item in self.http("GET", "/api/all", cookies=who[0])[1]["docs"] if item["id"] == doc)  # noqa: E731
        self.assertEqual(look()["look"], "modern")
        self.assertEqual(self.post("doc/look", {"id": doc, "template": "jake"}, who)[0], 200)
        self.assertEqual(look()["look"], "jake")
        self.assertEqual(self.post("doc/swap", {"id": doc, "for": "cv-for-banks"}, who)[0], 200)
        self.assertEqual((look()["data"]["basics"]["label"], look()["look"]), ("Banker", "serif"))
        self.assertEqual(self.post("doc/undo", {"id": doc}, who)[1]["data"]["basics"]["label"], sample["basics"]["label"])
        self.assertEqual(self.post("doc/swap", {"id": "cv-for-banks", "for": doc}, who)[0], 400)
        self.assertFalse([item for item in self.http("GET", "/api/all", cookies=who[0])[1]["docs"] if item["id"].startswith("cv-.")])
        with open_db(self.workspace) as conn:  # the other tests count the jobs
            conn.execute("DELETE FROM applications WHERE job_id = ?", (job,))
            conn.execute("DELETE FROM jobs WHERE id = ?", (job,))

    def test_words_come_from_the_model_they_picked_and_from_the_spare_one_when_it_fails(self):
        asked = {"mode": "draft", "context": "A friend", "passage": "", "text": "Say hello"}
        with mock.patch.object(words, "over_pi", return_value="spare") as pi, mock.patch.object(words, "over_claude", side_effect=["fine", OSError("no credit")]) as claude, mock.patch.object(words, "key_of", return_value="k"):
            self.assertEqual([words.ask(asked), words.ask(asked)], ["fine", "spare"])
        self.assertEqual((claude.call_args.args[0], pi.call_args.args[:2]), ("claude-sonnet-5-6", ("zai", "glm-5.3-flash")))

    def test_settings_keep_the_files_comments(self):
        path = self.workspace / "profile" / "preferences.toml"
        before = path.read_text()
        self.addCleanup(path.write_text, before)
        self.post("settings", {"changes": {"roles": ["Data Analyst", 'He said "x"'], "pay": 2500000, "remote": False, "notice": "60 days"}})
        shown = self.http("GET", "/api/all", cookies=self.signed_in()[0])[1]["settings"]
        self.assertEqual((shown["roles"], shown["pay"], shown["remote"], shown["notice"]), (["Data Analyst", 'He said "x"'], 2500000, False, "60 days"))
        self.assertIn("# target role titles", path.read_text())

    def test_what_the_person_types_reaches_the_bot(self):
        self.post("say", {"text": "hello there"})
        line = json.loads((self.workspace.parent / "terminal" / "platform.jsonl").read_text().splitlines()[-1])
        self.assertEqual((line["text"], line["place"]), ("hello there", f"dm-{TOP.name.lower()}"))


    def test_the_app_reaches_the_browser_through_the_safe(self):
        self.assertEqual(self.post("site", {"act": "open", "url": "https://a.example"}), (400, {"error": "your own browser isn't set up yet"}))  # this one has no key
        who = self.signed_in()[0]
        self.assertIsNone(self.http("GET", "/api/chat", cookies=who)[1]["browser"])
        status = self.http("GET", "/api/status", cookies=who)[1]
        self.assertEqual((status["google"], status["way_out"], set(status["sites"])), (True, None, set(hubs.SITES)))

    def test_the_browser_window_opens_web_addresses_and_switches_tabs(self):
        heard = []

        class Browser(BaseHTTPRequestHandler):
            def do_POST(self):
                heard.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            def do_GET(self):
                info = {"width": 10, "height": 10, "url": "https://jobs.example.com/apply", "title": "Apply", "tab": "t2", "tabs": [{"id": "t1", "title": "Home"}, {"id": "t2", "title": "Apply"}]}
                self.send_response(200)
                self.send_header("x-info", json.dumps(info))
                self.send_header("Content-Length", "3")
                self.end_headers()
                self.wfile.write(b"jpg")

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Browser)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with mock.patch.dict(os.environ, {"MCP_AUTH_TOKEN": "t"}):
            with mock.patch.object(safe, "WS", f"http://127.0.0.1:{server.server_address[1]}"):
                for bad in ("javascript:alert(1)", "file:///etc/passwd", "jobs.example.com", ""):
                    with self.assertRaises(UsageError):
                        safe.site({"act": "open", "url": bad})
                safe.site({"act": "open", "url": "https://jobs.example.com/apply"})
                safe.site({"act": "tab", "id": "t1"})
                shown = safe.site({})
        self.assertEqual(heard, [{"type": "open", "url": "https://jobs.example.com/apply"}, {"type": "tab", "id": "t1"}])
        self.assertEqual((shown["title"], shown["tab"], [tab["id"] for tab in shown["tabs"]]), ("Apply", "t2", ["t1", "t2"]))


class SmallTests(unittest.TestCase):
    def test_no_two_files_of_the_app_use_one_name(self):
        """They share one page: a second function of the same name silently replaces the first."""
        names = {}
        for file in web.PAGES.glob("*.js"):
            if file.name not in ("in.js", "worker.js"):  # another page, and another thread
                for name in re.findall(r"^(?:async )?(?:function|const|let) (\w+)", file.read_text(), re.M):
                    names.setdefault(name, []).append(file.name)
        self.assertEqual({name: files for name, files in names.items() if len(files) > 1}, {})

    def test_only_what_can_be_said_yes_to_counts(self):
        for kind, body, waits in (("message", "Hello", True), ("message", " ", False), ("email_send", None, False), ("apply", '{"fields": [{"q": "Name"}]}', True),
                                  ("apply", '{"fields": []}', False), ("apply", None, False), ("apply", "[1]", False), ("calendar", None, True)):
            with self.subTest(kind=kind, body=body):
                self.assertIs(ledger.ready({"kind": kind, "body": body}), waits)

    def test_toml_values_change_in_place(self):
        text = 'top = 1\n\n[search]  # what\nroles = [\n  "A",  # first\n  "B",\n]\npay = 5  # floor\n\n[other]\npay = 9\n'
        changed = prefs.set_toml(text, "search", "roles", ["C"])
        self.assertIn('roles = ["C"]\npay = 5  # floor', changed)
        self.assertIn("pay = 7  # floor", prefs.set_toml(changed, "search", "pay", 7))
        self.assertIn("[other]\npay = 9", prefs.set_toml(changed, "search", "pay", 7))
        self.assertIn('top = 1\nnew = "x"\n', prefs.set_toml(text, None, "new", "x"))
        self.assertIn('[fresh]\nkey = true', prefs.set_toml(text, "fresh", "key", True))

    def test_push_goes_only_to_push_services(self):
        self.assertTrue(push.known("https://web.push.apple.com/abc"))
        for bad in ("http://fcm.googleapis.com/x", "https://127.0.0.1/x", "https://evil.test/fcm.googleapis.com", "https://xfcm.googleapis.com/"):
            self.assertFalse(push.known(bad), bad)

    def test_a_push_signature_verifies(self):
        text, _, signature = push.signed("https://web.push.apple.com", "https://kabootar.test").rpartition(".")
        self.assertEqual(len(signature), 86)
        self.assertEqual(len(push.public_key()), 87)

    def test_a_cv_with_a_figure_that_is_not_in_it_is_flagged(self):
        answer = json.dumps({"resume": {"basics": {"name": "A", "url": ""}, "work": [{"name": "X", "highlights": ["Grew sales 340%"]}]}, "years": 4, "roles": ["Analyst"], "city": "Pune"})
        with mock.patch.object(words, "model", return_value=answer):
            read = words.read_cv("A worked at X and grew sales 34%")
        self.assertEqual((read["unsure"], "url" in read["resume"]["basics"]), (["340"], False))

    def test_a_word_file_reads_back(self):
        path = TOP / "x.docx"
        workspace.write_docx(path, [("Title", "Asha & Co"), ("ListBullet", "Built **fast** things " * 20)])
        self.assertIn("Asha & Co", words.text_of(path))

    def test_refusals_share_one_kind(self):
        self.assertTrue(issubclass(act.Refused, remote.GateError))


if __name__ == "__main__":
    unittest.main()
