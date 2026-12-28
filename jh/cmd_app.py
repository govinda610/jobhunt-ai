"""`jh app`: the applications. Where each one stands, what happened to it, and where that is known from (jh/applications.py)."""

from datetime import datetime

from jh import applications, cmd_mail, rounds
from jh import jobs_store as store
from jh.cmd_jobs import parse_pairs
from jh.shared import UsageError, open_db, require_workspace
from jh.timeutil import iso, utc_now

DATES = ("assessment_due", "offer_expires", "interview_at", "next_action_at")
SETTABLE = ("channel", "resume_variant", "archive_path", *DATES, "title", "company")


def moment(text):
    """A date, or a time with its zone (2026-01-05T15:30+05:30, ...Z), as a UTC stamp."""
    try:
        found = datetime.fromisoformat(text)
    except ValueError:
        found = None
    if found is not None and found.tzinfo is not None:
        return iso(found)
    if found is not None and "T" in text:
        raise UsageError(f"which time zone? write {text}+05:30 or {text}Z")
    return store.parse_stamp(text)


def news_of(args):
    """What the flags say about a change: when it happened, its date, the words, the mail behind it."""
    news = {"source": args.source or ("mail" if args.mail else "agent"), "note": args.note, "by": args.by,
            "when": moment(args.when) if args.when else None, "at": moment(args.at) if args.at else None}
    if args.mail:
        said = cmd_mail.source(args.mail)
        news |= {"mail": said["mail"], "at": news["at"] or said["at"]}
    return news


def app_new(args):
    with open_db(require_workspace(args)) as conn:
        job = store.get_row(conn, "jobs", args.job_id, "job")
        existing = conn.execute("SELECT * FROM applications WHERE job_id = ?", (job["id"],)).fetchone()
        if existing is not None:
            return {"id": existing["id"], "job_id": job["id"], "stage": existing["stage"], "created": False}
        now = iso(utc_now())
        cursor = conn.execute(
            "INSERT INTO applications (job_id, channel, resume_variant, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (job["id"], args.channel, args.variant, now, now),
        )
        store.update_row(conn, "jobs", job["id"], {"status": "applying"})
    return {"id": cursor.lastrowid, "job_id": job["id"], "stage": "preparing", "created": True}


def app_add(args):
    with open_db(require_workspace(args)) as conn:
        return applications.add(conn, args.company, args.title, stage=args.stage, url=args.url, **news_of(args))


def app_stage(args):
    with open_db(require_workspace(args)) as conn:
        return {"id": args.id, **applications.record(conn, args.id, args.stage, **news_of(args))}


def app_note(args):
    with open_db(require_workspace(args)) as conn:
        return applications.note(conn, args.id, args.text, "agent")


def app_undo(args):
    home = require_workspace(args)
    with open_db(home) as conn:
        return rounds.take_back(home, applications.undo(conn, args.event_id))


def app_debrief(args):
    home = require_workspace(args)
    with open_db(home) as conn:
        return {"id": args.id, **rounds.debrief(conn, home, args.id, args.went, args.next, args.source, moment(args.when) if args.when else None, args.asked, args.said)}


def app_show(args):
    home = require_workspace(args)
    with open_db(home) as conn:
        found = next((row for row in applications.overview(conn) if row["id"] == args.id), None)
        if found is None:
            raise LookupError(f"no application with id {args.id}")
        history = applications.history(conn, args.id)
        return {**found, "round": rounds.current(home, store.get_row(conn, "applications", args.id, "application"), history), "history": history}


def app_list(args):
    with open_db(require_workspace(args)) as conn:
        rows = applications.overview(conn)
        own = {row["id"]: row for row in conn.execute("SELECT id, channel, next_action_at, assessment_due, offer_expires, interview_at FROM applications")}
    chosen = [row for row in rows if (not args.stage or row["stage"] == args.stage) and (not args.company or store.same_company(row["company"] or "?", args.company))
              and (not args.open or (row["stage"] not in applications.CLOSED and row["quiet"] != "past"))]
    return {"applications": [{**dict(own[row["id"]]), "job_id": row["job"], **{key: row[key] for key in ("title", "company", "stage", "sentAt", "by", "last", "next", "quiet")}} for row in chosen]}


def app_set(args):
    changes = parse_pairs(args.pairs, SETTABLE)
    given = sorted(changes)
    for column in DATES:
        if changes.get(column):
            changes[column] = moment(changes[column])
    with open_db(require_workspace(args)) as conn:
        application = store.get_row(conn, "applications", args.id, "application")
        name_job(conn, application["job_id"], changes.pop("title", None), changes.pop("company", None))
        store.update_row(conn, "applications", application["id"], {**changes, "updated_at": iso(utc_now())})
    return {"id": application["id"], "updated": given}


def name_job(conn, job_id, title, company):
    """The right name for a job that was added from a bare link."""
    store.update_row(conn, "jobs", job_id, {**({"title": title} if title else {}), **({"company_id": store.upsert_company(conn, company)} if company else {})})


def register(commands, common):
    app = commands.add_parser("app", help="applications: where each stands and what comes next").add_subparsers(dest="action", required=True)
    new = app.add_parser("new", parents=[common], help="start one for a job jh has")
    new.add_argument("job_id", type=int)
    new.add_argument("--channel")
    new.add_argument("--variant")
    new.set_defaults(handler=app_new)

    adder = app.add_parser("add", parents=[common], help="one the person made themselves, or that a mail speaks of and jh does not have")
    adder.add_argument("--company", required=True)
    adder.add_argument("--title", required=True)
    adder.add_argument("--url", help="the posting, when known")
    adder.add_argument("--stage", choices=store.STAGES, default="applied")
    stage = app.add_parser("stage", parents=[common], help="what happened to it")
    stage.add_argument("id", type=int)
    stage.add_argument("stage", choices=store.STAGES)
    for parser, handler in ((adder, app_add), (stage, app_stage)):
        parser.add_argument("--mail", metavar="MESSAGE_ID", help="the mail that says so: its day and subject are kept with it")
        parser.add_argument("--from", dest="source", choices=applications.SOURCES, help="where it is known from (default: mail with --mail, else agent)")
        parser.add_argument("--when", metavar="TIME", help="the interview, the test's deadline or the offer's end: 2026-01-05T15:30+05:30 or 2026-01-05")
        parser.add_argument("--at", metavar="TIME", help="when it happened (default: the mail's time, else now)")
        parser.add_argument("--by", choices=("agent", "person"), help="who sent the application")
        parser.add_argument("--note")
        parser.set_defaults(handler=handler)

    note = app.add_parser("note", parents=[common])
    note.add_argument("id", type=int)
    note.add_argument("text")
    note.set_defaults(handler=app_note)

    undo = app.add_parser("undo", parents=[common], help="take back the last change, or a note, by its event id")
    undo.add_argument("event_id", type=int)
    undo.set_defaults(handler=app_undo)

    talk = app.add_parser("debrief", parents=[common], help="how a round of the interview went: writes debrief-round-N.md and moves the application on")
    talk.add_argument("id", type=int)
    talk.add_argument("--went", choices=rounds.FELT, required=True)
    talk.add_argument("--next", choices=rounds.NEXT, required=True, help="wait: they will answer; round, test, offer, no; out: the person withdraws")
    talk.add_argument("--when", metavar="TIME", help="the next round, the last day of the test or the offer, or the day they promised an answer")
    talk.add_argument("--asked", default="", help="what they asked")
    talk.add_argument("--said", default="", help="the person's own words about it")
    talk.add_argument("--from", dest="source", choices=applications.SOURCES, default="person")
    talk.set_defaults(handler=app_debrief)

    show = app.add_parser("show", parents=[common], help="one application with everything that happened")
    show.add_argument("id", type=int)
    show.set_defaults(handler=app_show)

    listing = app.add_parser("list", parents=[common])
    listing.add_argument("--stage", choices=store.STAGES)
    listing.add_argument("--company")
    listing.add_argument("--open", action="store_true", help="without the closed ones and those silent for two months")
    listing.set_defaults(handler=app_list)

    setter = app.add_parser("set", parents=[common])
    setter.add_argument("id", type=int)
    setter.add_argument("pairs", nargs="+", metavar="KEY=VALUE")
    setter.set_defaults(handler=app_set)
