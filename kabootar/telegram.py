"""Telegram, for everyone, through one bot whose real token only this service holds.

Each person's Pots connects here instead of to Telegram, with a made-up token (deploy/telegram-here.mjs points it at this
server). It gets that person's messages and can write only to them. Taps on a request never reach the bot: they are
answered here, from Telegram's own report of who tapped which message, so the bot can neither make a yes nor fake one."""

import hashlib
import hmac
import html
import json
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlencode

from kabootar import ledger, store

API = "https://api.telegram.org"
LONGEST_ASK = 3300  # longer than this is not shown whole, so it cannot be approved from the chat
RINGS = 3  # with this many requests open already, the next ones come without a sound
AT_ONCE = 5  # how many that never got their message are sent in one go
MINE = re.compile(r"[jn]h:(\d+)(?:,\d+)*:(\w+)")  # nh: and several ids are on buttons the bot made itself, before this service
APP_LINK = re.compile(r"\[([^\[\]\n]*)\]\(#/([\w/.%-]+)\)")  # [words](#/approve/80): the app's own pages, which Telegram can't open
LOOKING = re.compile(r"\n\n\(I'm looking at [^)]*\)$")  # what was on their screen in the app: for the bot, not for the chat (withLook in talk.js)
UPDATES = ["message", "edited_message", "message_reaction", "my_chat_member", "callback_query"]
WITHOUT_CHAT = ("getMe", "getFile", "answerCallbackQuery")
IN_THEIR_CHAT = {"sendMessage", "sendRichMessage", "sendPhoto", "sendDocument", "sendVoice", "sendAudio", "sendVideo", "sendAnimation", "sendMediaGroup", "sendChatAction",
                 "editMessageText", "editMessageCaption", "editMessageReplyMarkup", "editMessageMedia", "deleteMessage", "setMessageReaction", "getChat", "getChatMember"}
PART_NAME = re.compile(r'name="([^"\r\n]+)"(?:; filename="([^"\r\n]*)")?')
NAMES = {"connect": "Connection request", "email_send": "Email", "apply": "Job application", "referral_ask": "Referral ask"}
DOLLAR = re.compile(r"(`[^`\n]*`|```.*?```)|(?<!\\)\$", re.DOTALL)  # Telegram reads "$30 to $50" as a formula, except in code
IST = timezone(timedelta(hours=5, minutes=30))
ARRIVED = threading.Condition()
DOOR = re.compile(r"door:(\d+):([yn])")


class TelegramError(Exception):
    pass


def raw(token, method, body=b"", kind="application/json", timeout=70):
    """One call to Telegram: (status, answer bytes)."""
    ask = urllib.request.Request(f"{API}/bot{token}/{method}", body or None, {"Content-Type": kind})
    try:
        with urllib.request.urlopen(ask, timeout=timeout) as answer:
            return answer.status, answer.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def verify_app(token, init_data, longest=3600):
    """The Telegram account that opened the app inside Telegram, checked with the bot's token; None when it is not genuine."""
    fields = dict(parse_qsl(init_data, keep_blank_values=True))
    given = fields.pop("hash", "")
    text = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fresh = abs(time.time() - int(fields.get("auth_date") or 0)) < longest
    if not fresh or not hmac.compare_digest(hmac.new(key, text.encode(), hashlib.sha256).hexdigest(), given):
        return None
    return json.loads(fields.get("user") or "{}").get("id")


class Telegram:
    def __init__(self, hub, token, public_url):
        self.hub, self.token, self.url = hub, token, public_url
        self.name = None

    def call(self, method, **fields):
        status, answer = raw(self.token, method, json.dumps(fields).encode())
        answer = json.loads(answer)
        if not answer.get("ok"):
            raise TelegramError(f"{method}: {answer.get('description', status)}")
        return answer["result"]

    def run(self):
        """Fetch everything the bot gets, forever. An update is confirmed to Telegram only after it was dealt with."""
        wait = 1
        while True:
            try:
                if not self.name:
                    self.name = self.call("getMe")["username"]
                    self.quietly("setChatMenuButton", menu_button={"type": "web_app", "text": "Open app", "web_app": {"url": f"{self.url}/tg/today"}})
                offset = int(store.get_meta("telegram_offset") or 0)
                for update in self.call("getUpdates", offset=offset, timeout=50, allowed_updates=UPDATES):
                    try:
                        self.receive(update)
                    except Exception as error:  # noqa: BLE001 - one odd update must not stop the rest
                        print(f"telegram update {update['update_id']}: {error}", flush=True)
                    store.put_meta("telegram_offset", str(update["update_id"] + 1))
                wait = 1
            except (OSError, ValueError, TelegramError) as error:
                print(f"telegram: {error}", flush=True)
                time.sleep(wait)
                wait = min(60, wait * 2)

    # ------------------------------------------------------------ what comes in

    def receive(self, update):
        tap = update.get("callback_query")
        message = update.get("message") or update.get("edited_message") or update.get("my_chat_member") or update.get("message_reaction")
        chat = (tap["message"]["chat"] if tap and tap.get("message") else message["chat"] if message else {})
        if chat.get("type") != "private":
            return
        sender = tap["from"] if tap else message.get("from") or message.get("user") or {}
        link = store.one("SELECT * FROM telegram_links WHERE chat = ?", sender.get("id"))
        text = (update.get("message") or {}).get("text", "")
        begin = re.fullmatch(r"/start ([\w-]{10,64})", text)
        if begin:
            return self.begin(begin[1], sender, link)
        if link is None:
            if text:
                self.call("sendMessage", chat_id=sender["id"], text="I carry letters for people who were invited. If that's you, open the app and pick Connect Telegram.")
            return
        held = DOOR.fullmatch(tap.get("data") or "") if tap else None
        if held:
            return self.tapped_door(link["person"], tap, int(held[1]), held[2] == "y")
        mine = MINE.fullmatch(tap.get("data") or "") if tap else None
        if mine:
            return self.tapped(link["person"], tap, int(mine[1]), mine[2])
        self.hand_on(link["person"], update)

    def hand_on(self, person, update):
        """Put an update where the person's bot fetches it. Lines written in the app come in between Telegram's own, so the bot
        gets numbers from here: always one more, never less than Telegram's."""
        with ARRIVED:
            last = int(store.get_meta(f"telegram_given:{person}") or int(store.get_meta("telegram_offset") or 0) - 1)
            number = max(last + 1, update.get("update_id", 0))
            store.put_meta(f"telegram_given:{person}", str(number))
            store.run("INSERT INTO telegram_updates VALUES (?, ?, ?)", person, number, json.dumps({**update, "update_id": number}))
            ARRIVED.notify_all()

    def from_app(self, person, chat, text, files=()):
        """What they wrote or attached in the app, into their Telegram chat and on to their bot. `files`: (name, type, bytes)."""
        me = {"id": chat, "is_bot": False, "first_name": store.person(person)["name"]}
        about = {"from": me, "chat": {"id": chat, "type": "private", "first_name": me["first_name"]}, "date": int(time.time())}
        seen = LOOKING.sub("", text)
        for number, (name, kind, content) in enumerate(files):
            sent = self.send_file(chat, name, kind, content, f"You, in the app{f': {seen}' if seen and not number else ''}"[:1000])
            part = next(key for key in ("document", "audio", "video", "animation") if key in sent)
            self.hand_on(person, {"message": {**about, "message_id": sent["message_id"], part: sent[part], "caption": (text or "(a file)") if not number else "(a file)"}})
        if not files:
            shown = self.call("sendMessage", chat_id=chat, text=f"<b>You, in the app</b>\n<blockquote>{html.escape(cut(seen))}</blockquote>", parse_mode="HTML", disable_notification=True)
            self.hand_on(person, {"message": {**about, "message_id": shown["message_id"], "text": text}})

    def send_file(self, chat, name, kind, content, caption):
        """A file as it is, without Telegram making a smaller picture of it."""
        line = secrets.token_hex(16)
        fields = {"chat_id": chat, "caption": caption, "disable_notification": "true", "disable_content_type_detection": "true"}
        body = b"".join(f'--{line}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode() for key, value in fields.items())
        safe, kind = re.sub(r'[\r\n"]', "", name), kind if re.fullmatch(r"[\w.+-]+/[\w.+-]+", kind) else "application/octet-stream"
        body += f'--{line}\r\nContent-Disposition: form-data; name="document"; filename="{safe}"\r\nContent-Type: {kind}\r\n\r\n'.encode() + content + f"\r\n--{line}--\r\n".encode()
        answer = json.loads(raw(self.token, "sendDocument", body, f"multipart/form-data; boundary={line}")[1])
        if not answer.get("ok"):
            raise TelegramError(f"sendDocument: {answer.get('description')}")
        return answer["result"]

    def file(self, file_id):
        """The bytes of a file from this bot's chats."""
        path = self.call("getFile", file_id=file_id)["file_path"]
        with urllib.request.urlopen(f"{API}/file/bot{self.token}/{path}", timeout=120) as answer:
            return answer.read()

    def begin(self, code, sender, link):
        """/start CODE: connect this Telegram account to a person."""
        found = self.hub.codes.take(code, ("telegram-link",))
        chat = sender["id"]
        if found is None:
            return self.call("sendMessage", chat_id=chat, text="That link has expired. Ask the app for a new one.")
        kind, data = found
        if kind == "telegram-link":
            if link and link["person"] != data["person"]:
                return self.call("sendMessage", chat_id=chat, text="This Telegram account already belongs to someone else here.")
            store.run("UPDATE telegram_links SET chat = ? WHERE person = ?", chat, data["person"])
            store.run("INSERT OR REPLACE INTO logins (kind, subject, person, label, created_at) VALUES ('telegram', ?, ?, ?, ?)",
                      str(chat), data["person"], sender.get("username") or sender.get("first_name"), time.time())
            self.call("sendMessage", chat_id=chat, text="Connected. When something needs your yes, I'll bring it here too.")
            return self.hub.telegram_linked(data["person"], chat)

    def ask_door(self, person, number, shown):
        """A step in the browser nobody can read was held: may it leave?"""
        chat = self.chat(person)
        if not chat:
            return
        text = f"<b>May I send this to {html.escape(shown['site'] or 'this site')}?</b>\nI can't tell what this step does, so I held it back. Nothing has left.\n\nI did: {html.escape(shown['did'] or 'a step on the page')}"
        sent = self.call("sendMessage", chat_id=chat, text=text, parse_mode="HTML", disable_notification=not self.rings(person), reply_markup={"inline_keyboard": [
            [{"text": "Let it through", "callback_data": f"door:{number}:y"}, {"text": "No", "callback_data": f"door:{number}:n"}], [{"text": "See what it carries", "web_app": {"url": f"{self.url}/tg/browser"}}]]})
        store.put_meta(f"door-message:{number}", str(sent["message_id"]))

    def tapped_door(self, person, tap, number, allow):
        """Only a tap on our own question counts: a bot could put the same answer behind a button of its own."""
        if store.get_meta(f"door-message:{number}") != str(tap["message"]["message_id"]):
            return self.quietly("answerCallbackQuery", callback_query_id=tap["id"], text="That isn't my question. Look in the app.", show_alert=True)
        try:
            self.hub.door_answer(person, number, allow)
            became = "You let it through. I do that step again." if allow else "Held back."
        except ledger.Refused as error:
            became = str(error).capitalize() + "."
        self.quietly("answerCallbackQuery", callback_query_id=tap["id"])
        self.quietly("editMessageText", chat_id=tap["from"]["id"], message_id=tap["message"]["message_id"], text=f"{tap['message'].get('text', '')}\n\n{became}")

    def tapped(self, person, tap, event_id, letter):
        """Every tap gets an answer they can see: the message changes, or a note says why it didn't count."""
        try:
            note = self.answer(person, tap, event_id, letter)
        except Exception as error:  # noqa: BLE001 - whatever broke, the tap must not be left spinning
            print(f"telegram tap {person} {event_id} {letter}: {error!r}", flush=True)
            note = "That didn't work. Press Open app, next to where you type, and answer it there."
        print(f"telegram tap {person} {event_id} {letter}: {note or 'done'}", flush=True)
        self.quietly("answerCallbackQuery", callback_query_id=tap["id"], **({"text": note[:190], "show_alert": True} if note else {}))

    def answer(self, person, tap, event_id, letter):
        """A tap on a request counts only on the message this service sent for it, which shows the exact words. Returns what to tell them."""
        chat, message = tap["from"]["id"], tap["message"]["message_id"]
        if letter not in ("a", "r", "u") or not store.one("SELECT 1 FROM telegram_asks WHERE person = ? AND event = ? AND message = ?", person, event_id, message):
            became = self.refresh(person, event_id)
            return became or "That was an old message. The current one is below: tap there."
        try:
            if letter == "u":
                self.hub.undecide(person, event_id)
            else:
                self.hub.decide(person, event_id, letter == "a", f"telegram:@{chat}")
        except (ledger.Refused, LookupError) as error:
            self.refresh(person, event_id)
            return str(error)
        return ""

    # ------------------------------------------------------------ what goes out

    def chat(self, person):
        link = store.one("SELECT chat FROM telegram_links WHERE person = ?", person)
        return link and link["chat"]

    def ask(self, person, event, again=False):
        """Show one request with its exact words, always as the newest message about it."""
        chat = self.chat(person)
        if not chat:
            return
        old = store.one("SELECT message FROM telegram_asks WHERE person = ? AND event = ?", person, event["id"])
        others = store.one("SELECT COUNT(*) FROM telegram_asks WHERE person = ? AND event != ?", person, event["id"])[0]
        text, whole = describe(event)
        know = self.hub.before_yes(person, event)
        if know:
            text += f"\n\n{html.escape(know)}"
        read = {"text": "Open and edit" if whole else "Read it in the app", "web_app": {"url": f"{self.url}/tg/approve/{event['id']}"}}
        rows = [[{"text": f"✅ {verb(event)}", "callback_data": f"jh:{event['id']}:a"}, {"text": "Skip", "callback_data": f"jh:{event['id']}:r"}]] if whole else []
        sent = self.call("sendMessage", chat_id=chat, text=text, parse_mode="HTML", link_preview_options={"is_disabled": True},
                         disable_notification=(others >= RINGS and not again) or not self.rings(person), reply_markup={"inline_keyboard": [*rows, [read]]})
        store.run("INSERT OR REPLACE INTO telegram_asks VALUES (?, ?, ?, ?)", person, event["id"], sent["message_id"], text)
        if old:
            self.quietly("deleteMessage", chat_id=chat, message_id=old["message"])

    def rings(self, person):
        """The phone rings once for each thing: Telegram comes without a sound to someone whose app rings, unless they want both."""
        return not self.hub.asleep(person) and (not store.one("SELECT 1 FROM push WHERE person = ?", person) or bool(store.get_state(person).get("tgring")))

    def catch_up(self, person):
        """Close the messages of requests that ran out of time, and send the ones that never got their message, a few at a time."""
        if not self.chat(person):
            return
        shown = {row["event"] for row in store.every("SELECT event FROM telegram_asks WHERE person = ?", person)}
        for event in [ledger.get(person, event_id) for event_id in shown]:
            if event["state"] == "proposed" and expired(event):
                self.settle(person, event["id"], "This one ran out of time.")
        missing = [event for event in ledger.list(person, state="proposed")["events"] if event["id"] not in shown and ledger.ready(event) and not expired(event)]
        for event in sorted(missing, key=lambda event: event["expires_at"] or "9")[:AT_ONCE]:
            self.ask(person, event)

    def settle(self, person, event_id, line, undo=False, final=True):
        """Write what became of a request under its message, wherever it was decided."""
        ask, chat = store.one("SELECT * FROM telegram_asks WHERE person = ? AND event = ?", person, event_id), self.chat(person)
        if not ask or not chat:
            return
        keys = [[{"text": "Call it back", "callback_data": f"jh:{event_id}:u"}]] if undo else []
        self.quietly("editMessageText", chat_id=chat, message_id=ask["message"], text=f"{ask['text']}\n\n<b>{html.escape(line)}</b>",
                     parse_mode="HTML", link_preview_options={"is_disabled": True}, reply_markup={"inline_keyboard": keys})
        if final:
            store.run("DELETE FROM telegram_asks WHERE person = ? AND event = ?", person, event_id)

    def refresh(self, person, event_id):
        """Send the current version of a request, or say and return what became of it."""
        try:
            event = ledger.get(person, event_id)
        except LookupError:
            return "I don't have that one any more."
        if event["state"] == "proposed" and not expired(event):
            return self.ask(person, event, again=True)
        became = {"proposed": "This one ran out of time.", "approved": "You said yes to this one.", "done": "This one is done.",
                  "rejected": "You skipped this one.", "expired": "I took this one back."}[event["state"]]
        self.settle(person, event_id, became)
        return became

    def quietly(self, method, **fields):
        try:
            self.call(method, **fields)
        except TelegramError as error:  # the message was deleted, or already says this
            print(f"telegram: {error}", flush=True)


def cut(text):
    return text if len(text) <= LONGEST_ASK else f"{text[:LONGEST_ASK]}..."


def expired(event):
    return event["expires_at"] and event["expires_at"] < datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def clock(moment=None):
    return (moment or datetime.now(IST)).strftime("%H:%M")


def verb(event):
    return "Apply" if event["kind"] == "apply" else "Send"


def title(event):
    """What a request is, in one line."""
    card = event["card"]
    who, job = card.get("who") or card.get("to") or "", card.get("job") or {}
    if event["kind"] == "apply":
        return f"Apply: {job.get('title') or event['summary'] or 'a job'}" + (f", {job['company']}" if job.get("company") else "")
    return f"{NAMES.get(event['kind'], 'Message')}" + (f" to {who}" if who else "")


def describe(event):
    """(message, whether all of it is shown). The reason first, then the exact words."""
    card, body, head = event["card"], event["body"] or "", title(event)
    if event["kind"] == "apply":
        try:
            fields = json.loads(body)["fields"]
        except (ValueError, KeyError, TypeError):
            fields = []
        lines = "\n".join(f"{field['q']}: {field.get('a') or 'needs your answer'}" for field in fields)
        lines += "\n\nThe resume is in the app." if fields else "The form isn't filled in yet."
        whole = False  # nobody says yes to a resume they have not seen
    else:
        lines, whole = body or "There are no words yet.", bool(body)
        if card.get("subject"):
            lines = f"Subject: {card['subject']}\n\n{lines}"
        if card.get("attachments"):
            lines += f"\n\nAttached: {', '.join(str(path).rsplit('/', 1)[-1] for path in card['attachments'])}"
    if len(lines) > LONGEST_ASK:
        lines, whole = lines[:LONGEST_ASK].rsplit(" ", 1)[0] + "...", False
    reason = event["reason"] or (event["summary"] if event["kind"] != "apply" else "") or ""
    return f"<b>{html.escape(head)}</b>\n{html.escape(reason)}\n\n<blockquote>{html.escape(lines)}</blockquote>", whole


# ---------------------------------------------------------------- the bots' side

class ForBots(BaseHTTPRequestHandler):
    """Telegram's Bot API as one person's bot may use it: their own chat, their own messages."""
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        found = re.fullmatch(r"/bot([\w:-]+)/(\w+)", self.path)
        link = found and store.one("SELECT * FROM telegram_links WHERE token = ?", found[1])
        if not link:
            return self.reply(401, {"ok": False, "error_code": 401, "description": "Unauthorized"})
        method, kind = found[2], self.headers.get("Content-Type") or "application/json"
        if method == "getUpdates":
            return self.reply(200, {"ok": True, "result": self.updates(link["person"], json.loads(body or b"{}"))})
        if method in ("deleteWebhook", "setMyCommands"):
            return self.reply(200, {"ok": True, "result": True})
        try:
            fields, body, kind = understood(body, kind)
            problem = not_allowed(link, method, fields)
        except ValueError as error:
            problem = str(error)
        if problem:
            return self.reply(403, {"ok": False, "error_code": 403, "description": f"Forbidden: {problem}"})
        if isinstance(fields.get("rich_message"), dict) and isinstance(fields["rich_message"].get("markdown"), str):
            fields["rich_message"]["markdown"] = DOLLAR.sub(lambda found: found[1] or "\\$", fields["rich_message"]["markdown"])
        if kind == "application/json" and method.startswith("send") and not self.server.rings(link["person"]):
            fields["disable_notification"] = True
            body = json.dumps(fields).encode()
        if kind == "application/json" and method in ("sendMessage", "sendRichMessage", "editMessageText"):
            body = json.dumps(open_in_app(fields, self.server.url, link["person"])).encode()
        status, answer = raw(self.server.token, method, body, kind)
        self.reply(status, answer)

    def do_GET(self):
        """GET /file/bot<token>/<path>: a file someone sent the bot."""
        found = re.fullmatch(r"/file/bot([\w:-]+)/([\w./-]+)", self.path)
        if not found or ".." in found[2] or not store.one("SELECT 1 FROM telegram_links WHERE token = ?", found[1]):
            return self.do_POST() if self.path.startswith("/bot") else self.reply(404, {"ok": False})
        try:
            with urllib.request.urlopen(f"{API}/file/bot{self.server.token}/{found[2]}", timeout=120) as answer:
                self.reply(200, answer.read(), "application/octet-stream")
        except urllib.error.HTTPError as error:
            self.reply(error.code, {"ok": False})

    def updates(self, person, asked):
        """Long polling, like Telegram's: an update is forgotten once the bot asks for the ones after it."""
        offset, until = int(asked.get("offset") or 0), time.time() + min(50, int(asked.get("timeout") or 0))
        store.run("DELETE FROM telegram_updates WHERE person = ? AND id < ?", person, offset)
        while True:
            rows = store.every("SELECT body FROM telegram_updates WHERE person = ? AND id >= ? ORDER BY id LIMIT 100", person, offset)
            left = until - time.time()
            if rows or left <= 0:
                return [json.loads(row["body"]) for row in rows]
            with ARRIVED:
                ARRIVED.wait(min(left, 5))

    def reply(self, status, answer, kind="application/json"):
        data = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def open_in_app(fields, url, person):
    """The bot links to the app's pages the way the app does, [words](#/approve/80), and Telegram can't open that. The link gets its whole
    address, and under the message comes a button for it: a button opens the app inside Telegram, where they are signed in already."""
    rich = fields.get("rich_message")
    holder, key = (rich, "markdown") if isinstance(rich, dict) else (fields, "text")
    text = holder.get(key)
    pages = dict((page, words) for words, page in reversed(APP_LINK.findall(text))) if isinstance(text, str) else {}
    if not pages:
        return fields
    holder[key] = APP_LINK.sub(lambda link: f"[{link[1]}]({url}/tg/{link[2]})", text)
    keys = fields.get("reply_markup")
    keys = json.loads(keys) if isinstance(keys, str) else keys or {}
    if set(keys) <= {"inline_keyboard"}:
        rows = [[{"text": button_name(page, words, person), "web_app": {"url": f"{url}/tg/{page}"}}] for page, words in reversed(pages.items())]
        fields["reply_markup"] = {"inline_keyboard": [*keys.get("inline_keyboard", []), *rows[:6]]}
    return fields


def button_name(page, words, person):
    """A request is named by what it is: the bot's words are often only "approve here"."""
    number = re.fullmatch(r"approve/(\d+)", page)
    try:
        name = title(ledger.get(person, int(number[1]))) if number else words.replace("\\", "").strip("*_ ")
    except LookupError:
        name = words
    return f"Open: {name}"[:60]


def understood(body, kind):
    """(fields, body, content type) of a call. The body is written anew from the fields that were read, so what Telegram reads
    is what was checked: the same bytes can mean two things to two readers."""
    sort = kind.split(";")[0].strip().lower()
    if sort == "application/json":
        fields = json.loads(body or b"{}", object_pairs_hook=each_once)
        if not isinstance(fields, dict):
            raise ValueError("a call is a JSON object")
        return fields, json.dumps(fields).encode(), "application/json"
    if sort == "application/x-www-form-urlencoded":
        fields = each_once(parse_qsl(body.decode(), keep_blank_values=True))
        return fields, urlencode(fields).encode(), sort
    boundary = re.search(r'boundary="?([^";,\s]+)', kind)
    if sort != "multipart/form-data" or not boundary:
        raise ValueError("this kind of body is not understood")
    parts = []
    for part in (b"\r\n" + body).split(b"\r\n--" + boundary[1].encode())[1:-1]:
        head, _, content = part.partition(b"\r\n\r\n")
        name = PART_NAME.search(head.decode())
        if not name:
            raise ValueError("a part of the form has no name")
        type_ = re.search(r"content-type: *([\w.+/-]+)", head.decode(), re.IGNORECASE)
        parts.append((name[1], name[2], type_ and type_[1], content))
    fields = each_once((name, "a file" if file is not None else content.decode()) for name, file, _, content in parts)
    line, out = secrets.token_hex(16), b""
    for name, file, type_, content in parts:
        out += f'--{line}\r\nContent-Disposition: form-data; name="{name}"'.encode() + (f'; filename="{file}"'.encode() if file is not None else b"")
        out += (f"\r\nContent-Type: {type_}".encode() if type_ else b"") + b"\r\n\r\n" + content + b"\r\n"
    return fields, out + f"--{line}--\r\n".encode(), f"multipart/form-data; boundary={line}"


def each_once(pairs):
    pairs = [*pairs]
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("a field is given twice")
    return fields


def named(value, names):
    """Every value under one of these names, however deep: a reply can point into another chat from inside its options, which
    a form carries as JSON text."""
    if isinstance(value, str) and value.lstrip()[:1] in ("{", "["):
        try:
            value = json.loads(value)
        except ValueError:
            return
    if isinstance(value, dict):
        for name, inner in value.items():
            if name in names:
                yield inner
            yield from named(inner, names)
    elif isinstance(value, list):
        for inner in value:
            yield from named(inner, names)


def not_allowed(link, method, fields):
    """Why this person's bot may not make this call, or None."""
    if method in WITHOUT_CHAT:
        return None
    if method not in IN_THEIR_CHAT:
        return f"a bot here can't use {method}"
    chats = [*named(fields, ("chat_id", "from_chat_id"))]
    messages = [value for value in named(fields, ("message_id",)) if value] if method.startswith(("edit", "delete")) else []
    if not link["chat"] or not chats or any(str(chat).lstrip("@") != str(link["chat"]) for chat in chats):
        return "this bot writes only to its own person"
    if any(store.one("SELECT 1 FROM telegram_asks WHERE person = ? AND message = ?", link["person"], int(message)) for message in messages):
        return "this message shows a request for the person's yes; only the approval service changes it"
    return None


def serve_bots(token, port, url, rings=lambda person: True):
    server = ThreadingHTTPServer(("127.0.0.1", port), ForBots)
    server.token, server.url, server.rings, server.daemon_threads = token, url, rings, True
    threading.Thread(target=server.serve_forever, daemon=True, name="telegram for bots").start()
    return server
