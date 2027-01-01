"""The person's mail, read only, for the two things that can't wait for someone to look: `jh code SITE` gives the code or sign-in
link a site just sent, and `jh mail --wake` records the plain mails about applications ("we got it", "it was viewed", jh/mailstatus.py) and
wakes the bot for the others about work: interviews, tests, answers, recruiters."""

import json
import re
import time
from datetime import datetime, timezone

from jh import answers, mailalerts, mailcodes, mailstatus, referral, safe
from jh.cmd_scan import send_wake
from jh.shared import UsageError, open_db, require_workspace
from jh.timeutil import iso, utc_now

plain = mailcodes.plain
POLL_SECONDS = 6

ABOUT_WORK = re.compile(r"interview|\bappl(?:y|ying) (?:to|at|for|with)\b|for applying|your (?:\S+ ){0,6}application|application (?:for|to|submitted|received|status)|next steps?\b|assessment|coding (?:test|challenge)|shortlist|offer letter|recruit(?:er|ing|ment)|"
                        r"(?:job|career|exciting|new) opportunit|open to new roles|notice period|your availability|sent you a message|new message from", re.IGNORECASE)
BULK = ("substack.com", "alphasignal.ai", "luma-mail.com", "instagram.com", "hirist.com", "monsterindia.com", "foundit.in", "glassdoor.com", "match.indeed.com")
READ_KEPT = 400


def cmd_code(args):
    if safe.on():  # their mail is not open to this account: the safe looks for the code
        return safe.call("code", {"site": args.site, "minutes": args.minutes, "wait": args.wait}, args.wait + 60)
    return find_code(args.site, args.minutes, args.wait, mailalerts.gws_json)


def find_code(site, minutes, wait, gws):
    """The newest code or link `site` mailed. `gws(...)` reads Gmail (jh/mailalerts.py, gws_json)."""
    host = mailcodes.host_of(site)
    domains = mailcodes.senders(host)
    not_before, until = (time.time() - minutes * 60) * 1000, time.monotonic() + wait
    query = f"newer_than:1d in:anywhere ({' OR '.join(f'from:{domain}' for domain in domains)})"
    while True:
        for item in gws("messages", "list", params={"userId": "me", "q": query, "maxResults": 5}).get("messages", []):
            mail = mailcodes.read(gws("messages", "get", params={"userId": "me", "id": item["id"], "format": "full"}))
            if mail["at"] >= not_before and mailcodes.signed_by(mail, domains) and not mailcodes.NEVER.search(mail["subject"]):
                found = {"code": mailcodes.code_in(mail), "link": mailcodes.link_in(mail, (*domains, mailcodes.own_domain(host)))}
                if found["code"] or found["link"]:
                    return {"site": host, **found, "from": mail["from"], "subject": mail["subject"], "seconds_ago": round(time.time() - mail["at"] / 1000)}
        if time.monotonic() >= until:
            raise UsageError(f"no code or sign-in link from {', '.join(domains)} in the last {minutes} minutes. Did the page say it sent one, and to which address? It may have gone to their phone")
        time.sleep(POLL_SECONDS)


def read(message_id):
    data = mailalerts.gws_json("messages", "get", params={"userId": "me", "id": message_id, "format": "full"})
    return mailcodes.read({"id": message_id, **data})


def source(message_id):
    """What is kept with something a mail says: the card of its event."""
    mail = read(message_id)
    return {"from": "mail", "at": iso(datetime.fromtimestamp(mail["at"] / 1000, timezone.utc)), "mail": {key: mail[key] for key in ("id", "thread", "subject", "from")}}


def cmd_mail(args):
    home = require_workspace(args)
    alerts = " OR ".join(f"from:{sender}" for sender in (*mailalerts.BOARD_BY_SENDER, *BULK))
    boards = " OR ".join(f"from:{board}" for board in mailstatus.BOARDS)  # what a board says about an application comes from the address of its job alerts
    people = " OR ".join(f"from:{sender}" for sender in answers.LINKEDIN)  # Gmail files some of them under promotions
    listed = dict.fromkeys(found for query in (f"in:inbox -from:me -category:promotions -({alerts})", f"({boards}) subject:application", people)
                           for found in mailalerts.list_message_ids(f"newer_than:{args.days}d {query}"))
    with open_db(home) as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = 'mail_read'").fetchone()
    known = json.loads(row["value"])["ids"] if row else []
    mails = [read(message_id) for message_id in listed if args.again or message_id not in known]
    recorded, about_work, wrote = [], [], []
    with open_db(home) as conn:
        requests = referral.requests_of(conn) if mails else []
        for mail in reversed(mails):  # the oldest first: sent, then viewed
            at = iso(datetime.fromtimestamp(mail["at"] / 1000, timezone.utc))
            person = answers.who_wrote(conn, mail, requests, at)
            if person:
                answers.record(conn, mail, person, at)
                wrote.append({**person, "mail": mail["id"], "about_work": bool(ABOUT_WORK.search(mail["text"]) or re.search(r"\b(hiring|role|referral|resume|cv|opening)\b", mail["text"], re.IGNORECASE))})
                continue
            news = mailstatus.record_plain(conn, mail)
            if news:
                recorded.append(news)
            elif news is None and (ABOUT_WORK.search(mail["subject"]) or re.search(r"\binterview|recruiter\b", mail["snippet"], re.IGNORECASE)):
                about_work.insert(0, {key: mail[key] for key in ("id", "from", "subject", "snippet")})
    if about_work and args.wake:
        send_wake(f"{len(about_work)} new mails look like they are about work (inbox skill). Ids: {', '.join(mail['id'] for mail in about_work[:15])}")
    for_work = [one for one in wrote if one["asked"] or one["hires"] or one["about_work"]]  # a friend's chat is none of the bot's business
    if for_work and args.wake:
        send_wake(answers.note(for_work[-10:]))
    with open_db(home) as conn:  # after the wake: a wake that failed is tried again
        ids = [*dict.fromkeys([*(mail["id"] for mail in mails), *known])][:READ_KEPT]
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('mail_read', ?)", (json.dumps({"at": iso(utc_now()), "ids": ids}),))
    return {"read": len(mails), "recorded": recorded, "wrote": [{"mail": one["mail"], "contact": one["contact"], "name": one["name"], "to_request": one["asked"] and one["asked"]["id"], "about_work": one["about_work"]} for one in wrote], "about_work": about_work}


def register(commands, common):
    code = commands.add_parser("code", parents=[common], help="the code or sign-in link a site just sent to the person's email, for a sign-in you started")
    code.add_argument("site", metavar="SITE", help="the site's address or name: indeed.com, nvidia.wd5.myworkdayjobs.com, linkedin")
    code.add_argument("--minutes", type=int, default=10, metavar="N", help="only mail this new (default 10)")
    code.add_argument("--wait", type=int, default=120, metavar="SECONDS", help="how long to wait for it to come (default 120)")
    code.set_defaults(handler=cmd_code)
    mail = commands.add_parser("mail", parents=[common], help="new mail about applications, interviews and from recruiters; each mail is looked at once")
    mail.add_argument("--days", type=int, default=2, metavar="N", help="how far back to look (default 2)")
    mail.add_argument("--again", action="store_true", help="also the ones looked at before: to fill the applications from the last weeks (--days 45 --again)")
    mail.add_argument("--wake", action="store_true", help="wake the bot when there is any it has to read itself")
    mail.set_defaults(handler=cmd_mail)
