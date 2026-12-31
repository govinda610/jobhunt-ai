"""`jh doctor`: is the job hunt itself working? Every stage is checked by what it did, not by whether it ran: a board that
answers with nothing, a queue nobody empties and a routine that reports success while repeating itself are all broken.

Each finding names the evidence and the repair to try. The last findings are kept in the `meta` table for the app, and a
finding wakes the bot at most once a day, with how often it was seen, so a repair that did not help is noticed."""

import json
import re
from datetime import date, timedelta

from jh import cmd_sweep, jobs_store, netpay, prefs, sources, tally, vetting, worth
from jh.cmd_scan import send_wake
from jh.shared import open_db, require_workspace
from jh.timeutil import iso, parse, utc_now

BARREN = 10           # searches without one job ever before a board is called useless
ENOUGH = 3            # searches on a board before its results are judged
DRIED_UP = 0.15       # a lane finding less than this share of its recent norm for two days is broken, not quiet
HARD = 0.05           # a collapse to this share of the norm is broken now, whatever yesterday was
FLOW_FLOOR = 2        # jobs a day a lane must flow at its norm before quiet means broken; less is a small board
HISTORY_DAYS = 7      # the recent norm is the median of this many complete days of tallies
MIN_HISTORY = 3       # days of tallies before the recent median is trusted; fewer: compare with the best run
LATE = 2.5            # a search this many times later than planned is not running
MUST_HAVE = {"IN": ("linkedin_guest", "naukri", "indeed")}  # a market is not covered without these
WAKE_AGAIN_HOURS = 24
SITES = ("linkedin", "naukri", "indeed", "glassdoor")  # signed in for applying, messages and the feed; the searches need none of it


def cmd_doctor(args):
    home = require_workspace(args)
    now = utc_now()
    search, _ = vetting.scoring_inputs(home)
    plan, targets = cmd_sweep.whole_plan(home, search), set(cmd_sweep.companies_of(home, "target"))
    with open_db(home) as conn:
        past = {row["name"]: dict(row) for row in conn.execute("SELECT * FROM searches")}
        findings = [*coverage(plan, search, targets), *boards(plan, past, now, conn), *companies(plan, past, targets, served_companies(home)), *stages(conn, now, search["fit_bar"]), *own_sources(home, now), *sign_ins(conn, now, home), *old_figures(home, now)]
        findings = remembered(conn, findings, now)
        report = {"ok": not findings, "findings": findings, "stages": counts(conn, now)}
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('doctor', ?)", (json.dumps({**report, "at": iso(now)}),))
        tell = [finding for finding in findings if args.wake and finding["told_at"] is None]
        if tell:
            conn.executemany("UPDATE meta SET value = json_set(value, '$.told_at', ?) WHERE key = ?", [(iso(now), f"finding:{finding['id']}") for finding in tell])
    if tell:
        send_wake("The job hunt needs a repair (sources skill, Repair): " + "; ".join(f"[{finding['id']}] {finding['what']}" + (f" (seen on {finding['days']} days)" if finding["days"] > 1 else "") for finding in tell[:6]))
    return report


def finding(kind, what, repair):
    return {"id": re.sub(r"[^a-z0-9]+", "-", kind.lower()).strip("-"), "what": what, "repair": repair}


def coverage(plan, search, targets):
    """What is never searched at all: the gap no failing search can show."""
    lanes = {item.lane for item in plan}
    if not search["roles"]:
        return [finding("no-roles", "no target roles are set, so nothing is searched", "ask the person which jobs they want (onboarding skill)")]
    missing = [board for board in MUST_HAVE.get(search["home_country"], ("linkedin_guest",)) if board not in lanes]
    found = [finding(f"never-{board}", f"{board} is never searched", "add it to jh/searches.py") for board in missing]
    if not targets:
        found.append(finding("no-companies", "no target company is set, so no career site is read", "propose target companies to the person (jh company add NAME --tier target)"))
    return found


def boards(plan, past, now, conn):
    found, lanes = [], {}
    for item in plan:
        if not item.company:
            lanes.setdefault(item.lane, []).append((item, past.get(item.name)))
    for lane, items in lanes.items():
        asked = [row for _, row in items if row and row["last_at"]]
        if not asked:
            continue
        failing = [row for row in asked if row["fails"]]
        latest = max(parse(row["last_at"]) for row in asked)
        every = min(item.every for item, _ in items)
        history = lane_history(conn, lane, asked, now)
        if len(failing) > len(asked) / 2:
            found.append(finding(f"failing-{lane}", f"{lane}: {len(failing)} of {len(asked)} searches fail: {failing[0]['error']}", "test it by hand, then repair or replace the reader"))
        elif len(asked) >= BARREN and not any(row["best"] for row in asked):
            found.append(finding(f"barren-{lane}", f"{lane} has never found one job in {len(asked)} searches", "compare with the board's own page; repair its reader or drop it from jh/searches.py"))
        elif len(asked) >= ENOUGH and dried_up(asked, history):
            found.append(finding(f"dry-{lane}", dry_message(lane, asked, history), "open the board in the browser: its page or its limits changed"))
        if now - latest > timedelta(hours=every * LATE + 6):
            found.append(finding(f"late-{lane}", f"{lane} was last searched {iso(latest)}, planned every {every} hours", "when it last ran and how it ended: pots routine list"))
    return found


def lane_history(conn, lane, rows, now):
    """Each complete day's find for one search, from the tallies: found:lane sums every run's find that day and asked:lane
counts the searches those runs asked, so found/asked is one search's find in one run, over the lane's freshness window —
the same unit as the last run's per-search rate."""
    windows = sorted(row["days"] for row in rows if row.get("days"))
    window = windows[len(windows) // 2] if windows else cmd_sweep.FIRST_DAYS
    counts = {}
    for day, stage, count in conn.execute("SELECT day, stage, count FROM tallies WHERE stage IN (?, ?) AND day >= ? AND day < ?",
                                          (f"found:{lane}", f"asked:{lane}", iso(now - timedelta(days=HISTORY_DAYS))[:10], iso(now)[:10])):
        kind = stage.split(":", 1)[0]
        counts.setdefault(day, {})[kind] = counts.get(day, {}).get(kind, 0) + count
    return {day: c.get("found", 0) / c["asked"] / window for day, c in counts.items() if c.get("asked")}


def recent_norm(rows, history):
    """What the lane should be finding in a day. The median of its recent days when the tallies have enough of them — a
    holiday week sets its own lower norm, so the December best never haunts a healthy board — else its best run, with 14
days assumed on a side that recorded no window (the first runs looked back 14; a raw best read as a day's find is a 14x
harsher norm, which fired 11 healthy lanes on 2026-12-29). Returns the norm in jobs a day, and the last day's rate."""
    days = sorted(history or {})
    if len(days) >= MIN_HISTORY:
        rates = sorted(history[day] for day in days[-HISTORY_DAYS:])
        return rates[len(rates) // 2] * len(rows), history[days[-1]] * len(rows)
    return sum(row["best"] / (row["best_days"] or cmd_sweep.FIRST_DAYS) for row in rows), None


def dried_up(rows, history=None):
    """The lane found far less than its own norm, each run over its own freshness window. The norm is its recent days: a
    seasonal lull is quiet, not broken, so one low day does not fire — the next low day does, and a collapse to almost
    nothing fires at once. A lane that never really flowed is not judged: quiet is a small board's nature, not a break."""
    norm, yesterday = recent_norm(rows, history)
    if norm < FLOW_FLOOR:
        return False
    found = sum(row["found"] / (row["days"] or cmd_sweep.FIRST_DAYS) for row in rows)
    if found < HARD * norm:
        return True
    return found < DRIED_UP * norm and yesterday is not None and yesterday < DRIED_UP * norm


def dry_message(lane, rows, history=None):
    found = sum(row["found"] for row in rows)
    days = {row["days"] for row in rows if row.get("days")}
    window = f" in a {min(days)}-day window" if len(days) == 1 else ""
    norm, _ = recent_norm(rows, history)
    if len(sorted(history or {})) >= MIN_HISTORY:
        windows = sorted(row["days"] for row in rows if row.get("days"))
        window_days = windows[len(windows) // 2] if windows else cmd_sweep.FIRST_DAYS
        return f"{lane} finds {found} jobs{window} where its last days averaged about {round(norm * window_days)}, with no error"
    best = sum(row["best"] for row in rows)
    best_days = {row["best_days"] for row in rows if row.get("best_days")}
    once = f" over {min(best_days)} days" if len(best_days) == 1 else ""
    return f"{lane} finds {found} jobs{window} where it once found {best}{once}, with no error"


def served_companies(home):
    """Companies a workspace reader already serves: a `company: <Name>` entry in an active source's serves list. Their sweep
    lane failing is expected (ws has no board for such sites) and the finding would never clear, so doctor leaves them out."""
    covered = set()
    for entry in sources.read_sources(home):
        if entry.get("active"):
            covered.update(jobs_store.name_key(part.split(":", 1)[1]) for part in entry.get("serves", [])
                           if part.lower().startswith("company:"))
    return covered


def companies(plan, past, targets, covered=()):
    """A target company whose sweep lane keeps failing is a career site that can't be read — until a workspace reader serves it
    (a `company: <Name>` entry in an active source's serves list), or until the sweep itself gives the lane up (fails past its
    retry ladder, then it looks again only every NO_SITE_HOURS): a known unreadable site is a note in repairs.md, not a new break."""
    unread = [item.company for item in plan if item.company in targets and (past.get(item.name) or {}).get("fails", 0) >= 2
              and jobs_store.name_key(item.company) not in covered
              and (past.get(item.name) or {}).get("fails", 0) <= len(cmd_sweep.RETRY_HOURS)]
    return [finding("company-sites", f"{len(unread)} career sites can't be read: {', '.join(unread[:12])}", "find each one's applicant system and add it (sources skill, Repair 3)")] if unread else []


def stages(conn, now, fit_bar):
    """Work that waits while the stage that should do it did nothing, or nearly nothing, for a day."""
    found = []
    waiting = conn.execute("SELECT COUNT(*) FROM jobs WHERE vetted_at IS NULL AND vet_tries = 0 AND status = 'new' AND fit > 0").fetchone()[0]
    read, unreadable = tally.total(conn, "read", now, 2), tally.total(conn, "unreadable", now, 2)
    if waiting > 50 and read < 50:
        found.append(finding("reading-stuck", f"{waiting} jobs wait to be read, and {read} were read since yesterday", "run jh vet --due 5 --json and look at the reasons"))
    if unreadable > 20 and unreadable > read:
        reasons = [row[0] for row in conn.execute("SELECT vet_problem FROM jobs WHERE vet_tried_at >= ? AND vet_problem IS NOT NULL GROUP BY 1 ORDER BY COUNT(*) DESC LIMIT 3", (iso(now - timedelta(days=2)),))]
        found.append(finding("reading-fails", f"{unreadable} job pages could not be read since yesterday against {read} that could: {'; '.join(reasons)}", "find which site it is, then repair its reader"))
    unjudged = conn.execute("""SELECT COUNT(*) FROM jobs WHERE vetted_at IS NOT NULL AND (work_fit IS NULL OR goal_fit IS NULL) AND freshness = 'verified_open' AND status IN ('new', 'shortlisted') AND fit >= ?""", (fit_bar,)).fetchone()[0]
    judged = tally.total(conn, "judged", now, 2)
    if unjudged > 15 and judged < 15:
        found.append(finding("judging-stuck", f"{unjudged} good jobs wait to be judged, and {judged} were judged since yesterday", "run it by hand: python3 ~/jobhuntai/scripts/judge.py WORKSPACE --limit 20; when it last ran: pots routine list"))
    if tally.total(conn, "asked:", now, 3) and not tally.total(conn, "new:", now, 2):
        found.append(finding("nothing-new", "not one new job since yesterday, from any board", "run jh sweep --minutes 5 --json and read what each board says"))
    return found


def own_sources(home, now):
    """The sources in profile/sources.toml, from what their last runs recorded."""
    state = sources.read_state(home)
    found = []
    for entry in sources.read_sources(home):
        record = state.get(entry["name"], {})
        if entry["active"] and record.get("last_error"):
            late = record.get("last_ok") is None or now - parse(record["last_ok"]) > timedelta(days=1)
            if late:
                found.append(finding(f"source-{entry['name']}", f"{entry['name']} has failed since {record.get('last_ok') or 'it was added'}: {record['last_error'][:200]}", "a sign-in that ended is the person's to renew: ask once, in the app; anything else: repair or retire it"))
    return found


def old_figures(home, now):
    """Figures from outside that the sums rest on, past their day: tax rules of a year that is over, prices nobody could fetch, what they said long ago."""
    found, today, settings = [], now.date(), prefs.load(home)
    for country, until in {"india": netpay.DEFAULT_UNTIL, **{name: rules["until"] for name, rules in netpay.ABROAD.items()}}.items():
        if today > until:
            found.append(finding(f"tax-{country}", f"the tax rules for {country} ended on {until}",
                                 "read the authority's page named in jh/net_pay_rules.toml (India: jh/netpay.py), change the figures, `year`, `checked` and `until`, and run tests/test_netpay.py"))
    fetched = {name: worth.kept(home, path).get("at") for name, path in (("exchange rates", worth.RATES_PATH), ("prices of cities", worth.COSTS_PATH))}
    found += [finding(f"old-{name}", f"the {name} are from {at}", "jh worth --refresh --json says what is wrong; the page may have changed (jh/worth.py)")
              for name, at in fetched.items() if at and now - parse(at) > timedelta(days=45)]
    if today - date.fromisoformat(worth.COSTS["checked_by_hand"]) > timedelta(days=182):
        found.append(finding("old-market-pay", "what people are paid abroad, insurance and flights in jh/living_costs.toml are half a year old", "look each up again where the file says, change them and `checked_by_hand`"))
    said = [settings[table][f"{key}_on"] for table, key in prefs.GROWS if settings[table][key] and settings[table][f"{key}_on"]]
    if said and today - date.fromisoformat(min(said)[:10]) > timedelta(days=365):
        found.append(finding("old-wishes", f"their lowest pay or what they live on was last said on {min(said)}", "ask them, in one message, whether the figures still hold (`jh prefs show`), and set them again"))
    return found


def sign_ins(conn, now, home):
    """The sites the person's browser was signed in to and no longer is. One nobody ever signed in to is not a fault."""
    found, profile = [], home / "profile" / "profile.md"
    out = re.search(r"stay out of:(.*)", profile.read_text(encoding="utf-8").lower()) if profile.exists() else None
    for site in SITES:
        if out and site in out[1]:
            continue
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (f"signed-in:{site}",)).fetchone()
        try:
            _, answer, _ = sources.run_command(sources.ws_command("setup", json.dumps({"action": "test", "source": f"chrome:{site}"})), 90)
            status = json.loads(answer).get("status")
        except (ValueError, AttributeError):
            continue  # the search server can't say: not known is not signed out
        if status == "ready":
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"signed-in:{site}", iso(now)))
        elif status == "needs_login" and row:
            found.append(finding(f"signed-out-{site}", f"{site} no longer knows the person's browser (it did on {row['value'][:10]})", "sign in again yourself (signin skill); ask the person only for what comes to their phone"))
    return found


def remembered(conn, findings, now):
    """Each finding with the day it was first seen, on how many days, and when the bot was last told, forgotten once it is gone."""
    kept = []
    for item in findings:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (f"finding:{item['id']}",)).fetchone()
        old = json.loads(row["value"]) if row else {"since": iso(now), "days": 0, "day": None, "told_at": None}
        if old["day"] != iso(now)[:10]:
            old.update(day=iso(now)[:10], days=old["days"] + 1)
        if old["told_at"] and now - parse(old["told_at"]) > timedelta(hours=WAKE_AGAIN_HOURS):
            old["told_at"] = None
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"finding:{item['id']}", json.dumps(old)))
        kept.append({**item, **{key: old[key] for key in ("since", "days", "told_at")}})
    names = [f"finding:{item['id']}" for item in findings]
    conn.execute(f"DELETE FROM meta WHERE key LIKE 'finding:%' AND key NOT IN ({', '.join('?' for _ in names)})", names)
    return kept


def counts(conn, now):
    """The last seven days, stage by stage, for the report and the app."""
    return {stage.rstrip(":"): {"today": tally.total(conn, stage, now, 1), "week": tally.total(conn, stage, now, 7)} for stage in ("asked:", "found:", "new:", "failed:", "read", "unreadable", "judged")}


def register(commands, common):
    doctor = commands.add_parser("doctor", parents=[common], help="check that every board is searched and every stage moves; say what to repair")
    doctor.add_argument("--wake", action="store_true", help="wake the bot with new findings (each at most once a day)")
    doctor.set_defaults(handler=cmd_doctor)
