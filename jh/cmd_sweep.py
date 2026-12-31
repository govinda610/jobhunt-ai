"""`jh sweep`: search every board for every wanted role in every wanted place, and read each target company's whole career
site, several times a day. jh/searches.py says what to search; the `searches` table remembers when each last ran, so a
sweep does what is due, the longest waiting first, until its time is up, and the next one goes on from there.

One lane per board: a board is asked one thing at a time, and all boards work at once."""

import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

from jh import jobs_store as store
from jh import searches, sources, tally, wsparse
from jh.cmd_scan import acquire_scan_lock, job_columns
from jh.shared import open_db, require_workspace
from jh.timeutil import iso, parse, utc_now
from jh.vetting import rescore_if_changed, score_job, scoring_inputs

FIRST_DAYS, MOST_DAYS = 14, 30     # how far back the first run of a search looks; no board goes further than the second
WAY_OUT = Path(os.environ.get("JH_WAY_OUT", "/run/wsm-way-out"))
MORE_BEHIND = 10                   # a page with this many jobs we had not seen in this search may have another behind it (a page is 20 to 50 jobs)
RETRY_HOURS = (1, 6, 24)           # after one failure, two, more
BLOCKED = re.compile(r"blocked|bot check|HTTP 403", re.IGNORECASE)  # the site refused the server's address
NO_SITE_HOURS = 14 * 24            # a company with no career site that can be read, and none of its jobs on LinkedIn
PAUSE = float(os.environ.get("JH_SWEEP_PAUSE", 1))  # seconds between two searches on one board
AT_ONCE = 8                        # boards asked at the same time: the server also has the app to serve
LANES_FIRST = ("linkedin_guest", "company-0", "company-1", "company-2", "naukri", "indeed")  # the richest get their turn first
WRITING = threading.Lock()


def cmd_sweep(args):
    home = require_workspace(args)
    lock = acquire_scan_lock(home, "sweep.lock")
    if lock is None:
        return {"skipped": "a sweep is already running"}
    with lock:
        now = utc_now()
        rescore_if_changed(home, now)
        search, groups = scoring_inputs(home)
        waiting = due(home, whole_plan(home, search), now, args.lane, args.all)
        if getattr(args, "name", None):
            want = args.name.lower()
            waiting = [item for item in waiting if want in item.name.lower()]
        if args.dry_run:
            return {"due": len(waiting), "lanes": per_lane(waiting), "names": [item.name for item in waiting[:20]]}
        report = {"due": len(waiting), "done": 0, "found": 0, "fits": 0, "new": 0, "failed": []}
        until = time.monotonic() + args.minutes * 60
        lanes = {}
        for item in waiting:
            lanes.setdefault(item.lane, []).append(item)
        first = sorted(lanes, key=lambda name: (LANES_FIRST.index(name) if name in LANES_FIRST else len(LANES_FIRST), -len(lanes[name])))
        with ThreadPoolExecutor(AT_ONCE) as pool:
            for result in pool.map(lambda name: work_lane(home, lanes[name], search, groups, until), first):
                for key in ("done", "found", "fits", "new"):
                    report[key] += result[key]
                report["failed"] += result["failed"]
        report["left"] = len(waiting) - report["done"]
        return report


def per_lane(items):
    counts = {}
    for item in items:
        counts[item.lane] = counts.get(item.lane, 0) + 1
    return counts


def whole_plan(home, search):
    """The searches for this person: their target companies, then the ones they watch and the employers ws can read whole.
    A company they never want to see is not read."""
    with open_db(home) as conn:
        never = {store.name_key(row["name"]) for row in conn.execute("SELECT name FROM companies WHERE never")}
    return searches.plan(search, [name for name in companies_of(home, "target") if store.name_key(name) not in never], [name for name in (*companies_of(home, "watching"), *searches.known_boards()) if store.name_key(name) not in never])


def companies_of(home, tier):
    with open_db(home) as conn:
        return [row["name"] for row in conn.execute("SELECT name FROM companies WHERE tier = ? ORDER BY name", (tier,))]


def home_line_is_up():
    """Whether the search server can leave through one of the person's own devices now: a phone or computer over Tailscale (its
    deploy/egress/tailscale-exit.sh keeps WAY_OUT while one works), or their Mac's tunnel (JH_HOME_EXIT_PORT, home-exit.sh)."""
    if WAY_OUT.exists():
        return True
    port = os.environ.get("JH_HOME_EXIT_PORT")
    table = Path("/proc/net/tcp")
    return bool(port) and table.exists() and f":{int(port):04X} 00000000:0000 0A" in table.read_text()


def due(home, items, now, lane=None, everything=False):
    """The searches whose turn it is: never run first, then the longest waiting. One that failed waits before it is asked again;
    one the site blocked is asked in the next run while the person's own connection is there to carry it."""
    with open_db(home) as conn:
        past = {row["name"]: dict(row) for row in conn.execute("SELECT * FROM searches")}

    def waited(item):
        row = past.get(item.name)
        return timedelta(days=3650) if row is None or row["last_at"] is None else now - parse(row["last_at"])

    home_line = home_line_is_up()

    def is_due(item):
        fails, error = past.get(item.name, {}).get("fails", 0), past.get(item.name, {}).get("error")
        if 0 < fails <= 2 * len(RETRY_HOURS) and home_line and BLOCKED.search(error or ""):  # after that this line is refused too
            return True
        hours = RETRY_HOURS[min(fails, len(RETRY_HOURS)) - 1] if fails else item.every
        if item.company and fails > len(RETRY_HOURS):
            hours = NO_SITE_HOURS
        return everything or waited(item) >= timedelta(hours=hours)

    return sorted((item for item in items if (lane is None or item.lane.startswith(lane)) and is_due(item)), key=waited, reverse=True)


def work_lane(home, items, search, groups, until):
    report = {"done": 0, "found": 0, "fits": 0, "new": 0, "failed": []}
    for item in items:
        if time.monotonic() > until:
            break
        days = days_back(home, item)
        jobs, error = ask(home, item, search, days)
        kept = [job for job in jobs if searches.fits_a_role(job["title"], search, groups)
                or (item.company and searches.LAB_TITLE in job["title"].lower())]
        new = keep(home, item, kept, len(jobs), error, search, groups, days)
        report["done"] += 1
        report["found"] += len(jobs)
        report["fits"] += len(kept)
        report["new"] += new
        if error:
            report["failed"].append({"name": item.name, "error": error})
        time.sleep(PAUSE)
    return report


def ask(home, item, search, days):
    """(jobs, error). A page that brings enough is followed by the next one; a company whose board can't be read is looked up on LinkedIn."""
    found = {}
    for page in range(1, item.pages + 1):
        extra = [*(["--days", str(days)] if days else []), *(["--page", str(page)] if page > 1 else [])]
        jobs, error = run(["jobs", *item.args, *extra])
        fresh = {job["url"]: job for job in jobs if job["url"] not in found}
        found.update(fresh)
        if error or len(fresh) < MORE_BEHIND:
            break
    if item.company and not found:
        jobs, second = run(["jobs", *searches.beside_board(item.company, search["roles"])])
        found = {job["url"]: job for job in jobs if job["company"] and store.same_company(job["company"], item.company)}
        error = None if found else error or second
    return [*found.values()], None if found else error


def run(args):
    code, output, problem = sources.run_command(sources.ws_command(*args))
    if code != 0:
        return [], (problem.strip() or f"ws exited {code}")[:300]
    parsed = wsparse.parse_ws_output(output)
    refused = next((line for line in parsed["warnings"] if line.startswith("LOGIN NEEDED")), None) or failure_in(output)
    return parsed["jobs"], None if parsed["jobs"] else refused


def failure_in(output):
    """ws answers 0 when a board failed and says so in its first line: `sources: naukri: failed (blocked: ...)`."""
    first = output.split("\n", 1)[0]
    return first.split(": ", 1)[1][:300] if "failed (" in first else None


def days_back(home, item):
    """Since the search last worked, and a day more for boards that show jobs late."""
    if not item.days:
        return 0
    with open_db(home) as conn:
        row = conn.execute("SELECT last_ok FROM searches WHERE name = ?", (item.name,)).fetchone()
    if row is None or row["last_ok"] is None:
        return FIRST_DAYS
    # The window never shrinks below the board's floor (4 days, weekly posters say more): a fresh run over a narrow
    # window reads a quiet week as "nothing new" and dries the lane on paper.
    return min(MOST_DAYS, max(getattr(item, "floor", 0) or 4, (utc_now() - parse(row["last_ok"])).days + 2))


def keep(home, item, jobs, found, error, search, groups, days):
    """Store the jobs, score the new ones, and note how the search went — with the freshness window this run used, so
    doctor compares runs over their own windows. Returns how many were new."""
    now, new = utc_now(), 0
    source = "company-site" if item.company else item.lane
    window = days or None  # a company's board reads everything: no window to compare
    with WRITING:
        for job in jobs:  # a short transaction each: the bot's own commands get their turn
            with open_db(home) as conn:
                job_id, created = store.upsert_job(conn, job["url"], title=job["title"], company=item.company or job["company"] or None, source=source, **job_columns(job))
                if created:
                    new += 1
                    score_job(conn, job_id, search, now, groups)
        with open_db(home) as conn:
            conn.execute(
                """INSERT INTO searches (name, lane, last_at, last_ok, found, fits, new, best, fails, error, days, best_days) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT (name) DO UPDATE SET lane = excluded.lane, last_at = excluded.last_at, last_ok = COALESCE(excluded.last_ok, last_ok), found = excluded.found,
                     fits = excluded.fits, new = excluded.new, best = MAX(best, excluded.best), days = excluded.days,
                     best_days = CASE WHEN excluded.best > best THEN excluded.days ELSE best_days END,
                     fails = CASE WHEN excluded.error IS NULL THEN 0 ELSE fails + 1 END, error = excluded.error""",
                (item.name, item.lane, iso(now), None if error else iso(now), found, len(jobs), new, found, 1 if error else 0, error, window, window))
            tally.add(conn, now, **{f"found:{source}": found, f"new:{source}": new, f"failed:{source}": 1 if error else 0, f"asked:{source}": 1})
    return new


def register(commands, common):
    sweep = commands.add_parser("sweep", parents=[common], help="search every board for every role and place, and every target company's career site")
    sweep.add_argument("--minutes", type=float, default=50, help="stop starting new searches after this long (default 50)")
    sweep.add_argument("--lane", metavar="BOARD", help="only this board, or `company` for the career sites")
    sweep.add_argument("--name", metavar="NAME", help="only searches whose name contains this (case-insensitive), e.g. one company's lane")
    sweep.add_argument("--all", action="store_true", help="every search, due or not")
    sweep.add_argument("--dry-run", action="store_true", help="say what is due; search nothing")
    sweep.set_defaults(handler=cmd_sweep)
