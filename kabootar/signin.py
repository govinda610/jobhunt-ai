"""Who someone is: passwords, Google, Telegram, and the session after that. A person is only ever found through a login
that was tied to them (with Google, its own account id is what counts, not the address)."""

import hashlib
import hmac
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from kabootar import store

SESSION_DAYS = 60
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024}
TRIES, TRIES_WINDOW = 8, 15 * 60
SHORTEST_PASSWORD = 10
GOOGLE_AUTH, GOOGLE_TOKEN = "https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token"
WHO = "openid email profile"
MAIL_AND_CALENDAR = {  # what each permission is for, in the words the app uses when one is missing
    "https://www.googleapis.com/auth/gmail.modify": "read recruiter emails and send the replies you approve",
    "https://www.googleapis.com/auth/calendar.events": "see and add interviews",
    "https://www.googleapis.com/auth/drive.readonly": "find your old resumes",
    "https://www.googleapis.com/auth/drive.file": "keep a backup of your data",
    "https://www.googleapis.com/auth/contacts.readonly": "know who you know",
}


class SignInError(Exception):
    """Shown to the person as it is."""


def digest(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


class Codes:
    """Links and codes that work once and for a while."""

    def put(self, code, kind, data, seconds):
        code = code or secrets.token_urlsafe(24)
        store.run("INSERT OR REPLACE INTO codes VALUES (?, ?, ?, ?)", digest(code), kind, json.dumps(data), time.time() + seconds)
        return code

    def look(self, code, kinds):
        row = store.one("SELECT * FROM codes WHERE code_hash = ? AND expires_at > ?", digest(code or ""), time.time())
        return (row["kind"], json.loads(row["data"])) if row and row["kind"] in kinds else None

    def take(self, code, kinds):
        found = self.look(code, kinds)
        used = found and store.run("DELETE FROM codes WHERE code_hash = ?", digest(code))
        return found if used else None


# ---------------------------------------------------------------- passwords

def hash_password(password):
    salt = os.urandom(16)
    return f"{salt.hex()}${hashlib.scrypt(password.encode(), salt=salt, **SCRYPT).hex()}"


def same_password(password, stored):
    salt, wanted = stored.split("$")
    return hmac.compare_digest(hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **SCRYPT).hex(), wanted)


NOBODY = hash_password(secrets.token_hex(16))  # an unknown email takes as long as a wrong password


def check_new_password(email, password):
    if "@" not in email or len(email) > 200 or " " in email:
        raise SignInError("That doesn't look like an email address.")
    if len(password) < SHORTEST_PASSWORD:
        raise SignInError(f"Use at least {SHORTEST_PASSWORD} characters. A short sentence works well.")
    if len(password) > 200 or len(set(password)) < 5 or (len(email.split("@")[0]) > 3 and email.split("@")[0].lower() in password.lower()):
        raise SignInError("That password is too easy to guess. Try a short sentence.")


def set_password(person, email, password):
    email = email.strip().lower()
    check_new_password(email, password)
    taken = store.one("SELECT person FROM logins WHERE kind = 'password' AND subject = ?", email)
    if taken and taken["person"] != person:
        raise SignInError("Someone already signs in with that email.")
    with store.open_db() as conn:
        conn.execute("DELETE FROM logins WHERE kind = 'password' AND person = ?", (person,))
        conn.execute("INSERT INTO logins (kind, subject, person, secret, label, created_at) VALUES ('password', ?, ?, ?, ?, ?)",
                     (email, person, hash_password(password), email, time.time()))


def with_password(email, password, address):
    email = email.strip().lower()
    slow_down(f"mail:{email}", TRIES)
    slow_down(f"from:{address}", TRIES * 4)
    row = store.one("SELECT * FROM logins WHERE kind = 'password' AND subject = ?", email)
    fine = same_password(password[:200], row["secret"] if row else NOBODY)
    if not row or not fine:
        for who in (f"mail:{email}", f"from:{address}"):
            store.run("INSERT INTO tries VALUES (?, ?)", who, time.time())
        raise SignInError("That email and password don't match.")
    store.run("DELETE FROM tries WHERE who = ?", f"mail:{email}")
    return row["person"]


def confirm(person, password, address):
    """Whoever changes the way in proves the old one first: a phone left open on a table is not proof."""
    row = store.one("SELECT subject FROM logins WHERE kind = 'password' AND person = ?", person)
    if row:
        with_password(row["subject"], password, address)


def slow_down(who, most):
    store.run("DELETE FROM tries WHERE at < ?", time.time() - TRIES_WINDOW)
    if store.one("SELECT COUNT(*) FROM tries WHERE who = ?", who)[0] >= most:
        raise SignInError("Too many tries. Wait 15 minutes, or sign in with Google or Telegram.")


# ---------------------------------------------------------------- sessions

def begin_session(person, device):
    token = secrets.token_urlsafe(32)
    now = time.time()
    store.run("INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?)", digest(token), person, secrets.token_urlsafe(24), device[:80], now, now)
    return token


def session(token):
    row = store.one("SELECT * FROM sessions WHERE token_hash = ?", digest(token or ""))
    if row is None or time.time() - row["seen_at"] > SESSION_DAYS * 86400:
        return None
    if time.time() - row["seen_at"] > 3600:
        store.run("UPDATE sessions SET seen_at = ? WHERE token_hash = ?", time.time(), row["token_hash"])
    return row


def end_session(token):
    store.run("DELETE FROM sessions WHERE token_hash = ?", digest(token or ""))


def end_sessions(person, but=""):
    """Sign this person out everywhere, except where they are now."""
    store.run("DELETE FROM sessions WHERE person = ? AND token_hash != ?", person, digest(but or ""))
    return {}


# ---------------------------------------------------------------- Google

def google_client():
    """{"client_id", "client_secret"} of the Google project's web client, or None while there is none."""
    path = store.HOME / "google.json"
    if not path.exists():
        return None
    found = json.loads(path.read_text())
    return found.get("web", found)


def google_url(state, back_to, more=False):
    asked = {"client_id": google_client()["client_id"], "redirect_uri": back_to, "response_type": "code", "state": state,
             "scope": " ".join([WHO, *MAIL_AND_CALENDAR]) if more else WHO}
    if more:  # a lasting permission; "consent" makes Google hand out a new one also when there was one before
        asked |= {"access_type": "offline", "prompt": "consent"}
    return f"{GOOGLE_AUTH}?{urllib.parse.urlencode(asked)}"


def google_answer(code, back_to):
    """Google's answer to the code: {"sub", "email", "name", "refresh_token", "missing"}. It comes straight from Google over
    TLS, so the identity inside needs no signature check (OpenID Connect Core 3.1.3.7)."""
    client = google_client()
    form = urllib.parse.urlencode({"code": code, "client_id": client["client_id"], "client_secret": client["client_secret"],
                                   "redirect_uri": back_to, "grant_type": "authorization_code"}).encode()
    try:
        with urllib.request.urlopen(GOOGLE_TOKEN, form, timeout=20) as answer:
            tokens = json.load(answer)
    except (urllib.error.URLError, ValueError) as error:
        raise SignInError("Google didn't finish the sign-in. Try once more.") from error
    who = read_claims(tokens["id_token"])
    if who.get("aud") != client["client_id"] or who.get("iss") not in ("https://accounts.google.com", "accounts.google.com") or who.get("exp", 0) < time.time():
        raise SignInError("Google's answer didn't check out. Try once more.")
    allowed = tokens.get("scope", "").split()
    return {"sub": who["sub"], "email": who.get("email", ""), "sure": who.get("email_verified") is True, "name": who.get("name", ""), "refresh_token": tokens.get("refresh_token"),
            "missing": [use for scope, use in MAIL_AND_CALENDAR.items() if scope not in allowed]}


def read_claims(id_token):
    import base64
    middle = id_token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(middle + "=" * (-len(middle) % 4)))


def add_login(person, kind, subject, label):
    taken = store.one("SELECT person FROM logins WHERE kind = ? AND subject = ?", kind, subject)
    if taken and taken["person"] != person:
        raise SignInError("That account already belongs to someone else here.")
    store.run("INSERT OR REPLACE INTO logins (kind, subject, person, label, created_at) VALUES (?, ?, ?, ?, ?)", kind, subject, person, label, time.time())


def person_of_google(who):
    """By Google's own account id. The first time also by the address the server's owner expects that person to come with,
    when it is a Gmail address: only Google hands those out, so nobody else can hold it."""
    person = person_of("google", who["sub"])
    email = who["email"].lower()
    if person is None and who.get("sure") and email.endswith("@gmail.com"):
        person = store.get_meta(f"expect:{email}")
        if person:
            add_login(person, "google", who["sub"], email)
            store.run("DELETE FROM meta WHERE key = ?", f"expect:{email}")
    return person


def person_of(kind, subject):
    row = store.one("SELECT person FROM logins WHERE kind = ? AND subject = ?", kind, subject)
    return row and row["person"]
