"""The plain mails about applications: "we got it" and "it was viewed". Boards and application systems write them from fixed
templates, so they are read here, at once and without a model. A mail counts only when the system that sends it signed it, says
one of these two things and nothing else, and names the application clearly. Everything else goes to the bot (inbox skill)."""

import re
from datetime import datetime, timezone

from jh import act, applications, mailalerts
from jh import jobs_store as store
from jh.shared import UsageError
from jh.timeutil import iso

BOARDS = ("linkedin.com", "indeed.com", "naukri.com")
SYSTEMS = ("greenhouse.io", "greenhouse-mail.io", "lever.co", "ashbyhq.com", "myworkday.com", "workday.com", "smartrecruiters.com")
VIEWED = re.compile(r"\bapplication (?:to .{2,90} )?(?:was|has been) viewed by (?P<company>[^.!]{2,80})", re.IGNORECASE)
SENT = re.compile(r"\bapplication was sent to (?P<company>.{2,80})$", re.IGNORECASE)
INDEED = re.compile(r"^Indeed Application: (?P<title>.{3,120})$", re.IGNORECASE)
INDEED_TO = re.compile(r"following items were sent to (?P<company>[^.]{2,80})\.", re.IGNORECASE)
THANKS = re.compile(r"\b(?:thank you|thanks) for (?:applying|your application|your interest)\b|\bapplication (?:was |has been )?received\b|\breceived your application\b", re.IGNORECASE)
AT = re.compile(r"\b(?:applying (?:to|at|with)|your application (?:to|at|with)|interest in(?: joining)?) (?P<company>[^!,.|]{2,60})")
TITLE = (re.compile(r"\b(?:for|to) (?:the |our )?(?:position of |role of )(?P<title>[^.,;:!?]{3,80})"), re.compile(r"\b(?:for|to) (?:the |our )?(?P<title>[A-Z0-9][^.,;:!?]{2,79}?) (?:position|role|opening|job|vacancy)\b"))
NOT_PLAIN = re.compile(r"unfortunately|regret|other candidates|not (?:be )?(?:mov|proceed|select|progress|successful|able)|decided|assessment|interview|challenge|\btests?\b|schedul|\boffer\b|"
                       r"verify|incomplete|complete (?:your|the|this)|finish|click below|deadline|withdr", re.IGNORECASE)
TEAM_WORDS = re.compile(r"\b(?:the|hiring|recruiting|recruitment|recruiters?|talent|acquisition|careers?|jobs?|team|hr|people|no-?reply|notifications?)\b|[|@].*", re.IGNORECASE)


def record_plain(conn, mail):
    """What was recorded from this mail, None when it is not plain, {} when it was seen to before."""
    news = plain_news(mail)
    if not news:
        return None
    about = {key: mail[key] for key in ("id", "thread", "subject", "from")}
    how = {"source": "mail", "at": iso(datetime.fromtimestamp(mail["at"] / 1000, timezone.utc)), "mail": about}
    here = applications.at_company(conn, news["company"])
    app = pick(here, news, mail["text"])
    try:
        if app:
            found = applications.record(conn, app["id"], news["stage"], **how)
            return {} if found.get("existing") else {"application": app["id"], "company": app["company"], "title": app["title"], "stage": found["stage"]}
        if news["stage"] == "seen" or not news["title"] or same_title(here, news["title"]):
            return None
        made = applications.add(conn, news["company"], news["title"], url=news["url"], **how)
        return {"application": made["id"], "company": news["company"], "title": news["title"], "stage": made["stage"]}
    except act.Refused:  # the person said otherwise: nothing to do, and nothing for the bot either
        return {}
    except UsageError:
        return None


def plain_news(mail):
    """{stage, company, title, url} of a plain mail, or None."""
    from jh.cmd_mail import signed_by  # cmd_mail reads the mail and hands it here
    subject = mail["subject"].strip()
    if signed_by(mail, BOARDS):
        found = VIEWED.search(subject) or SENT.search(subject)
        if found:
            title, url = linkedin_card(mail) if signed_by(mail, ("linkedin.com",)) else (None, None)
            return {"stage": "seen" if found.re is VIEWED else "applied", "company": found["company"].strip(), "title": title or title_in(subject, mail["text"]), "url": url}
        found, to = INDEED.search(subject), INDEED_TO.search(mail["text"])
        return {"stage": "applied", "company": to["company"].strip(), "title": found["title"].strip(), "url": None} if found and to else None
    if not signed_by(mail, SYSTEMS) or not THANKS.search(f"{subject} {mail['text']}") or NOT_PLAIN.search(f"{subject} {mail['text']}"):
        return None
    company = company_in(subject, mail.get("name") or "")
    return company and {"stage": "applied", "company": company, "title": title_in(subject, mail["text"]), "url": None}


def linkedin_card(mail):
    """The job the mail is about is its first card: a title linked to the posting. (None, None) without one."""
    for line in mailalerts.html_lines(mail["html"]):
        found = mailalerts.LINKEDIN_JOB.search(line.href or "")
        if found:
            return line.text, f"https://www.linkedin.com/jobs/view/{found[1]}/"
        if line.text == mailalerts.SIMILAR_JOBS_LINE:
            break
    return None, None


def company_in(subject, sender):
    """The company the subject and the sender's name agree on, or the one that is stated; None when they disagree."""
    named, writes = AT.search(subject), " ".join(TEAM_WORDS.sub(" ", sender).split()).strip(" -,")
    named = named and named["company"].strip()
    if named and re.search(r"\b(?:position|role|job|opening| at )\b", named):
        named = named.rpartition(" at ")[2].strip() if " at " in named else None
    if named and writes and not store.same_company(named, writes):
        return None
    return named or writes or None


def title_in(*texts):
    return next((found["title"].strip() for text in texts for pattern in TITLE for found in pattern.finditer(text)), None)


def same_title(apps, title):
    return [app for app in apps if applications.words_of(app["title"]) == applications.words_of(title)]


def pick(apps, news, text):
    """The application this mail means: the posting's address, its title, or the only one that can still be meant."""
    exact = [app for app in apps if news["url"] and app["canonical_url"] == store.normalize_url(news["url"])] or (same_title(apps, news["title"]) if news["title"] else [])
    if exact:
        return exact[0] if len(exact) == 1 else None
    if news["title"]:
        return None
    waiting = [app for app in apps if app["stage"] in ("preparing", "applied", "seen")]
    named = [app for app in waiting if applications.words_of(app["title"]) in applications.words_of(text)]
    return named[0] if len(named) == 1 else waiting[0] if len(waiting) == 1 else None
