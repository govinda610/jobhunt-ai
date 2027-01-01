"""`jh` command line: init, status, the approvals ledger (`act`), and the registry of command modules.

Exit codes: 0 success, 1 usage error, 2 refused by a rule. With --json, errors also print
{"ok": false, "error": ...} on stdout; the message always goes to stderr.
"""

import argparse
import json
import os
import sys
import importlib
from contextlib import closing
from pathlib import Path

from jh import act, audit, cmd_mail, db, prefs, remote, resume, vetting
from jh.cmd_scan import send_wake
from jh.cmd_tools import print_and_exit
from jh.timeutil import utc_now
from jh.shared import JhArgumentParser, UsageError, emit, fail, home_from, open_db, require_workspace

LAYOUT_DIRS = ["profile", "people", "companies", "pay", "templates", "out", "vault"]
PRIVATE_DIRS = ["out", "vault"]
TABLES = ["companies", "jobs", "applications", "contacts", "gigs", "events"]

# Each module defines register(commands, common) and adds its own subcommands (see jh/shared.py).
COMMAND_MODULES = ("cmd_jobs", "cmd_app", "cmd_people", "cmd_gigs", "cmd_due", "cmd_tools", "cmd_scan", "cmd_source",
                   "cmd_alerts", "cmd_import", "cmd_vet", "cmd_resume", "cmd_sweep", "cmd_doctor", "cmd_network", "cmd_mail", "cmd_offer", "cmd_prefs", "cmd_worth", "week")


def cmd_init(args):
    home = home_from(args)
    home.mkdir(parents=True, exist_ok=True)
    created = []
    for name in LAYOUT_DIRS:
        path = home / name
        if not path.exists():
            path.mkdir()
            created.append(f"{name}/")
    for name in PRIVATE_DIRS:
        os.chmod(home / name, 0o700)

    prefs_path = home / prefs.PREFERENCES_RELATIVE_PATH
    if not prefs_path.exists():
        prefs_path.write_text(prefs.TEMPLATE)
        created.append(str(prefs.PREFERENCES_RELATIVE_PATH))

    db_path = home / db.DB_FILENAME
    if not db_path.exists():
        created.append(db.DB_FILENAME)
    with closing(db.connect(db_path)) as conn:
        db.migrate(conn)
    os.chmod(db_path, 0o600)
    return {"home": str(home), "created": created}


def cmd_status(args):
    home = require_workspace(args)
    with open_db(home) as conn:
        counts = {table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in TABLES}
        events = dict.fromkeys(act.STATES, 0)
        for state, count in conn.execute("SELECT state, COUNT(*) FROM events GROUP BY state"):
            events[state] = count
    if remote.on():
        events |= remote.call("count")
    return {"counts": counts, "events": events}


def cmd_act_propose(args):
    home = require_workspace(args)
    summary = args.summary
    job_id = act.apply_job_id(args.kind, args.target)
    if job_id is not None and args.force is None:
        require_ready(home, job_id)
    elif job_id is not None:
        summary = f"{summary or ''} [not ready, forced: {args.force}]".strip()
    if args.kind == "apply" and args.payload:
        require_design(home, args.payload)
    with open_db(home) as conn:
        return act.propose(conn, prefs.load(home), args.kind, args.target, summary, args.payload, args.why, args.job,
                           {"subject": args.subject, "to": args.to, "attachments": args.attach, "thread": args.thread}, args.as_it_is)


def require_design(home, payload_path):
    """`template` is the design of the resume, not the site's name: with a wrong one the person sees no resume."""
    form = json.loads(act.read_form(payload_path))
    act.require_files(home, form)
    wanted = form.get("template")
    known = [folder.name for _, folder in resume.template_folders(home)]
    if wanted and wanted not in known:
        raise act.Refused(f"the form's template {wanted!r} is no resume design: it is the one this resume was made with, one of {', '.join(known)}")


def require_ready(home, job_id):
    """Only a fully vetted job may be applied to (jh list --ready). A job id jh does not know is not checked here."""
    vetting.rescore_if_changed(home, utc_now())
    found = vetting.jobs_with_gaps(home, utc_now(), job_id=job_id)
    if found and found[0]["missing"]:
        gaps = "; ".join(found[0]["missing"])
        raise act.Refused(f"job {job_id} is not ready to apply: {gaps}. Vet and judge it first, or pass --force "
                          f"REASON when the person asked for it anyway")


def cmd_act_approve(args):
    home = require_workspace(args)
    if remote.on():  # the person's yes reaches the service directly, from the app or a tap; the bot can only look
        return remote.call("check", id=args.id)
    with open_db(home) as conn:
        return act.approve(conn, prefs.load(home), args.id, args.by)


def cmd_act_reject(args):
    home = require_workspace(args)
    if remote.on():
        return remote.call("withdraw", id=args.id)
    with open_db(home) as conn:
        return act.reject(conn, prefs.load(home), args.id, args.by)


def cmd_act_done(args):
    home = require_workspace(args)
    with open_db(home) as conn:
        event = remote.call("get", id=args.id) if remote.on() else act.get_event(conn, args.id)
        if event["started_at"] and (event["kind"] in act.WORDED or event["kind"] == "apply") and not (args.seen or "").strip():
            raise act.Refused(f'look at the page first and say what shows that it went out: jh act done {args.id} --seen "my message stands last in the thread, 11:52 pm" --shot PICTURE')
        if args.shot:
            keep_shot(home, args.id, Path(args.shot))
        return act.done_remote(conn, args.id, args.seen, bool(args.shot)) if remote.on() else act.done(conn, args.id, args.seen, bool(args.shot))


def keep_shot(home, event_id, picture):
    """The picture of what went out, where the app finds it."""
    data = picture.read_bytes() if picture.is_file() else b""
    if not data.startswith((b"\x89PNG", b"\xff\xd8")):
        raise UsageError(f"{picture} is not a PNG or JPEG picture")
    folder = home / "out" / "sent"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{event_id}.png").write_bytes(data)


def cmd_act_check(args):
    if remote.on():
        return remote.call("check", id=args.id)
    with open_db(require_workspace(args)) as conn:
        return act.check(conn, args.id)


def cmd_act_start(args):
    home = require_workspace(args)
    with open_db(home) as conn:
        if remote.on():
            return act.start_remote(conn, args.id, args.not_sent)
        return act.start(conn, prefs.load(home), args.id, args.not_sent)


def cmd_act_withdraw(args):
    if remote.on():
        return remote.call("withdraw", id=args.id)
    with open_db(require_workspace(args)) as conn:
        return act.withdraw(conn, args.id)


def cmd_act_list(args):
    if remote.on():
        return remote.call("list", state=args.state, kind=args.kind)
    with open_db(require_workspace(args)) as conn:
        return act.list_events(conn, args.state, args.kind)


def cmd_act_log(args):
    with open_db(require_workspace(args)) as conn:
        return act.log_event(conn, args.kind, args.target, args.summary, cmd_mail.source(args.mail) if args.mail else None)


def cmd_act_audit(args):
    if remote.on():
        return {"off": "the approval service does the audit itself"}
    home = require_workspace(args)
    settings = prefs.load(home)
    result = audit.run(home, settings["audit"], utc_now())
    if not result.get("uncovered"):
        audit.mark_read(home, result)
        return result
    text = audit.summary(result)
    if args.wake:
        if settings["audit"]["telegram_secrets"]:
            try:  # the person hears of it even when the bot is down; the wake below still runs if this fails
                result["told"] = audit.telegram_alert(settings["audit"]["telegram_secrets"], settings["approvers"], text)
            except OSError as error:
                result["told_error"] = str(error)
        if result.get("told"):
            audit.mark_read(home, result)
        send_wake(text)
        audit.mark_read(home, result)
        return result
    audit.mark_read(home, result)
    print_and_exit(result, args.json, code=2)


def build_parser():
    parser = JhArgumentParser(prog="jh", description="JobHunt AI workspace CLI.")
    commands = parser.add_subparsers(dest="command", required=True)

    # Every command accepts --json and --home, so they are defined once and shared.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print exactly one JSON object")
    common.add_argument("--home", metavar="PATH", help="workspace directory (default: $JH_HOME)")

    commands.add_parser("init", parents=[common]).set_defaults(handler=cmd_init)
    commands.add_parser("status", parents=[common]).set_defaults(handler=cmd_status)

    act_parser = commands.add_parser("act", help="approvals ledger")
    actions = act_parser.add_subparsers(dest="action", required=True)

    propose = actions.add_parser("propose", parents=[common])
    propose.add_argument("--kind", required=True)
    propose.add_argument("--target", required=True)
    propose.add_argument("--summary")
    propose.add_argument("--payload", metavar="PATH", help="the exact text or filled form; its words are saved with the request")
    propose.add_argument("--why", metavar="REASON", help="for the person: why this person, what we want from it")
    propose.add_argument("--job", type=int, metavar="ID", help="messages and emails: the job behind it")
    propose.add_argument("--subject", help="email_send: the exact subject")
    propose.add_argument("--to", metavar="ADDRESS", help="email_send: the exact address")
    propose.add_argument("--attach", action="append", metavar="FILE", help="email_send: a file that goes with it (repeat for more)")
    propose.add_argument("--thread", metavar="URL", help="message: the LinkedIn thread it answers (https://www.linkedin.com/messaging/thread/...), for somebody who isn't a connection")
    propose.add_argument("--force", metavar="REASON", help="apply: propose a job that is not ready (the person asked)")
    propose.add_argument("--as-it-is", metavar="WHY", help="a message: propose these words although they read like a mass mailing")
    propose.set_defaults(handler=cmd_act_propose)

    for verb, handler in [("approve", cmd_act_approve), ("reject", cmd_act_reject)]:
        approver_step = actions.add_parser(verb, parents=[common])
        approver_step.add_argument("id", type=int)
        approver_step.add_argument("--by", required=True, metavar="WHO")
        approver_step.set_defaults(handler=handler)

    for verb, handler in [("done", cmd_act_done), ("check", cmd_act_check), ("withdraw", cmd_act_withdraw)]:
        event_step = actions.add_parser(verb, parents=[common])
        event_step.add_argument("id", type=int)
        if verb == "done":
            event_step.add_argument("--seen", metavar="WORDS", help="what on the page shows that it went out; the person reads it")
            event_step.add_argument("--shot", metavar="PICTURE", help="a screenshot of it (ws browse shot); the person sees it")
        event_step.set_defaults(handler=handler)

    starter = actions.add_parser("start", parents=[common], help="right before the action: the approved text, given once")
    starter.add_argument("id", type=int)
    starter.add_argument("--not-sent", metavar="WHAT_YOU_SAW", help="after a crash: you looked, and it did not go out")
    starter.set_defaults(handler=cmd_act_start)

    listing = actions.add_parser("list", parents=[common])
    listing.add_argument("--state", choices=act.STATES)
    listing.add_argument("--kind")
    listing.set_defaults(handler=cmd_act_list)

    log = actions.add_parser("log", parents=[common])
    log.add_argument("--kind", required=True)
    log.add_argument("--target")
    log.add_argument("--summary")
    log.add_argument("--mail", metavar="MESSAGE_ID", help="the mail that says so: its day and subject are kept with it")
    log.set_defaults(handler=cmd_act_log)

    checker = actions.add_parser("audit", parents=[common],
                                 help="outward browser actions since the last run that no approval covers")
    checker.add_argument("--wake", action="store_true",
                         help="when there are any: message the approvers ([audit] telegram_secrets), wake the bot, exit 0")
    checker.set_defaults(handler=cmd_act_audit)

    for name in COMMAND_MODULES:
        importlib.import_module(f"jh.{name}").register(commands, common)
    return parser


def main(argv=None):
    # Everything jh creates (db, WAL side files, workspace files) holds personal data: private to the user.
    os.umask(0o077)
    args = build_parser().parse_args(argv)
    used, own = args.home or os.environ.get("JH_HOME"), os.environ.get("JH_GATE_HOME") or os.environ.get("JH_HOME")
    if not used or not own or Path(used).resolve() != Path(own).resolve():
        os.environ.pop("JH_GATE", None)  # not the person's own workspace (a test, a trial): it has no business in their list of requests
    try:
        result = args.handler(args)
    except remote.GateError as error:
        fail(str(error), exit_code=2, as_json=args.json)
    except (UsageError, LookupError) as error:
        fail(str(error), exit_code=1, as_json=args.json)
    emit(result, as_json=args.json)


if __name__ == "__main__":
    main()
