"""Tests for `jh sweep` (every role, place and board; whole career sites), the reading queue that a broken page can't block, and
`jh doctor`. Through the real CLI with a fake `ws` that answers from files named after the board or company."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from unittest import mock

from jh import cmd_sweep, prefs, searches
from jh.searches import Search
from jh.timeutil import iso, utc_now

REPO = Path(__file__).resolve().parent.parent
# $FAKE/<board> or $FAKE/company-<name>; page N of a board is <board>.N; read-<last URL segment> for one posting
FAKE_WS = """#!/bin/sh
echo "$*" >> "$FAKE/calls"
echo "$WS_MAX_CHARS" >> "$FAKE/limit"
board=""; page=""; company=""; url=""; all="$*"
while [ $# -gt 0 ]; do case "$1" in --sources) board="$2";; --page) page=".$2";; --company) company="$2";; --url) url="$2";; esac; shift; done
if [ -n "$url" ]; then f="$FAKE/read-$(basename "$url")"; elif [ -n "$company" ]; then f="$FAKE/company-$company"; else f="$FAKE/$board$page"; fi
[ -f "$f" ] || { case "$f" in *read-*) echo "ws: HTTP 500" >&2; exit 1;; esac; echo "sources: $board: 0"; exit 0; }
cat "$f"
"""
PREFS = """timezone = "Asia/Kolkata"
approvers = []
[search]
roles = ["AI Engineer", "Applied Scientist"]
skills = ["PyTorch"]
locations = ["Pune"]
countries = ["SG"]
"""


def rows(board, titles, company="Acme"):
    return f"sources: {board}: {len(titles)}\n\n== {board} ==\n" + "\n".join(f"{title} · {company} · Pune · 2 days ago · https://{board}.test/{n}" for n, title in enumerate(titles)) + "\n"


class SweepCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home, self.fake = Path(tmp.name) / "home", Path(tmp.name) / "fake"
        self.fake.mkdir()
        for name, body in (("ws", FAKE_WS), ("wake", '#!/bin/sh\necho "$*" >> "$FAKE/wakes"\n')):
            (self.fake / name).write_text(body)
            (self.fake / name).chmod(0o755)
        self.jh("init")
        (self.home / "profile" / "preferences.toml").write_text(PREFS)

    def jh(self, *args, code=0):
        env = {**{k: v for k, v in os.environ.items() if not k.startswith("JH_")}, "JH_HOME": str(self.home), "JH_WS": str(self.fake / "ws"), "JH_WAKE_CMD": str(self.fake / "wake"), "FAKE": str(self.fake),
               "JH_KNOWN_BOARDS": os.devnull, "JH_SWEEP_PAUSE": "0"}
        done = subprocess.run([sys.executable, "-m", "jh.cli", *args, "--json"], cwd=REPO, env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return json.loads(done.stdout)

    def sql(self, text, *values):
        with closing(sqlite3.connect(self.home / "jh.db")) as conn, conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(text, values)]

    def calls(self):
        path = self.fake / "calls"
        return path.read_text().splitlines() if path.exists() else []

    def board(self, name, titles, **more):
        (self.fake / name).write_text(rows(name.split(".")[0], titles, **more))


class PlanTests(unittest.TestCase):
    search = {**prefs.DEFAULTS["search"], "roles": ["AI Engineer", "Applied Scientist"], "skills": ["PyTorch", "RAG"], "locations": ["Pune", "Mumbai"], "countries": ["SG", "India"]}

    def test_every_role_in_every_place_on_the_boards_that_serve_it(self):
        plan = searches.plan(self.search, ["OpenAI"])
        names = [item.name for item in plan]
        self.assertEqual(len(names), len(set(names)))
        for name in ("linkedin_guest: AI Engineer in Pune, India", "linkedin_guest: Applied Scientist in Mumbai, India", "indeed: AI Engineer in Mumbai", "naukri: AI Engineer in Pune", "naukri: AI Engineer in Mumbai",
                     "linkedin_guest: AI Engineer remote in India", "linkedin_guest: AI Engineer in Singapore", "company: OpenAI"):
            self.assertIn(name, names)

    def test_remotive_is_not_planned(self):
        """Remotive's public API serves an 11-job teaser (2026-12-29) — 18 searches never found one job."""
        names = [item.lane for item in searches.plan(self.search, [])]
        self.assertNotIn("remotive", names)

    def test_shine_is_not_planned(self):
        """ws's shine reader is blocked (HTTP 403 on all 18 searches, 2026-12-31) while shine's own SEO pages serve a plain
        client: coverage moved to the workspace reader shine-seo (sources/shine.py), so the lane would only fail."""
        names = [item.lane for item in searches.plan(self.search, [])]
        self.assertNotIn("shine", names)

    def test_indeed_takes_four_pages_in_india(self):
        """Indeed serves only ~50 jobs a page to anonymous readers (2026-12-28), so the sweep must page."""
        plan = searches.plan(self.search, [])
        indeed = [item for item in plan if item.lane == "indeed"]
        self.assertTrue(indeed)
        for item in indeed:
            self.assertEqual(item.pages, 4, item.name)

    def test_titles_that_fit(self):
        for title in ("Senior AI/ML Developer", "GenAI Engineer - RAG", "Applied Scientist II", "Lead PyTorch Developer", "AIML Cloud Developer"):
            self.assertTrue(searches.fits_a_role(title, self.search), title)
        for title in ("Accountant", "Software Engineer", "Account Executive, AI", "AI Engineer Intern", "Mechanical Engineer"):
            self.assertFalse(searches.fits_a_role(title, self.search), title)


class DryRateTests(SweepCase):
    """Doctor's 'dry' judges a lane against its recent days, not its December best: a holiday week is quiet, not broken.
    Each run is compared over its own freshness window (2026-12-28), and a best recorded before windows were kept is read
    as the 14-day find it was, not as a day's find (2026-12-29)."""

    def setUp(self):
        super().setUp()
        (self.home / "profile" / "preferences.toml").write_text(
            'timezone = "Asia/Kolkata"\napprovers = []\n[search]\nroles = ["AI Engineer"]\nskills = ["PyTorch"]\nlocations = ["Pune"]\nremote_ok = true\n')

    def test_windows_are_recorded_and_a_quiet_weekly_board_is_not_dry(self):
        self.board("weworkremotely", ["AI Engineer", "Senior AI Engineer"])
        self.jh("sweep", "--lane", "weworkremotely")
        row = self.sql("SELECT * FROM searches WHERE name = 'weworkremotely: AI Engineer'")[0]
        self.assertEqual(row["days"], 14)            # first run: FIRST_DAYS
        self.assertEqual((row["best"], row["best_days"]), (2, 14))
        self.board("weworkremotely", ["AI Engineer"])
        self.jh("sweep", "--lane", "weworkremotely", "--all")
        row = self.sql("SELECT * FROM searches WHERE name = 'weworkremotely: AI Engineer'")[0]
        self.assertEqual(row["found"], 1)
        self.assertGreaterEqual(row["days"], 7)      # the board's floor, not 2 days since the last run
        self.assertEqual((row["best"], row["best_days"]), (2, 14))  # the best keeps the window it was found in
        report = self.jh("doctor")
        self.assertEqual([f for f in report["findings"] if f["id"].startswith("dry-")], [])

    def test_a_genuinely_dry_board_still_fires(self):
        from jh import cmd_doctor
        dry = [{"found": 0, "days": 10, "best": 150, "best_days": 14}, {"found": 0, "days": 10, "best": 120, "best_days": 14}]
        self.assertTrue(cmd_doctor.dried_up(dry))
        healthy = [{"found": 40, "days": 10, "best": 150, "best_days": 14}, {"found": 30, "days": 10, "best": 120, "best_days": 14}]
        self.assertFalse(cmd_doctor.dried_up(healthy))

    def test_without_recorded_windows_the_best_is_read_as_a_14_day_find(self):
        """Rows written before windows were recorded: 14 days assumed on both sides. Reading a windowless best as a day's
        find — what the code did before 2026-12-29 — is a 14x harsher norm that fired 11 healthy lanes at once."""
        from jh import cmd_doctor
        self.assertTrue(cmd_doctor.dried_up([{"found": 2, "days": None, "best": 300, "best_days": None}]))
        self.assertFalse(cmd_doctor.dried_up([{"found": 300, "days": 14, "best": 300, "best_days": None}]))

    def test_a_lane_matching_its_recent_days_is_healthy_under_its_december_best(self):
        """The norm is the median of the recent tallies: a holiday week sets its own lower norm."""
        from jh import cmd_doctor
        rows = [{"found": 25, "days": 4, "best": 200, "best_days": 14}] * 4
        history = {"2026-12-24": 1.25, "2026-12-25": 1.5, "2026-12-26": 1.75}  # one search's find-rate a day (6 a day for the lane)
        self.assertFalse(cmd_doctor.dried_up(rows, history))

    def test_a_dip_below_the_norm_fires_only_on_the_second_low_day(self):
        """One quiet day is seasonal; the same lowness the next day is a finding."""
        from jh import cmd_doctor
        rows = [{"found": 2, "days": 4, "best": 80, "best_days": 14}] * 4  # 2 jobs a day for the lane, norm 5 a search
        holding = {"2026-12-26": 5.0, "2026-12-27": 5.0, "2026-12-28": 0.5}   # yesterday low too: fires
        passing = {"2026-12-26": 5.0, "2026-12-27": 5.0, "2026-12-28": 6.0}   # yesterday normal: quiet
        self.assertFalse(cmd_doctor.dried_up(rows, passing))
        self.assertTrue(cmd_doctor.dried_up(rows, holding))

    def test_a_collapse_to_almost_nothing_fires_at_once(self):
        from jh import cmd_doctor
        rows = [{"found": 0, "days": 4, "best": 80, "best_days": 14}] * 4
        history = {"2026-12-26": 5.0, "2026-12-27": 5.0, "2026-12-28": 5.0}  # yesterday was healthy; 0 is under 5% of 20
        self.assertTrue(cmd_doctor.dried_up(rows, history))

    def test_a_lane_that_never_really_flowed_is_not_called_dry(self):
        """jobup finds a handful of AI jobs a month for this person: quiet weeks are its nature, not a break (2026-12-29)."""
        from jh import cmd_doctor
        rows = [{"found": 0, "days": 4, "best": 1, "best_days": None}] * 13
        self.assertFalse(cmd_doctor.dried_up(rows))
        history = {"2026-12-26": 0.05, "2026-12-27": 0.05, "2026-12-28": 0.05}  # ~0.65 jobs a day for the lane
        self.assertFalse(cmd_doctor.dried_up(rows, history))

    def test_a_day_that_asks_and_finds_zero_is_a_zero_not_a_crash(self):
        """Tallies leave zeros out, so a day a lane ran and found nothing has asked but no found row (crashed doctor on
        2026-12-29 until this was fixed)."""
        from datetime import timedelta
        from jh import cmd_doctor
        from jh.timeutil import iso, utc_now
        now = utc_now()
        yesterday, older = iso(now - timedelta(days=1))[:10], iso(now - timedelta(days=2))[:10]
        self.sql("INSERT INTO tallies VALUES (?, 'asked:jobup', 18)", yesterday)
        self.sql("INSERT INTO tallies VALUES (?, 'asked:jobup', 36)", older)
        self.sql("INSERT INTO tallies VALUES (?, 'found:jobup', 26)", older)
        rows = [{"found": 0, "days": 4, "best": 1, "best_days": None}] * 18
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            history = cmd_doctor.lane_history(conn, "jobup", rows, now)
        self.assertEqual(history[yesterday], 0.0)
        self.assertFalse(cmd_doctor.dried_up(rows, history))


class SweepTests(SweepCase):
    def test_the_window_never_shrinks_below_four_days(self):
        """A board that posts weekly must not be windowed to 2 days just because yesterday's run succeeded."""
        from datetime import timedelta
        from jh.cmd_sweep import days_back
        from jh.searches import Board
        with closing(sqlite3.connect(self.home / "jh.db")) as conn, conn:
            conn.execute("INSERT INTO searches (name, lane, last_ok) VALUES (?, ?, ?)",
                         ("weworkremotely: AI Engineer", "weworkremotely", iso(utc_now() - timedelta(hours=2))))
        item = Search("weworkremotely: AI Engineer", "weworkremotely", ["AI Engineer", "--sources", "weworkremotely"], 1, 12)
        self.assertEqual(days_back(self.home, item), 4)

    def test_the_window_honours_the_board_floor(self):
        """A board that posts weekly says so: its window never shrinks below its floor."""
        from datetime import timedelta
        from jh.cmd_sweep import days_back
        with closing(sqlite3.connect(self.home / "jh.db")) as conn, conn:
            conn.execute("INSERT INTO searches (name, lane, last_ok) VALUES (?, ?, ?)",
                         ("weworkremotely: AI Engineer", "weworkremotely", iso(utc_now() - timedelta(hours=2))))
        item = Search("weworkremotely: AI Engineer", "weworkremotely", ["AI Engineer", "--sources", "weworkremotely"], 1, 12, 14, None, 10)
        self.assertEqual(days_back(self.home, item), 10)

    def test_weekly_boards_are_planned_with_a_wide_floor(self):
        """WWR and WorkingNomads post weekly or slower: a 2-4 day look reads as empty and dries the lane on paper."""
        search = {**prefs.DEFAULTS["search"], "roles": ["AI Engineer"], "skills": ["PyTorch"], "locations": ["Pune"], "remote_ok": True}
        plan = searches.plan(search, [])
        for lane in ("weworkremotely", "workingnomads"):
            items = [item for item in plan if item.lane == lane]
            self.assertTrue(items, lane)
            for item in items:
                self.assertGreaterEqual(item.floor, 7, item.name)

    def test_jobs_are_kept_once_and_only_the_fitting_ones(self):
        self.board("linkedin_guest", ["AI Engineer", "Plumber"])
        self.board("naukri", ["AI Engineer"])  # the same job on another board
        report = self.jh("sweep")
        self.assertEqual(report["left"], 0)
        jobs = self.sql("SELECT title, sources, fit FROM jobs")
        self.assertEqual([job["title"] for job in jobs], ["AI Engineer"])
        self.assertEqual(set(jobs[0]["sources"].split(",")), {"linkedin_guest", "naukri"})
        self.assertIsNotNone(jobs[0]["fit"])

    def test_a_company_they_never_want_to_see_is_not_read_and_its_jobs_never_show(self):
        (self.fake / "boards.txt").write_text("Acme\nGlobex\n")
        self.jh("company", "add", "Acme", "--tier", "target")
        self.jh("company", "set", "Acme", "never=1")
        self.board("linkedin_guest", ["AI Engineer"], company="Acme Pvt Ltd")
        with mock.patch.dict(os.environ, {"JH_KNOWN_BOARDS": str(self.fake / "boards.txt")}):
            plan = [item.company for item in cmd_sweep.whole_plan(self.home, prefs.scoring(prefs.load(self.home))) if item.company]
        self.assertEqual(plan, ["Globex"])
        self.jh("sweep", "--lane", "linkedin")
        self.assertEqual([job["fit"] for job in self.sql("SELECT fit FROM jobs")], [0])
        self.jh("company", "set", "Acme", "never=0")
        self.assertGreater(self.sql("SELECT fit FROM jobs")[0]["fit"], 0)
        self.assertIn("company: Acme", [item.name for item in cmd_sweep.whole_plan(self.home, prefs.scoring(prefs.load(self.home)))])

    def test_a_full_page_is_followed_by_the_next(self):
        self.board("naukri", [f"AI Engineer {n}" for n in range(20)])  # Naukri shows 20 a page
        (self.fake / "naukri.2").write_text(rows("naukri", ["Lead AI Engineer"]).replace("naukri.test/0", "naukri.test/behind"))
        self.jh("sweep", "--lane", "naukri")
        self.assertIn("--sort relevance", self.calls()[0])
        self.assertIn("Lead AI Engineer", [job["title"] for job in self.sql("SELECT title FROM jobs")])

    def test_ws_is_asked_not_to_shorten_its_answer(self):
        self.jh("sweep", "--lane", "naukri")
        self.assertGreater(int((self.fake / "limit").read_text().split()[0]), 1_000_000)

    def test_a_search_runs_again_only_when_it_is_due(self):
        self.jh("sweep")
        before = len(self.calls())
        self.assertEqual(self.jh("sweep")["due"], 0)
        self.sql("UPDATE searches SET last_at = ?, last_ok = ? WHERE lane = 'naukri'", iso(utc_now() - timedelta(hours=13)), iso(utc_now() - timedelta(hours=13)))
        self.assertEqual(self.jh("sweep")["due"], 2)
        self.assertIn("--days 4", self.calls()[before])  # window floor: 13h since last_ok would give 2 days, but never below 4

    def test_a_board_that_fails_is_reported_and_asked_again_soon(self):
        (self.fake / "naukri").write_text("sources: naukri: failed (blocked: HTTP 403)\n\n")
        report = self.jh("sweep", "--lane", "naukri")
        self.assertIn("HTTP 403", report["failed"][0]["error"])
        self.assertEqual(self.jh("sweep", "--lane", "naukri")["due"], 0)
        self.sql("UPDATE searches SET last_at = ?", iso(utc_now() - timedelta(hours=2)))
        self.assertEqual(self.jh("sweep", "--lane", "naukri")["due"], 2)

    def test_a_blocked_search_is_asked_again_once_the_persons_own_line_is_there(self):
        (self.fake / "naukri").write_text("sources: naukri: failed (blocked: HTTP 403)\n\n")
        self.jh("sweep", "--lane", "naukri")
        items = cmd_sweep.whole_plan(self.home, cmd_sweep.scoring_inputs(self.home)[0])
        for up, asked in ((False, 0), (True, 2)):
            with mock.patch.object(cmd_sweep, "home_line_is_up", return_value=up):
                self.assertEqual(len(cmd_sweep.due(self.home, items, utc_now(), lane="naukri")), asked)
        self.sql("UPDATE searches SET fails = 7")
        with mock.patch.object(cmd_sweep, "home_line_is_up", return_value=True):
            self.assertEqual(cmd_sweep.due(self.home, items, utc_now(), lane="naukri"), [])

    def test_a_target_companys_whole_site_and_linkedin_when_it_has_none(self):
        self.jh("company", "add", "Lab", "--tier", "target")
        self.jh("company", "add", "Nosite", "--tier", "target")
        (self.fake / "company-Lab").write_text("Lab: 3 jobs on its own board\n\nMember of Technical Staff · Lab · Pune · https://lab.test/1\nAI Engineer · Lab · Pune · https://lab.test/2\nCook · Lab · Pune · https://lab.test/3\n")
        (self.fake / "linkedin_guest").write_text(rows("linkedin_guest", ["AI Engineer"], company="Nosite") + "AI Engineer · Another · Pune · https://linkedin_guest.test/9\n")
        self.jh("sweep", "--lane", "company")
        jobs = self.sql("SELECT j.title, c.name, j.sources FROM jobs j JOIN companies c ON c.id = j.company_id ORDER BY c.name, j.title")
        self.assertEqual([(job["name"], job["title"]) for job in jobs], [("Lab", "AI Engineer"), ("Lab", "Member of Technical Staff"), ("Nosite", "AI Engineer")])

    def test_a_single_company_lane_can_be_run_by_name(self):
        """A targeted repair runs one company's lane without waiting for the sweep to reach it in the queue."""
        self.jh("company", "add", "Tesla", "--tier", "target")
        (self.fake / "company-Tesla").write_text("Tesla: 2 jobs\n\nAI Engineer · Tesla · Pune · https://tesla.test/1\nApplied Scientist · Tesla · Pune · https://tesla.test/2\n")
        dry = self.jh("sweep", "--lane", "company", "--name", "tesla", "--dry-run")
        self.assertEqual(dry["names"], ["company: Tesla"])
        report = self.jh("sweep", "--lane", "company", "--name", "Tesla")
        self.assertEqual(report["done"], 1)
        self.assertEqual(self.sql("SELECT COUNT(*) c FROM jobs")[0]["c"], 2)
        self.assertEqual(self.sql("SELECT fails FROM searches WHERE name = 'company: Tesla'")[0]["fails"], 0)


class ReadingQueueTests(SweepCase):
    def add(self, name, url=None):
        return self.jh("add", url or f"https://jobs.test/{name}", "--title", f"AI Engineer {name}", "--company", "Acme")["id"]

    def test_pages_that_cannot_be_read_do_not_block_the_rest(self):
        broken = [self.add(f"broken{n}") for n in range(3)]
        good = self.add("good")
        (self.fake / "read-good").write_text("AI Engineer good · Acme · Pune\nurl: https://jobs.test/good\n\n" + "You will build agents with PyTorch. " * 40)
        self.sql("UPDATE jobs SET fit = 90 WHERE id != ?", good)
        self.sql("UPDATE jobs SET fit = 40 WHERE id = ?", good)
        self.assertEqual(self.jh("vet", "--due", "3")["unreadable"], 3)
        self.assertEqual([item["id"] for item in self.jh("vet", "--due", "3")["results"]], [good])
        rows = self.sql("SELECT id, vet_tries, vet_problem FROM jobs WHERE vet_tries > 0")
        self.assertEqual(({row["id"] for row in rows}, rows[0]["vet_problem"]), (set(broken), "ws: HTTP 500"))
        self.sql("UPDATE jobs SET vet_tried_at = ? WHERE id = ?", iso(utc_now() - timedelta(days=2)), broken[0])
        self.assertEqual([item["id"] for item in self.jh("vet", "--due", "3")["results"]], [broken[0]])

    def test_a_linkedin_post_is_its_own_posting(self):
        post = self.add("post", "https://www.linkedin.com/in/someone?post=we-are-hiring-ai-engineers")
        self.sql("UPDATE jobs SET description = ? WHERE id = ?", "We are hiring AI engineers in Pune for our agents team. Send me your CV. " * 3, post)
        result = self.jh("vet", str(post))
        self.assertEqual((result["freshness"], result["where"]), ("verified_open", "post"))
        self.sql("UPDATE jobs SET first_seen = '2020-01-01T00:00:00Z'")
        self.assertEqual(self.jh("vet", str(post))["freshness"], "likely_closed")

    def test_a_long_description_with_the_word_expired_is_not_a_closed_job(self):
        job = self.add("long")
        (self.fake / "read-long").write_text("AI Engineer · Acme · Pune\n\n" + "You will build agents. " * 80 + "You renew expired certificates and fix 404 pages.")
        self.assertNotEqual(self.jh("vet", str(job))["freshness"], "closed")


class NetworkTests(SweepCase):
    def test_connections_where_the_jobs_are_come_first_one_a_company(self):
        job = self.jh("add", "https://jobs.test/1", "--title", "AI Engineer", "--company", "Acme")["id"]
        lonely = self.jh("add", "https://jobs.test/2", "--title", "AI Engineer", "--company", "Nobody Inc")["id"]
        self.sql("UPDATE jobs SET fit = 80")
        self.jh("contact", "add", "Asha Verma", "--company", "Acme", "--title", "Accountant", "--connected", "yes", "--profile-url", "https://www.linkedin.com/in/asha")
        lead = self.jh("contact", "add", "Dev Pillai", "--company", "Acme", "--title", "Head of Data Science", "--connected", "yes", "--profile-url", "https://www.linkedin.com/in/dev")["id"]
        self.jh("contact", "add", "Not Connected", "--company", "Acme", "--title", "Recruiter", "--connected", "no", "--profile-url", "https://www.linkedin.com/in/nc")
        plan = self.jh("network")
        self.assertEqual([(item["contact"], item["job"], item["kind"]) for item in plan["write_to"]], [(lead, job, "referral_ask")])
        self.assertEqual([item["job"] for item in plan["nobody_known"]], [lonely])
        self.sql("INSERT INTO events (kind, direction, target, state, created_at) VALUES ('referral_ask', 'out', 'contact:' || ?, 'proposed', ?)", lead, iso(utc_now()))
        self.assertEqual(self.jh("network")["write_to"], [])


class DoctorTests(SweepCase):
    def findings(self, *args):
        return {item["id"]: item for item in self.jh("doctor", *args)["findings"]}

    def test_a_board_that_dries_up_without_an_error_is_found(self):
        (self.home / "profile" / "preferences.toml").write_text(PREFS.replace('["Pune"]', '["Pune", "Mumbai"]'))
        self.board("naukri", [f"AI Engineer {n}" for n in range(30)])
        self.board("indeed", [f"AI Engineer {n}" for n in range(30)])
        self.jh("sweep")
        self.sql("UPDATE searches SET last_at = '2026-01-01T00:00:00Z'")
        (self.fake / "indeed").unlink()
        self.jh("sweep")
        found = self.findings()
        self.assertIn("indeed finds 0 jobs", found["dry-indeed"]["what"])
        self.assertIn("where it once found 120", found["dry-indeed"]["what"])
        self.assertNotIn("dry-naukri", found)

    def test_a_queue_that_does_not_move_is_found_and_told_once_a_day(self):
        with closing(sqlite3.connect(self.home / "jh.db")) as conn, conn:
            conn.executemany("INSERT INTO jobs (canonical_url, title, first_seen, last_seen, fit) VALUES (?, 'AI Engineer', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z', 50)", [(f"https://x.test/{n}",) for n in range(60)])
        self.assertIn("reading-stuck", self.findings("--wake"))
        self.assertIn("60 jobs wait to be read", (self.fake / "wakes").read_text())
        self.findings("--wake")
        self.assertEqual((self.fake / "wakes").read_text().count("reading-stuck"), 1)
        self.sql("UPDATE jobs SET vetted_at = first_seen")
        self.assertNotIn("reading-stuck", self.findings())

    def test_a_failing_board_and_missing_companies(self):
        (self.fake / "naukri").write_text("sources: naukri: failed (blocked: HTTP 403)\n\n")
        self.jh("sweep")
        found = self.findings()
        self.assertIn("HTTP 403", found["failing-naukri"]["what"])
        self.assertIn("no-companies", found)

    def test_company_sites_finding_spares_reader_served_and_given_up_lanes(self):
        """A target whose career site a workspace reader serves is covered (Gnani/Soket/Chariot/Shodh, 2026-12-30), and a lane
        the sweep gave up on (fails past its retry ladder) is a known unreadable site, not a fresh break."""
        for name in ("Nosite", "Covered", "Worn"):
            self.jh("company", "add", name, "--tier", "target")
        self.jh("source", "add", "covered-reader", "--kind", "script", "--command", "echo x", "--serves", "company: Covered")
        for name, fails in (("Nosite", 2), ("Covered", 2), ("Worn", len(cmd_sweep.RETRY_HOURS) + 1)):
            self.sql("INSERT INTO searches (name, lane, last_at, fails, error) VALUES (?, 'company-0', ?, ?, 'ws exited 1')",
                     f"company: {name}", iso(utc_now()), fails)
        found = self.findings()
        self.assertEqual(found["company-sites"]["what"], "1 career sites can't be read: Nosite")


if __name__ == "__main__":
    unittest.main()
