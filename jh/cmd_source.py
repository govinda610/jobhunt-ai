"""`jh source`: add, list, test, retire and health-check the job sources in profile/sources.toml."""

import sys
from datetime import timedelta

from jh import sources
from jh.shared import UsageError, emit, require_workspace
from jh.timeutil import parse, utc_now

SAMPLE_SIZE = 3
STALE_AFTER = timedelta(days=2)


def chosen(**fields):
    """The fields the user actually passed, so that defaults in new_source apply to the rest."""
    return {key: value for key, value in fields.items() if value is not None}


def source_add(args):
    home = require_workspace(args)
    registry = sources.read_sources(home)
    if any(entry["name"] == args.name for entry in registry):
        raise UsageError(f"a source named {args.name} already exists")
    entry = sources.new_source(args.name, args.kind, **chosen(
        args=args.args, company=args.company, query=args.query, command=args.command, serves=args.serves))
    sources.write_sources(home, [*registry, entry])
    return {"name": entry["name"], "kind": entry["kind"], "active": entry["active"]}


def source_list(args):
    return {"sources": sources.read_sources(require_workspace(args))}


def source_test(args):
    """Run one source and show what it returns. Writes nothing: no jobs, no state."""
    home = require_workspace(args)
    source = sources.find_source(sources.read_sources(home), args.name)
    run = sources.run_source(source, utc_now())
    error = sources.failure(run, sources.last_found(sources.read_state(home), args.name))
    return {
        "count": len(run["jobs"]),
        "sample": [job["title"] for job in run["jobs"][:SAMPLE_SIZE]],
        "warnings": run["warnings"],
        "error": error,
    }


def source_retire(args):
    home = require_workspace(args)
    registry = sources.read_sources(home)
    sources.find_source(registry, args.name)["active"] = False
    sources.write_sources(home, registry)
    return {"name": args.name, "active": False}


def state_failure(entry, now):
    """Why a source counts as failing from its recorded state, or None. `entry` is its state (empty if never run)."""
    if entry.get("last_error"):
        return entry["last_error"]
    if not entry.get("last_ok"):
        return "no successful run recorded"
    if parse(entry["last_ok"]) < now - STALE_AFTER:
        return f"no successful run since {entry['last_ok']}"
    return None


def run_all_and_record(home, state, active, now):
    for source in active:
        run = sources.run_source(source, now)
        error = sources.failure(run, sources.last_found(state, source["name"]))
        sources.record(state, source["name"], run, error, now)
    sources.write_state(home, state)


def source_health(args):
    """Judge each active source from the state its scans recorded; runs nothing. With --run, first run every active
    source and record the outcome. Exit 2 when any of them fails."""
    home = require_workspace(args)
    now = utc_now()
    state = sources.read_state(home)
    active = [entry for entry in sources.read_sources(home) if entry["active"]]
    if args.run:
        run_all_and_record(home, state, active, now)
    failing = []
    for source in active:
        reason = state_failure(state.get(source["name"], {}), now)
        if reason is not None:
            failing.append({"name": source["name"], "error": reason})
    result = {"failing": failing, "healthy": len(active) - len(failing)}
    if failing:
        emit(result, as_json=args.json)
        sys.exit(2)
    return result


def register(commands, common):
    source = commands.add_parser("source", help="job sources").add_subparsers(dest="action", required=True)

    add = source.add_parser("add", parents=[common], help="add a source")
    add.add_argument("name")
    add.add_argument("--kind", required=True, choices=sources.KINDS)
    add.add_argument("--args", help="ws kind: the arguments given to ws, e.g. 'jobs \"ml engineer\" --days 3'")
    add.add_argument("--company", help="company kind: the company name")
    add.add_argument("--query", help="company kind: the search inside that company")
    add.add_argument("--command", help="script kind: a program that prints ws-format text")
    add.add_argument("--serves", nargs="+", metavar="X", help="what the source is for, e.g. India 'ML roles'")
    add.set_defaults(handler=source_add)

    source.add_parser("list", parents=[common]).set_defaults(handler=source_list)

    test = source.add_parser("test", parents=[common], help="run one source; writes nothing")
    test.add_argument("name")
    test.set_defaults(handler=source_test)

    retire = source.add_parser("retire", parents=[common], help="stop using a source")
    retire.add_argument("name")
    retire.set_defaults(handler=source_retire)

    health = source.add_parser("health", parents=[common], help="judge every active source from its recorded state")
    health.add_argument("--run", action="store_true", help="run every active source now and record the outcome first")
    health.set_defaults(handler=source_health)
