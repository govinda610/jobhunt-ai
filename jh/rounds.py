"""The rounds of an interview. Each has two files in the application's folder, out/NAME/: the brief to read before it
(prep-round-N.md) and how it went (debrief-round-N.md). The bot writes the first; the second comes from the person."""

import re
from datetime import timedelta
from pathlib import Path

from jh import applications
from jh.shared import UsageError
from jh.timeutil import iso, parse, utc_now

TALKS = ("screening", "interview")
FELT = {"well": "It went well", "mixed": "It went so-so", "badly": "It went badly"}
NEXT = {"wait": None, "round": "interview", "test": "assessment", "offer": "offer", "no": "rejected", "out": "withdrawn"}  # what they said comes next: its stage
ANSWER_DAYS = 7  # when they named no day, this long after a talk it is time to ask


def folder(home, app):
    """The application's own folder, inside the workspace: the one that was noted, else the one made for its number."""
    named = (home / (app["archive_path"] or "")).resolve()  # `home` is resolved too
    if app["archive_path"] and named.is_relative_to((home / "out").resolve()) and named != (home / "out").resolve():
        return named if not named.suffix else named.parent
    return next((place for place in (home / "out" / f"app-{app['id']}", home / "out" / str(app["id"])) if place.is_dir()), home / "out" / f"app-{app['id']}")


def talks_held(history, now):
    """How many talks took place: a time that was moved before it came does not count."""
    times = sorted(((item["at"], item["when"]) for item in history if item["kind"] == "app_stage" and item["stage"] in TALKS and item["when"]))
    held = [when for (_, when), later in zip(times, [*times[1:], None], strict=False) if applications.until(when) <= iso(now) and (later is None or later[0] >= when)]
    return sorted(set(held))


def numbered(place, kind):
    found = {int(match[1]): path for path in place.glob(f"{kind}-round-*.md") if (match := re.fullmatch(rf"{kind}-round-(\d+)\.md", path.name))} if place.is_dir() else {}
    return dict(sorted(found.items()))


def current(home, app, history, now=None):
    """The round that comes next, or that was held and not talked about yet: {number, folder, brief}. `brief` is the path of the
    page to read before it, or None. A brief written before the last talk was for that talk."""
    now, home = now or utc_now(), Path(home).resolve()
    place, held = folder(home, app), talks_held(history, now)
    preps, debriefs = numbered(place, "prep"), numbered(place, "debrief")
    coming = bool(app["interview_at"]) and applications.until(app["interview_at"]) > iso(now)
    number = max(1, len(held) + coming, max(debriefs, default=0) + 1)
    earlier = held if coming else held[:-1]
    newest = max(preps, default=0)
    if number not in preps and newest and newest not in debriefs and (not earlier or preps[newest].stat().st_mtime > parse(applications.until(earlier[-1])).timestamp()):
        number = newest  # the bot counted differently: its page is still the one for this talk
    return {"number": number, "folder": str(place.relative_to(home)), "brief": str(preps[number].relative_to(home)) if number in preps else None}


def take_back(home, undone):
    """An undone debrief is kept under another name, so the round is open again and nobody's words are lost."""
    path = undone.get("file") and home / undone["file"]
    if path and path.is_file():
        path.rename(path.with_name(f"taken-back-{utc_now():%Y%m%d-%H%M%S-%f}-{path.name}"))
    return undone


def debrief(conn, home, app_id, went, after, source="person", when=None, asked="", said=""):
    """How a round went, said once: the file for the next brief, and the application moved on. `after`: a key of NEXT; `when`: the
    next talk, the test's or the offer's last day, or the day they promised an answer. Undo brings the application back."""
    if went not in FELT or after not in NEXT:
        raise UsageError(f"went is one of {', '.join(FELT)}; next is one of {', '.join(NEXT)}")
    app = applications.store.get_row(conn, "applications", app_id, "application")
    history, now = applications.history(conn, app_id), utc_now()
    this = current(home, app, history, now)
    stage = NEXT[after] or app["stage"]
    follow_up = when if after == "wait" and when else iso(now + timedelta(days=ANSWER_DAYS))
    file = f"{this['folder']}/debrief-round-{this['number']}.md"
    path = Path(home) / file
    first_line = " ".join(said.split())[:200] or None
    result = applications.record(conn, app_id, stage, source, when=when if stage in applications.WHEN and after != "wait" else None, note=first_line,
                                 talk={"round": this["number"], "went": went, "next": after, "file": file, "follow_up": follow_up})
    held = (app["interview_at"] or iso(now))[:10]
    coming = {"wait": "they will answer", "round": "another round", "test": "a test", "offer": "an offer", "no": "they said no", "out": "the person is out"}[after]
    parts = [f"# Round {this['number']}, how it went\n\nHeld: {held}\nSaid by: {source}, {iso(now)[:10]}\nFelt: {FELT[went]}\nNext: {coming}{f', {when[:16]}Z'.replace('T', ' ') if when else ''}"]
    parts += [f"## {title}\n\n{text.strip()}" for title, text in (("What they asked", asked), ("In their words", said)) if text.strip()]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n\n".join(parts) + "\n", encoding="utf-8")
    return {**result, "round": this["number"], "file": file, "follow_up": follow_up if after == "wait" else None}
