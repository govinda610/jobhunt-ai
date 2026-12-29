"""python3 -m kabootar serve: the service. The other commands are for whoever looks after the server.

    serve                                      run it
    person ID NAME UNIX_USER [--owner] [--ready]   add someone whose account exists already
    link ID                                    a link that gives this person a way to sign in (also: a lost password)
    expect ID GMAIL_ADDRESS                    let this person in with that Google account, without a link
    invite [NAME]                              a link for someone new
    made ID [PROBLEM]                          deploy/person.sh: their account is ready, or why not
    adopt ID JH_DB                             bring in the approvals ledger from the bot's own jh.db
    audit ID LOG CLIENT                        watch this browser action log for steps nobody approved
    telegram TOKEN_FILE | telegram-chat ID CHAT    the Telegram bot; who someone is there
    people

Environment: KABOOTAR_HOME, KABOOTAR_URL, KABOOTAR_PORT (8790), KABOOTAR_TELEGRAM_PORT (8791), KABOOTAR_GATE (the socket)."""

import json
import os
import re
import sys
import threading
import time
from pathlib import Path

from kabootar import ledger, store, telegram, web
from kabootar.gate import Gate
from kabootar.hub import Hub

URL = os.environ.get("KABOOTAR_URL", "http://127.0.0.1:8790")
GATE = os.environ.get("KABOOTAR_GATE", "/run/kabootar/gate.sock")


def telegram_token():
    path = store.HOME / "telegram.env"
    found = re.search(r"^TELEGRAM_BOT_TOKEN=(\S+)", path.read_text(), re.MULTILINE) if path.exists() else None
    return found and found[1]


def run():
    hub = Hub(URL)
    token = telegram_token()
    if token:
        hub.telegram = telegram.Telegram(hub, token, URL)
        telegram.serve_bots(token, int(os.environ.get("KABOOTAR_TELEGRAM_PORT", "8791")), hub.url, hub.telegram.rings)
        threading.Thread(target=hub.telegram.run, daemon=True, name="telegram").start()
    threading.Thread(target=Gate(GATE, hub.act).serve_forever, daemon=True, name="gate").start()
    threading.Thread(target=hub.release, daemon=True, name="release").start()
    threading.Thread(target=hub.watch, daemon=True, name="audit").start()
    threading.Thread(target=hub.chase, daemon=True, name="late").start()
    web.serve(hub, int(os.environ.get("KABOOTAR_PORT", "8790")), os.environ.get("KABOOTAR_ADDRESS", "127.0.0.1"))
    print(f"kabootar: {URL}, telegram {'on' if token else 'off'}", flush=True)
    while True:
        time.sleep(3600)
        store.run("DELETE FROM codes WHERE expires_at < ?", time.time())


def main(command="help", *given):
    os.umask(0o077)
    if command == "help":
        return print(__doc__)
    store.prepare()
    flags, args = [word for word in given if word.startswith("--")], [word for word in given if not word.startswith("--")]
    if command == "serve":
        run()
    elif command == "person":
        store.add_person(*args, owner="--owner" in flags, state="ready" if "--ready" in flags else "setup")
    elif command == "link":
        print(Hub(URL).invite(args[0], days=2))
    elif command == "invite":
        print(Hub(URL).invite(name=" ".join(args)))
    elif command == "made":
        store.set_person(args[0], **({"problem": args[1]} if len(args) > 1 else {"state": "setup", "problem": None}))
    elif command == "adopt":
        print(ledger.adopt(*args), "requests brought in")
    elif command == "audit":
        store.put_meta(f"audit:{args[0]}", json.dumps({"action_log": args[1], "client": args[2]}))
    elif command == "expect":
        if not store.person(args[0]) or not args[1].lower().endswith("@gmail.com"):
            sys.exit("expect ID GMAIL_ADDRESS: someone who is here, and an address ending in @gmail.com")
        store.put_meta(f"expect:{args[1].lower()}", args[0])
    elif command == "telegram":
        (store.HOME / "telegram.env").write_text(Path(args[0]).read_text())
    elif command == "telegram-chat":
        Hub(URL).telegram_link(args[0])
        store.run("UPDATE telegram_links SET chat = ? WHERE person = ?", int(args[1]), args[0])
        store.run("INSERT OR REPLACE INTO logins (kind, subject, person, label, created_at) VALUES ('telegram', ?, ?, 'Telegram', ?)", args[1], args[0], time.time())
        print(store.one("SELECT token FROM telegram_links WHERE person = ?", args[0])["token"])
    elif command == "people":
        for person in store.people():
            print(person["id"], person["name"], person["unix_user"], person["state"], person["problem"] or "", sep="\t")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(*sys.argv[1:])
