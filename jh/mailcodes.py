"""What a mail that signs somebody in looks like: its code, its link, and who really sent it. No access to any mail by itself."""

import base64
import html
import json
import re
from email.utils import parseaddr
from urllib.parse import urlsplit

# Who really sends a site's codes, when it is not the site's own domain
SENDERS = {"linkedin.com": ("linkedin.com",), "glassdoor.com": ("glassdoor.com", "indeed.com"), "glassdoor.co.in": ("glassdoor.com", "indeed.com"), "wellfound.com": ("wellfound.com", "angel.co"), "micro1.ai": ("micro1.ai", "micro1.io"),
           "myworkdayjobs.com": ("myworkday.com", "workday.com"), "myworkdaysite.com": ("myworkday.com", "workday.com"), "greenhouse.io": ("greenhouse.io", "greenhouse-mail.io")}
CODE = r"((?=(?-i:[A-Z0-9]*\d)|(?:[a-z]*\d){2})[A-Z0-9]{4,8})"  # small letters need two digits: "micro1" is a company
CODES = (re.compile(rf"(?:code|otp|passcode|pin)\b[^\n]{{0,120}}?(?<![\w#/]){CODE}(?!\w)", re.IGNORECASE), re.compile(rf"(?<![\w#/]){CODE}(?!\w)[^.\n]{{0,40}}?\b(?:code|otp|passcode|(?:one.?time|single.?use|temporary) (?:password|pin))\b", re.IGNORECASE))
SIGN_IN_LINK = re.compile(r"verif|confirm|sign-?in|log-?in|magic|activat|auth", re.IGNORECASE)
NEVER = re.compile(r"reset your password|password reset|forgot|change your (?:password|email)", re.IGNORECASE)  # nobody asked for these to be followed
SIGNS_IN = re.compile(r"\b(?:verification|security|sign-?in|log-?in|one.?time|single.?use|authenti\w+|access|confirmation|2fa|\d-digit)\s*(?:code|password|pin|passcode)|\bOTP\b|magic link|"
                      r"\b(?:verify|confirm|activate) (?:your|this|the) (?:\w+ ){0,2}(?:e-?mail|identity|account|device|sign-?in|log-?in)|(?:reset|forgot|change|new|set)\w* (?:your |the |a )?password|password (?:reset|change)|"
                      r"(?:sign|log)-?in link|recovery (?:code|e-?mail)", re.IGNORECASE)
KEY_IN_LINK = re.compile(r"https?://[^/\s]+/\S*(?:verif|confirm|sign-?in|log-?in|magic|activat|auth|token|reset|password)\S*", re.IGNORECASE)
ALONE, YEAR = re.compile(rf"(?<![\w#/:.,]){CODE}(?![\w:])(?!,\d)"), re.compile(r"(?:19|20)\d\d")  # something that could be a code: a word of its own with a number in it
KEY = re.compile(r"[\w.-]{16,}")  # what makes such a link worth something: "/login" alone opens nothing
SHORT = 1500  # characters: a mail this short that speaks of codes is about nothing else
HIDDEN = "[Kept in the safe: this mail holds a sign-in code, a sign-in link or a password reset. For a sign-in you started yourself: jh code SITE]"


def own_domain(host):
    """in.indeed.com -> indeed.com, careers.acme.co.in -> acme.co.in"""
    labels = host.lower().split(".")
    return ".".join(labels[-3:] if len(labels) > 2 and len(labels[-1]) == 2 and len(labels[-2]) <= 3 else labels[-2:])


def under(host, domain):
    return host == domain or host.endswith(f".{domain}")


def host_of(site):
    host = urlsplit(site if "//" in site else f"//{site}").hostname or ""
    return host if "." in host else f"{host}.com"


def senders(host):
    return next((names for site, names in SENDERS.items() if under(host, site)), (own_domain(host),))


def decoded(data):
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


def plain(page):
    page = re.sub(r"(?is)<(style|script|head)\b.*?</\1>", " ", page)
    return re.sub(r"[ \t͏­‌ ]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page))).strip()


def parts(payload):
    yield payload
    for part in payload.get("parts") or ():
        yield from parts(part)


def page_of(payload):
    """The first HTML of a message, else its plain text."""
    found = {part.get("mimeType"): decoded(part["body"]["data"]) for part in reversed(list(parts(payload))) if (part.get("body") or {}).get("data")}
    return found.get("text/html") or ""


def read(data):
    """Gmail's own answer for one message (format full), as the few things that matter here."""
    headers = {}
    for header in data["payload"].get("headers", []):
        headers.setdefault(header["name"].lower(), header["value"])  # the first is Gmail's own; a sender can add more below it
    page = page_of(data["payload"])
    name, address = parseaddr(headers.get("from", ""))
    return {"id": data.get("id"), "thread": data.get("threadId") or data.get("id"), "at": int(data.get("internalDate") or 0), "name": name, "from": address.lower(), "subject": headers.get("subject", ""),
            "checked": headers.get("authentication-results", ""), "html": page, "text": plain(page) or html.unescape(data.get("snippet", "")), "snippet": html.unescape(data.get("snippet", ""))}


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


# ---------------------------------------------------------------- what the bot may not see

def has_key(text):
    return any(KEY.search(link.split("/", 3)[3]) for link in KEY_IN_LINK.findall(text)) or any(not YEAR.fullmatch(found[1]) for found in ALONE.finditer(text))


def signs_in(subject, text):
    """A mail about signing in, for certain: it says so on top, or it is short, says so, and brings the code or the link."""
    return bool(SIGNS_IN.search(subject or "") or NEVER.search(subject or "") or len(text) < SHORT and SIGNS_IN.search(text) and has_key(text))


def without_codes(text):
    """The codes and sign-in links of a longer text blotted out; a text that speaks of neither stays as it is."""
    if not SIGNS_IN.search(text) and not NEVER.search(text):
        return text
    for pattern in CODES:
        text = pattern.sub(lambda match: match[0].replace(match[1], "[code hidden]"), text)
    return re.sub(r"https?://[^\s\"'<>)\]]+", lambda match: f"[sign-in link to {urlsplit(match[0]).hostname} hidden]" if KEY_IN_LINK.fullmatch(match[0]) and has_key(match[0]) else match[0], text)


def covered(value):
    """Anything `gws` says about mail, with every message that signs somebody in emptied, and codes blotted out in the others."""
    if isinstance(value, list):
        return [covered(one) for one in value]
    if isinstance(value, str):
        return without_codes(value)
    if not isinstance(value, dict):
        return value
    if isinstance(value.get("payload"), dict):  # one message as Gmail gives it
        mail = read(value)
        body = " ".join([mail["text"], *(decoded(part["body"]["data"]) for part in parts(value["payload"]) if part.get("mimeType") == "text/plain" and (part.get("body") or {}).get("data"))])
        headers = [{**one, "value": without_codes(one["value"])} if one["name"].lower() == "subject" else one for one in value["payload"].get("headers", [])]
        if signs_in(mail["subject"], body):
            return {**{key: value[key] for key in ("id", "threadId", "labelIds", "internalDate", "historyId") if key in value}, "snippet": HIDDEN,
                    "payload": {"mimeType": "text/plain", "headers": headers, "body": {"size": len(HIDDEN), "data": base64.urlsafe_b64encode(HIDDEN.encode()).decode()}}}
        return {**value, "snippet": without_codes(value.get("snippet", "")), "payload": {**covered_part(value["payload"]), "headers": headers}}
    subject = value.get("subject")
    texts = [key for key in value if key in ("body", "body_text", "body_html", "text", "html", "snippet") and isinstance(value[key], str)]
    if isinstance(subject, str) and texts and signs_in(subject, plain(" ".join(value[key] for key in texts))):
        value = {**value, **dict.fromkeys(texts, HIDDEN)}
    return {key: without_codes(one) if key in ("subject", *texts) else covered(one) for key, one in value.items()}


def covered_part(part):
    part = dict(part)
    if (part.get("body") or {}).get("data") and str(part.get("mimeType", "")).startswith("text/"):
        text = without_codes(decoded(part["body"]["data"]))
        part["body"] = {**part["body"], "data": base64.urlsafe_b64encode(text.encode()).decode()}
    if part.get("parts"):
        part["parts"] = [covered_part(one) for one in part["parts"]]
    return part


def covered_output(said):
    """The same for what the program printed: JSON where it is JSON (one value, or one a line), else plain text."""
    start = said.find("{")
    try:
        return said[:start] + json.dumps(covered(json.loads(said[start:])), ensure_ascii=False, indent=2) + "\n" if start >= 0 else without_codes(said)
    except ValueError:
        pass
    lines = []
    for line in said.splitlines():
        try:
            lines.append(json.dumps(covered(json.loads(line)), ensure_ascii=False) if line.startswith("{") else line)
        except ValueError:
            lines.append(line)
    text = "\n".join(lines) + "\n"
    head, _, body = text.partition("\n\n")
    return f"{without_codes(head)}\n\n{HIDDEN}\n" if signs_in(head, body or head) else without_codes(text)
