"""Job sources: the registry in profile/sources.toml, the per-source state, and running a source's command.

A source is a `ws` search (kind ws), a company's board (kind company) or any program that prints ws-format text
(kind script). Programs run without a shell; JH_WS names the web tool and JH_TIMEOUT the seconds allowed per call."""

import json
import os
import shlex
import subprocess
import time
import tomllib
from pathlib import Path

from jh import wsparse
from jh.shared import UsageError
from jh.timeutil import iso

REGISTRY = Path("profile") / "sources.toml"
STATE_FILE = Path("profile") / "sources.state.json"
KINDS = ("ws", "company", "script")
REQUIRED_FIELD = {"ws": "args", "company": "company", "script": "command"}
SOURCE_KEYS = ("name", "kind", "args", "company", "query", "command", "serves", "active")
EMPTY_SOURCE = {"args": "", "company": "", "query": "", "command": "", "serves": [], "active": True}
DEFAULT_TIMEOUT = 300
TIMEOUT_EXIT = 124
MISSING_EXIT = 127
WHOLE = {"WS_MAX_CHARS": "100000000"}  # ws shortens long answers for a reader on a screen; a program needs all of it


def new_source(name, kind, **fields):
    if kind not in KINDS:
        raise UsageError(f"kind must be one of {', '.join(KINDS)}, not {kind!r}")
    source = {"name": name, "kind": kind, **EMPTY_SOURCE, **fields}
    if not source[REQUIRED_FIELD[kind]]:
        raise UsageError(f"a {kind} source needs --{REQUIRED_FIELD[kind]}")
    return source


def read_sources(home):
    path = home / REGISTRY
    if not path.exists():
        return []
    with path.open("rb") as file:
        entries = tomllib.load(file).get("source", [])
    return [{**EMPTY_SOURCE, **entry} for entry in entries]


def write_sources(home, entries):
    (home / REGISTRY).write_text(dump_sources(entries))


def dump_sources(entries):
    """The registry as TOML: an array of [[source]] tables with strings, booleans and lists of strings."""
    blocks = []
    for entry in entries:
        lines = ["[[source]]", *(f"{key} = {toml_value(entry[key])}" for key in SOURCE_KEYS)]
        blocks.append("\n".join(lines) + "\n")
    return "\n".join(blocks)


def toml_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return "[" + ", ".join(toml_string(item) for item in value) + "]"
    return toml_string(value)


def toml_string(text):
    escaped = (text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
               .replace("\r", "\\r").replace("\t", "\\t"))
    return f'"{escaped}"'


def find_source(entries, name):
    for entry in entries:
        if entry["name"] == name:
            return entry
    raise LookupError(f"no source named {name}")


def read_state(home):
    path = home / STATE_FILE
    return json.loads(path.read_text()) if path.exists() else {}


def write_state(home, state):
    (home / STATE_FILE).write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")


def last_found(state, name):
    """Jobs the last successful run of this source returned."""
    return state.get(name, {}).get("found", 0)


def record(state, name, run, error, now, kept=None):
    """Note one run in the state. `kept` (jobs of a scan that cleared the bar) is set only when given."""
    entry = state.setdefault(name, {"last_ok": None, "last_error": None, "runs": 0, "found": 0, "kept": 0})
    entry["runs"] += 1
    if error is None:
        entry.update(last_ok=iso(now), last_error=None, found=len(run["jobs"]))
    else:
        entry["last_error"] = error
    if kept is not None:
        entry["kept"] = kept


def failure(run, previously_found):
    """Why a run counts as a failure, or None. Pure: a failed run, a LOGIN prompt, or no jobs after a good run."""
    if run["error"]:
        return run["error"]
    for warning in run["warnings"]:
        if warning.startswith("LOGIN NEEDED"):
            return warning
    if not run["jobs"] and previously_found:
        return f"returned no jobs; the last good run returned {previously_found}"
    return None


SERVER_AWAY = "cannot reach the search server"  # ws's words
SERVER_WAITS = (5, 15, 40)  # seconds; a restart takes about ten


def timeout_seconds():
    return int(os.environ.get("JH_TIMEOUT", DEFAULT_TIMEOUT))


def ws_command(*args):
    return shlex.split(os.environ.get("JH_WS", "ws")) + list(args)


def source_command(source):
    if source["kind"] == "ws":
        return ws_command(*shlex.split(source["args"]))
    if source["kind"] == "company":
        query = ["--query", source["query"]] if source["query"] else []
        return ws_command("jobs", "--company", source["company"], *query)
    return shlex.split(source["command"])


def run_command(argv, limit=None):
    """Run a program without a shell. Returns (exit code, stdout, stderr); 124 on timeout, 127 if it is missing. While the search
    server restarts it is asked again: that is not the fault of the page or board that was asked for."""
    for wait in (*SERVER_WAITS, None):
        code, stdout, stderr = run_once(argv, limit or timeout_seconds())
        if wait is None or not code or SERVER_AWAY not in stdout + stderr:
            return code, stdout, stderr
        time.sleep(wait)


def run_once(argv, limit):
    try:
        done = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=limit, env={**os.environ, **WHOLE})
    except subprocess.TimeoutExpired:
        return TIMEOUT_EXIT, "", f"timed out after {limit}s"
    except FileNotFoundError:
        return MISSING_EXIT, "", f"command not found: {argv[0]}"
    return done.returncode, done.stdout, done.stderr


def run_source(source, now):
    """Run one source and parse what it prints. The run's error is set when the command itself failed."""
    code, stdout, stderr = run_command(source_command(source))
    if code != 0:
        return {"jobs": [], "warnings": [], "error": f"exit {code}: {stderr.strip() or 'no output'}"}
    parsed = wsparse.parse_ws_output(stdout, now)
    return {"jobs": parsed["jobs"], "warnings": parsed["warnings"], "error": None}
