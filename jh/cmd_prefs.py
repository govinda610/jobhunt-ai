"""`jh prefs`: the person's settings (profile/preferences.toml), shown and changed one at a time. A change is read back from the
file before it is called saved, and kept with the value before it in profile/changes.jsonl."""

import json
import tomllib

from jh import prefs
from jh.shared import UsageError, require_workspace
from jh.timeutil import iso, utc_now

ONLY_IN_THE_APP = ("approvers", "never_auto", "modes", "caps", "audit", "click_log")  # what the bot may do alone is not the bot's to change


def current(home):
    """(settings in use: theirs over the template's, what their file says)"""
    file = tomllib.loads((home / prefs.PREFERENCES_RELATIVE_PATH).read_text())
    return {**file, **prefs.load(home)}, file


def find(settings, name):
    """(table or None, key, value) of "search.skills" or "timezone"."""
    table, _, key = name.rpartition(".")
    place = settings.get(table) if table else settings
    if not isinstance(place, dict) or key not in place or isinstance(place[key], dict):
        known = sorted(f"{table}.{key}" for table, inside in settings.items() if isinstance(inside, dict) for key in inside)
        raise UsageError(f"no setting {name!r}; there are: {', '.join(known)}")
    return table or None, key, place[key]


def as_like(old, words, name):
    """The words of the command line as the kind of value this setting holds."""
    if isinstance(old, list):
        return list(words)
    if len(words) != 1:
        raise UsageError(f"{name} takes one value")
    if isinstance(old, bool):
        if words[0] not in ("true", "false"):
            raise UsageError(f"{name} is true or false")
        return words[0] == "true"
    if isinstance(old, (int, float)):
        try:
            return float(words[0]) if "." in words[0] else int(words[0])
        except ValueError:
            raise UsageError(f"{name} is a number, got {words[0]!r}") from None
    return words[0]


def change(home, name, make):
    settings, _ = current(home)
    table, key, old = find(settings, name)
    if (table or key) in ONLY_IN_THE_APP:
        raise UsageError(f"{name} is changed in the app only, by the person")
    new = make(old)
    path = home / prefs.PREFERENCES_RELATIVE_PATH
    path.write_text(prefs.set_toml(path.read_text(), table, key, new))
    saved = find(current(home)[0], name)[2]
    if saved != new:
        raise UsageError(f"NOT saved: {name} still reads {saved!r}")
    if saved != old:
        with (home / "profile" / "changes.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps({"at": iso(utc_now()), "setting": name, "before": old, "after": saved}, ensure_ascii=False) + "\n")
    return {"setting": name, "before": old, "saved": saved, "changed": saved != old}


def show(args):
    settings, _ = current(require_workspace(args))
    if args.key:
        return {"setting": args.key, "value": find(settings, args.key)[2]}
    return {"settings": settings}


def set_(args):
    return change(require_workspace(args), args.key, lambda old: as_like(old, args.values, args.key))


def change_list(args):
    def make(old):
        if not isinstance(old, list):
            raise UsageError(f"{args.key} is one value, not a list: use `jh prefs set`")
        named = {word.lower() for word in args.values}
        if args.action == "add":
            have = {item.lower() for item in old}
            return [*old, *(word for word in args.values if word.lower() not in have)]
        missing = named - {item.lower() for item in old}
        if missing:
            raise UsageError(f"not in {args.key}: {', '.join(sorted(missing))}")
        return [item for item in old if item.lower() not in named]
    return change(require_workspace(args), args.key, make)


def register(commands, common):
    actions = commands.add_parser("prefs", help="the person's settings, read back after every change").add_subparsers(dest="action", required=True)
    shown = actions.add_parser("show", parents=[common])
    shown.add_argument("key", nargs="?", help="for example search.skills")
    shown.set_defaults(handler=show)
    for verb, handler, what in (("set", set_, "the whole new value"), ("add", change_list, "add to a list"), ("remove", change_list, "take out of a list")):
        parser = actions.add_parser(verb, parents=[common], help=what)
        parser.add_argument("key")
        parser.add_argument("values", nargs="+")
        parser.set_defaults(handler=handler)
