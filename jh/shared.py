"""Helpers every command module uses: errors, output, workspace lookup, database access."""

import argparse
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path

from jh import db

class UsageError(Exception):
    """Bad input or missing setup. Exit code 1."""


class JhArgumentParser(argparse.ArgumentParser):
    """argparse exits 2 on bad arguments; jh reserves 2 for rule refusals, so usage errors exit 1."""

    def error(self, message):
        fail(message, exit_code=1, as_json="--json" in sys.argv)


def fail(message, exit_code, as_json):
    if as_json:
        print(json.dumps({"ok": False, "error": message}))
    print(f"jh: {message}", file=sys.stderr)
    sys.exit(exit_code)


def emit(result, as_json):
    if as_json:
        print(json.dumps({"ok": True, **result}))
        return
    for key, value in result.items():
        shown = json.dumps(value) if isinstance(value, (dict, list)) else value
        print(f"{key}: {shown}")


def home_from(args):
    """--home, else $JH_HOME, else the nearest folder (from the current one upward) that holds jh.db."""
    value = args.home or os.environ.get("JH_HOME")
    if value:
        return Path(value)
    here = Path.cwd()
    for folder in (here, *here.parents):
        if (folder / db.DB_FILENAME).exists():
            return folder
    raise UsageError("no workspace: pass --home PATH, set JH_HOME, or run inside a workspace")


def require_workspace(args):
    home = home_from(args)
    if not (home / db.DB_FILENAME).exists():
        raise UsageError(f"{home} is not initialized; run: jh init")
    return home


@contextmanager
def open_db(home):
    """The workspace database, upgraded first if an older jh made it (a no-op when it is current)."""
    conn = db.connect(home / db.DB_FILENAME)
    db.migrate(conn)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


