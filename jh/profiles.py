"""One spelling per profile URL, and what jh knows about being connected to that person on LinkedIn."""

import re
from datetime import date, timedelta
from urllib.parse import unquote, urlsplit, urlunsplit

CONNECTED = ("yes", "no", "pending")  # pending: a request was sent and not answered yet
ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
CHECK_DAYS = 3  # "not connected" is trusted this long after someone read it on the profile
IN_TEXT = re.compile(r"(?:https?://)?(?:[\w-]+\.)?linkedin\.com/(?:comm/)?in/[^\s/?#)\"'>]+", re.IGNORECASE)


def canonical(url):
    """https, no query, no trailing slash. A LinkedIn profile is always https://www.linkedin.com/in/<slug>. None for no URL."""
    if not url or not url.strip():
        return None
    text = url.strip()
    parts = urlsplit(text if "://" in text else f"https://{text}")
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.rstrip("/")
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        host = "www.linkedin.com"
        slug = re.match(r"(?:/comm)?/in/([^/]+)", path, re.IGNORECASE)
        if slug:
            name = unquote(slug[1])
            path = f"/in/{name if name.startswith('ACoA') else name.lower()}"  # an internal id has capitals that matter
    return urlunsplit(("https", host, path, "", ""))


def contact_for(conn, target):
    """The contact a proposal's target means: contact:<id>, or any text with a LinkedIn profile URL in it. None if unknown."""
    number = target.removeprefix("contact:")
    if target.startswith("contact:") and number.isdigit():
        return conn.execute("SELECT * FROM contacts WHERE id = ?", (int(number),)).fetchone()
    url = IN_TEXT.search(target)
    return conn.execute("SELECT * FROM contacts WHERE profile_url = ?", (canonical(url[0]),)).fetchone() if url else None


def never_contact(conn, *texts):
    """The person these texts mean (contact:ID, a profile URL, an email address), when they are never to be contacted. Else None."""
    for text in filter(None, texts):
        contact = contact_for(conn, text)
        if contact and contact["do_not_contact"]:
            return contact
        for address in ADDRESS.findall(text):
            contact = conn.execute("SELECT * FROM contacts WHERE email = ? COLLATE NOCASE AND do_not_contact = 1", (address,)).fetchone()
            if contact:
                return contact
    return None


def why_not_connect(contact):
    """Why a connection request to this person makes no sense, or None."""
    if contact["connected"] == "yes":
        return (f"already connected to {contact['name']} on LinkedIn (contact {contact['id']}): send a message instead "
                f"(kind first_message_known, or referral_ask)")
    if contact["connected"] == "pending":
        return f"a connection request to {contact['name']} was already sent and is waiting for their answer"
    return None


def checked_lately(contact, today):
    oldest = (date.fromisoformat(today) - timedelta(days=CHECK_DAYS)).isoformat()
    return contact["connected"] == "no" and (contact["connected_as_of"] or "") >= oldest
