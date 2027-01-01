"""Somebody wrote back. LinkedIn mails each message it delivers, with the sender's name ("NAME just messaged you"), so the person's mail tells it without opening LinkedIn; a mail from an address
we wrote to counts as well. An answer of somebody we wrote to is recorded at once (it ends the waiting, jh/referral.py), and the bot is woken to read it."""

import re
from datetime import timedelta

from jh import act, mailcodes, referral
from jh.timeutil import iso, parse

LINKEDIN = ("messaging-digest-noreply@linkedin.com", "inmail-hit-reply@linkedin.com")
VIA = re.compile(r"\s+(?:via|on) LinkedIn$", re.IGNORECASE)
WRITTEN = timedelta(days=60)
HIRING = ("recruiter-inhouse", "recruiter-agency", "hiring-manager")
OURS = (*referral.ASKS, "connect", "email_send")


def who_wrote(conn, mail, requests, at):
    """None: no message of a person. Else {"contact", "name", "asked", "hires"}: who it is as far as we know them, our last request to them that went out, and whether they write because of work."""
    on_linkedin = mail["from"] in LINKEDIN and mailcodes.signed_by(mail, ("linkedin.com",))
    sent = [one for one in requests if one["kind"] in OURS and one["state"] == "done" and iso(parse(at) - WRITTEN) < (one["done_at"] or "") < at]
    if not on_linkedin:
        asked = max((one for one in sent if (one["card"].get("to") or "").strip().lower() == mail["from"]), key=lambda one: one["done_at"], default=None)
        return asked and {"contact": asked["card"].get("contact"), "name": asked["card"].get("who") or asked["card"]["to"], "asked": asked, "hires": True}
    name = VIA.sub("", mail["name"]).strip()
    people = conn.execute("SELECT id, name, kind FROM contacts WHERE lower(name) = lower(?)", (name,)).fetchall()
    ours = {f"contact:{row['id']}" for row in people}
    asked = max((one for one in sent if one["target"] in ours), key=lambda one: one["done_at"], default=None)
    if asked:
        contact = int(asked["target"].split(":")[1])
    else:
        contact = people[0]["id"] if len(people) == 1 else None
    return {"contact": contact, "name": people[0]["name"] if people else None, "asked": asked, "hires": mail["from"] == LINKEDIN[1] or any(row["kind"] in HIRING for row in people)}


def record(conn, mail, wrote, at):
    """An answer to something we sent: on their page, and no longer waited for. LinkedIn only lets connections write like this, so they are one now."""
    if not wrote["asked"] or not wrote["contact"] or conn.execute("SELECT 1 FROM events WHERE kind = 'reply' AND target = ? AND json_extract(card, '$.mail.id') = ?", (f"contact:{wrote['contact']}", mail["id"])).fetchone():
        return
    act.log_event(conn, "reply", f"contact:{wrote['contact']}", "They wrote back" + (" on LinkedIn" if mail["from"] in LINKEDIN else " by mail"), {"from": "mail", "at": at, "mail": {key: mail[key] for key in ("id", "thread", "subject", "from")}})
    conn.execute("UPDATE contacts SET last_contact = ?, updated_at = ? WHERE id = ?", (at, iso(act.utc_now()), wrote["contact"]))
    if mail["from"] == LINKEDIN[0]:
        conn.execute("UPDATE contacts SET connected = 'yes', connected_as_of = ? WHERE id = ? AND connected = 'pending'", (at[:10], wrote["contact"]))


def note(answers):
    """For the wake: our own names and numbers only. What they wrote is read from the mail."""
    lines = []
    for one in answers:
        who = f"{one['name']} (contact {one['contact']})" if one["contact"] else "somebody who is no contact yet"
        asked = one["asked"]
        about = f", to your {asked['kind'].replace('_', ' ')} {asked['id']} of {asked['done_at'][:10]}" + (f" about job {asked['card']['job']['id']}" if asked["card"].get("job") else "") if asked else ""
        lines.append(f"{who} wrote{about}: mail {one['mail']}")
    return "Somebody wrote to the person (people skill, “Somebody answered”). " + "; ".join(lines) + "."
