"""The person's mail, read only, for the two things that can't wait for someone to look: `jh code SITE` gives the code or sign-in
link a site just sent, and `jh mail --wake` records the plain mails about applications ("we got it", "it was viewed", jh/mailstatus.py) and
wakes the bot for the others about work: interviews, tests, answers, recruiters."""

import html
import json
import re
import time
from datetime import datetime, timezone
from email.utils import parseaddr
from urllib.parse import urlsplit

from jh import mailalerts, mailstatus
from jh.cmd_scan import send_wake
from jh.shared import UsageError, open_db, require_workspace
from jh.timeutil import iso, utc_now

# Who really sends a site's codes, when it is not the site's own domain
SENDERS = {"linkedin.com": ("linkedin.com",), "glassdoor.com": ("glassdoor.com", "indeed.com"), "glassdoor.co.in": ("glassdoor.com", "indeed.com"), "wellfound.com": ("wellfound.com", "angel.co"),
           "myworkdayjobs.com": ("myworkday.com", "workday.com"), "myworkdaysite.com": ("myworkday.com", "workday.com"), "greenhouse.io": ("greenhouse.io", "greenhouse-mail.io")}
CODE = r"((?=[A-Z0-9]*\d)[A-Z0-9]{4,8})"
CODES = (re.compile(rf"(?:code|otp|passcode|pin)\b[^\n]{{0,120}}?(?<![\w#/]){CODE}(?!\w)", re.IGNORECASE), re.compile(rf"(?<![\w#/]){CODE}(?!\w)[^.\n]{{0,40}}?\b(?:code|otp|passcode)\b", re.IGNORECASE))
SIGN_IN_LINK = re.compile(r"verif|confirm|sign-?in|log-?in|magic|activat|auth", re.IGNORECASE)
NEVER = re.compile(r"reset your password|password reset|forgot|change your (?:password|email)", re.IGNORECASE)  # nobody asked for these to be followed
POLL_SECONDS = 6

ABOUT_WORK = re.compile(r"interview|\bappl(?:y|ying) (?:to|at|for|with)\b|for applying|your (?:\S+ ){0,6}application|application (?:for|to|submitted|received|status)|next steps?\b|assessment|coding (?:test|challenge)|shortlist|offer letter|recruit(?:er|ing|ment)|"
                        r"(?:job|career|exciting|new) opportunit|open to new roles|notice period|your availability|sent you a message|new message from", re.IGNORECASE)
BULK = ("substack.com", "alphasignal.ai", "luma-mail.com", "instagram.com", "hirist.com", "monsterindia.com", "foundit.in", "glassdoor.com", "match.indeed.com")
READ_KEPT = 400


def cmd_code(args):
    host = urlsplit(args.site if "//" in args.site else f"//{args.site}").hostname or ""
    host = host if "." in host else f"{host}.com"
    domains = next((senders for site, senders in SENDERS.items() if under(host, site)), (own_domain(host),))
    not_before, until = (time.time() - args.minutes * 60) * 1000, time.monotonic() + args.wait
    query = f"newer_than:1d in:anywhere ({' OR '.join(f'from:{domain}' for domain in domains)})"
    while True:
        for item in mailalerts.gws_json("messages", "list", params={"userId": "me", "q": query, "maxResults": 5}).get("messages", []):
            mail = read(item["id"])
            if mail["at"] >= not_before and signed_by(mail, domains) and not NEVER.search(mail["subject"]):
                found = {"code": code_in(mail), "link": link_in(mail, (*domains, own_domain(host)))}
                if found["code"] or found["link"]:
                    return {"site": host, **found, "from": mail["from"], "subject": mail["subject"], "seconds_ago": round(time.time() - mail["at"] / 1000)}
        if time.monotonic() >= until:
            raise UsageError(f"no code or sign-in link from {', '.join(domains)} in the last {args.minutes} minutes. Did the page say it sent one, and to which address? It may have gone to their phone")
        time.sleep(POLL_SECONDS)


def own_domain(host):
    """in.indeed.com -> indeed.com, careers.acme.co.in -> acme.co.in"""
    labels = host.lower().split(".")
    return ".".join(labels[-3:] if len(labels) > 2 and len(labels[-1]) == 2 and len(labels[-2]) <= 3 else labels[-2:])


def under(host, domain):
    return host == domain or host.endswith(f".{domain}")


def read(message_id):
    data = mailalerts.gws_json("messages", "get", params={"userId": "me", "id": message_id, "format": "full"})
    headers = {}
    for header in data["payload"].get("headers", []):
        headers.setdefault(header["name"].lower(), header["value"])  # the first is Gmail's own; a sender can add more below it
    page = mailalerts.html_part(data["payload"]) or ""
    name, address = parseaddr(headers.get("from", ""))
    return {"id": message_id, "thread": data.get("threadId") or message_id, "at": int(data.get("internalDate") or 0), "name": name, "from": address.lower(), "subject": headers.get("subject", ""),
            "checked": headers.get("authentication-results", ""), "html": page, "text": plain(page) or html.unescape(data.get("snippet", "")), "snippet": html.unescape(data.get("snippet", ""))}


def plain(page):
    page = re.sub(r"(?is)<(style|script|head)\b.*?</\1>", " ", page)
    return re.sub(r"[ \t͏­‌ ]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page))).strip()


def signed_by(mail, domains):
    """Whether the mail comes from one of these domains and carries that domain's signature: a From line alone proves nothing."""
    sender = mail["from"].rsplit("@", 1)[-1]
    signers = re.findall(r"dkim=pass[^;]*?header\.[id]=@?([\w.-]+)", mail["checked"])
    return any(under(sender, domain) and any(under(signer.lower(), domain) for signer in signers) for domain in domains)


def code_in(mail):
    for text in (mail["subject"], mail["text"]):
        found = [match[1] for pattern in CODES for match in pattern.finditer(text) if not re.fullmatch(r"(?:19|20)\d\d", match[1])]
        if found:
            return max(found, key=len)  # "20264 is your code" next to a shorter number
    return None


def link_in(mail, domains):
    """The link that confirms the address or signs in: on the site itself, over https."""
    for address, label in re.findall(r'(?is)<a\b[^>]*?href="(https://[^"]+)"[^>]*>(.*?)</a>', mail["html"]):
        address = html.unescape(address)
        host = urlsplit(address).hostname or ""
        if any(under(host, domain) for domain in domains) and (SIGN_IN_LINK.search(plain(label)) or SIGN_IN_LINK.search(urlsplit(address).path)):
            return address
    return None


def source(message_id):
    """What is kept with something a mail says: the card of its event."""
    mail = read(message_id)
    return {"from": "mail", "at": iso(datetime.fromtimestamp(mail["at"] / 1000, timezone.utc)), "mail": {key: mail[key] for key in ("id", "thread", "subject", "from")}}


def cmd_mail(args):
    home = require_workspace(args)
    alerts = " OR ".join(f"from:{sender}" for sender in (*mailalerts.BOARD_BY_SENDER, *BULK))
    boards = " OR ".join(f"from:{board}" for board in mailstatus.BOARDS)  # what a board says about an application comes from the address of its job alerts
    listed = dict.fromkeys(found for query in (f"in:inbox -from:me -category:promotions -({alerts})", f"({boards}) subject:application")
                           for found in mailalerts.list_message_ids(f"newer_than:{args.days}d {query}"))
    with open_db(home) as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = 'mail_read'").fetchone()
    known = json.loads(row["value"])["ids"] if row else []
    mails = [read(message_id) for message_id in listed if args.again or message_id not in known]
    recorded, about_work = [], []
    with open_db(home) as conn:
        for mail in reversed(mails):  # the oldest first: sent, then viewed
            news = mailstatus.record_plain(conn, mail)
            if news:
                recorded.append(news)
            elif news is None and (ABOUT_WORK.search(mail["subject"]) or re.search(r"\binterview|recruiter\b", mail["snippet"], re.IGNORECASE)):
                about_work.insert(0, {key: mail[key] for key in ("id", "from", "subject", "snippet")})
    if about_work and args.wake:
        send_wake(f"{len(about_work)} new mails look like they are about work (inbox skill). Ids: {', '.join(mail['id'] for mail in about_work[:15])}")
    with open_db(home) as conn:  # after the wake: a wake that failed is tried again
        ids = [*dict.fromkeys([*(mail["id"] for mail in mails), *known])][:READ_KEPT]
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('mail_read', ?)", (json.dumps({"at": iso(utc_now()), "ids": ids}),))
    return {"read": len(mails), "recorded": recorded, "about_work": about_work}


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
