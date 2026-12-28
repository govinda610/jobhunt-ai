"""Tests for contacts (`jh contact ...`), run through the real CLI."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

LINKEDIN_CSV = """Notes:
"When you import connections, only those who are not in your contacts are added."

First Name,Last Name,URL,Email Address,Company,Position,Connected On
Ada,Lovelace,https://www.linkedin.com/in/ada,,Acme,Engineer,01 Jan 2020
Grace,,https://www.linkedin.com/in/grace,,,Admiral,02 Feb 2021
,,https://www.linkedin.com/in/nobody,,Acme,,03 Mar 2022
"""


def run_jh(*args, home=None):
    """Run the jh CLI as a subprocess. JH_HOME is set only when `home` is given."""
    env = {key: value for key, value in os.environ.items() if key != "JH_HOME"}
    if home is not None:
        env["JH_HOME"] = str(home)
    return subprocess.run(
        [sys.executable, "-m", "jh.cli", *args],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
    )


def run_json(home, *args):
    """Run a command with --json; return (exit code, parsed stdout)."""
    result = run_jh(*args, "--json", home=home)
    return result.returncode, json.loads(result.stdout)


def now_stamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class NeverContactTests(unittest.TestCase):
    """Somebody the person said never to write to: no kind of request reaches them, by whatever name it is made."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        run_jh("init", home=self.home)
        self.contact = run_json(self.home, "contact", "add", "Ada Lovelace", "--profile-url", "https://linkedin.com/in/ada/", "--email", "ada@acme.test", "--connected", "yes")[1]["id"]
        self.note = self.home / "note.txt"
        self.note.write_text("Hello Ada")

    def propose(self, target, kind="message", *more):
        return run_json(self.home, "act", "propose", "--kind", kind, "--target", target, "--summary", "Write to Ada", "--why", "Why", "--payload", str(self.note), *more)

    def test_nobody_can_be_asked_about_them(self):
        waiting = self.propose(f"contact:{self.contact}")[1]["id"]
        run_jh("contact", "set", str(self.contact), "do_not_contact=1", home=self.home)
        for target, kind, more in ((f"contact:{self.contact}", "message", ()), (f"contact:{self.contact}", "referral_ask", ()), ("https://www.linkedin.com/in/Ada?x=1", "message", ()),
                                   ("email:Ada@acme.test", "email_send", ()), ("thread:18c", "email_send", ("--to", "Ada <ada@acme.test>"))):
            code, answer = self.propose(target, kind, *more)
            self.assertEqual(code, 2, answer)
            self.assertIn("never to contact Ada Lovelace", answer["error"])
        with closing(sqlite3.connect(self.home / "jh.db")) as conn, conn:
            conn.execute("UPDATE events SET state = 'approved', approved_at = ? WHERE id = ?", (now_stamp(), waiting))
        self.assertEqual(run_json(self.home, "act", "start", str(waiting))[0], 2)  # not even one that was approved before
        run_jh("contact", "set", str(self.contact), "do_not_contact=0", home=self.home)
        self.assertEqual(run_json(self.home, "act", "start", str(waiting))[0], 0)

    def test_the_next_step_with_somebody_is_due_on_its_day(self):
        run_json(self.home, "contact", "set", str(self.contact), "next_step=Ask how the first round went", "next_at=2026-01-05")
        due = run_json(self.home, "due")[1]["people"]
        self.assertEqual([(row["contact_id"], row["name"], row["next_step"]) for row in due], [(self.contact, "Ada Lovelace", "Ask how the first round went")])
        run_json(self.home, "contact", "set", str(self.contact), "next_step=", "next_at=")
        self.assertEqual(run_json(self.home, "due")[1]["people"], [])


class PeopleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)

    def query(self, sql, params=()):
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(sql, params).fetchall()]

    def execute(self, sql, params=()):
        """Seed a row directly with sqlite3; returns the new row id."""
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            cursor = conn.execute(sql, params)
            conn.commit()
            return cursor.lastrowid

    def command(self, *args):
        code, data = run_json(self.home, *args)
        self.assertEqual(code, 0, data)
        return data

    def add(self, name, *extra):
        return self.command("contact", "add", name, *extra)

    def add_at(self, name, kind, strength, company="Acme"):
        return self.add(name, "--company", company, "--kind", kind, "--strength", str(strength))

    def seed_company(self, name):
        stamp = now_stamp()
        return self.execute("INSERT INTO companies (name, created_at, updated_at) VALUES (?, ?, ?)", (name, stamp, stamp))

    def seed_job(self, company_name):
        company_id = self.query("SELECT id FROM companies WHERE name = ?", (company_name,))[0]["id"]
        stamp = now_stamp()
        return self.execute(
            "INSERT INTO jobs (company_id, canonical_url, title, first_seen, last_seen) VALUES (?, ?, 'Engineer', ?, ?)",
            (company_id, f"https://jobs.example/{company_name}", stamp, stamp),
        )

    def path_names(self, job_id):
        data = self.command("contact", "path", str(job_id))
        return [contact["name"] for contact in data["contacts"]]

    def test_add_twice_upserts_by_name_and_company(self):
        first = self.add("Ada Lovelace", "--company", "Acme")
        second = self.add("ada lovelace", "--company", "acme", "--title", "CTO")
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(second["id"], first["id"])
        rows = self.query("SELECT title, as_of FROM contacts")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "CTO")
        self.assertRegex(rows[0]["as_of"], r"^\d{4}-\d{2}-\d{2}$")

    def test_profile_url_is_the_upsert_key_when_given(self):
        url = "https://www.linkedin.com/in/grace"
        first = self.add("Grace Hopper", "--profile-url", url)
        second = self.add("G. Hopper", "--profile-url", url, "--title", "Admiral")
        self.assertEqual(second["id"], first["id"])
        self.assertEqual(len(self.query("SELECT id FROM contacts")), 1)
        self.assertEqual(self.query("SELECT title FROM contacts")[0]["title"], "Admiral")

    def test_new_company_is_created_as_discovered(self):
        self.add("Ada Lovelace", "--company", "Acme")
        rows = self.query("SELECT tier FROM companies WHERE name = 'Acme'")
        self.assertEqual([row["tier"] for row in rows], ["discovered"])

    def test_path_orders_by_tier_then_strength_then_last_contact(self):
        self.seed_company("Acme")
        job_id = self.seed_job("Acme")
        self.add_at("Hiring Mgr", "hiring-manager", 9)
        self.add_at("Recruiter", "recruiter-inhouse", 5)
        self.add_at("Weak Alumni", "alumni", 2)
        touched = self.add_at("Touched Alumni", "alumni", 6)
        self.add_at("Never Alumni", "alumni", 6)
        self.add_at("Ex Colleague", "ex-colleague", 3)
        self.add_at("Other Company Alumni", "alumni", 10, company="Globex")
        self.assertEqual(self.command("contact", "touch", str(touched["id"]))["id"], touched["id"])

        self.assertEqual(
            self.path_names(job_id),
            ["Ex Colleague", "Never Alumni", "Touched Alumni", "Weak Alumni", "Recruiter", "Hiring Mgr"],
        )

    def test_path_entries_carry_tier_and_reason(self):
        self.seed_company("Acme")
        job_id = self.seed_job("Acme")
        self.add_at("Ex Colleague", "ex-colleague", 3)
        contact = self.command("contact", "path", str(job_id))["contacts"][0]
        self.assertEqual(contact["tier"], "ex-colleague")
        self.assertTrue(contact["reason"])

    def test_do_not_contact_is_excluded_from_path(self):
        self.seed_company("Acme")
        job_id = self.seed_job("Acme")
        ex = self.add_at("Ex Colleague", "ex-colleague", 3)
        self.add_at("Alumni", "alumni", 3)
        self.command("contact", "set", str(ex["id"]), "do_not_contact=1")
        self.assertEqual(self.path_names(job_id), ["Alumni"])

    def test_path_returns_at_most_ten(self):
        self.seed_company("Acme")
        job_id = self.seed_job("Acme")
        for index in range(12):
            self.add_at(f"Contact {index}", "alumni", index % 10)
        self.assertEqual(len(self.path_names(job_id)), 10)

    def test_path_covers_the_group_and_ranks_the_job_company_first_within_a_tier(self):
        self.seed_company("Acme")
        self.seed_company("Acme Tech")
        self.command("company", "link", "Acme Tech", "Acme")
        job_id = self.seed_job("Acme Tech")
        self.add_at("Root Alumni", "alumni", 9, company="Acme")
        self.add_at("Same Alumni", "alumni", 2, company="Acme Tech")
        self.add_at("Tier Winner", "ex-colleague", 1, company="Acme")
        contacts = self.command("contact", "path", str(job_id))["contacts"]
        self.assertEqual([contact["name"] for contact in contacts], ["Tier Winner", "Same Alumni", "Root Alumni"])
        self.assertEqual([contact["same_company"] for contact in contacts], [False, True, False])
        self.assertEqual([contact["company"] for contact in contacts], ["Acme", "Acme Tech", "Acme"])

    def test_empty_path_hint_names_the_group_root(self):
        self.seed_company("Acme")
        self.seed_company("Acme Tech")
        self.command("company", "link", "Acme Tech", "Acme")
        job_id = self.seed_job("Acme Tech")
        self.assertEqual(self.command("contact", "path", str(job_id))["hint"], "no known contact at Acme")

    def test_path_without_contacts_gives_hint(self):
        self.seed_company("Acme")
        job_id = self.seed_job("Acme")
        self.assertEqual(
            self.command("contact", "path", str(job_id)),
            {"ok": True, "contacts": [], "hint": "no known contact at Acme"},
        )

    def test_touch_sets_last_contact_and_logs_inbound_event(self):
        contact = self.add_at("Ada", "alumni", 5)
        self.command("contact", "touch", str(contact["id"]))
        self.assertIsNotNone(self.query("SELECT last_contact FROM contacts")[0]["last_contact"])
        events = self.query("SELECT kind, direction, state FROM events")
        self.assertEqual(events, [{"kind": "contact_touch", "direction": "in", "state": "logged"}])

    def test_list_filters_by_kind_and_show_names_company(self):
        self.add_at("Ada", "alumni", 5)
        self.add_at("Grace", "ex-colleague", 5)
        listed = self.command("contact", "list", "--kind", "alumni")
        self.assertEqual([row["name"] for row in listed["contacts"]], ["Ada"])
        shown = self.command("contact", "show", str(listed["contacts"][0]["id"]))
        self.assertEqual(shown["contact"]["company"], "Acme")

    def test_linkedin_import_skips_note_lines_blank_company_and_nameless_rows(self):
        csv_path = Path(self.tmp.name) / "Connections.csv"
        csv_path.write_text(LINKEDIN_CSV, encoding="utf-8")
        args = ("contact", "import-linkedin", str(csv_path), "--as-of", "2026-03-01")

        self.assertEqual(self.command(*args), {"ok": True, "new": 2, "updated": 0, "skipped": 1})
        ada = self.query("SELECT * FROM contacts WHERE name = 'Ada Lovelace'")[0]
        self.assertEqual((ada["kind"], ada["strength"], ada["as_of"]), ("first-degree", 3, "2026-03-01"))
        self.assertIsNotNone(ada["company_id"])
        grace = self.query("SELECT company_id FROM contacts WHERE name = 'Grace'")[0]
        self.assertIsNone(grace["company_id"])

    def test_linkedin_import_is_idempotent(self):
        csv_path = Path(self.tmp.name) / "Connections.csv"
        csv_path.write_text(LINKEDIN_CSV, encoding="utf-8")
        args = ("contact", "import-linkedin", str(csv_path), "--as-of", "2026-03-01")
        self.command(*args)
        self.assertEqual(self.command(*args), {"ok": True, "new": 0, "updated": 2, "skipped": 1})
        self.assertEqual(len(self.query("SELECT id FROM contacts")), 2)

    def test_reimport_keeps_kind_and_strength_the_user_changed(self):
        csv_path = Path(self.tmp.name) / "Connections.csv"
        csv_path.write_text(LINKEDIN_CSV, encoding="utf-8")
        self.command("contact", "import-linkedin", str(csv_path), "--as-of", "2026-03-01")
        ada_id = self.query("SELECT id FROM contacts WHERE name = 'Ada Lovelace'")[0]["id"]
        self.command("contact", "set", str(ada_id), "strength=8", "kind=ex-colleague")
        self.command("contact", "import-linkedin", str(csv_path), "--as-of", "2026-03-01")
        ada = self.query("SELECT kind, strength FROM contacts WHERE id = ?", (ada_id,))[0]
        self.assertEqual((ada["kind"], ada["strength"]), ("ex-colleague", 8))

    def test_import_as_of_defaults_to_file_modification_date(self):
        csv_path = Path(self.tmp.name) / "Connections.csv"
        csv_path.write_text(LINKEDIN_CSV, encoding="utf-8")
        modified = datetime(2026, 2, 3, 12, tzinfo=timezone.utc).timestamp()
        os.utime(csv_path, (modified, modified))
        self.command("contact", "import-linkedin", str(csv_path))
        self.assertEqual(self.query("SELECT DISTINCT as_of FROM contacts"), [{"as_of": "2026-02-03"}])

    def test_import_without_header_row_exits_1(self):
        csv_path = Path(self.tmp.name) / "Connections.csv"
        csv_path.write_text("just some notes\n", encoding="utf-8")
        code, _ = run_json(self.home, "contact", "import-linkedin", str(csv_path))
        self.assertEqual(code, 1)

    def test_bad_kind_or_strength_exits_1(self):
        self.assertEqual(run_json(self.home, "contact", "add", "Ada", "--kind", "bogus")[0], 1)
        self.assertEqual(run_json(self.home, "contact", "add", "Ada", "--strength", "11")[0], 1)

    def test_set_unknown_key_exits_1(self):
        contact = self.add("Ada")
        self.assertEqual(run_json(self.home, "contact", "set", str(contact["id"]), "bogus=1")[0], 1)

    def test_set_profile_url_already_used_exits_1(self):
        self.add("Ada", "--profile-url", "https://www.linkedin.com/in/ada")
        grace = self.add("Grace", "--profile-url", "https://www.linkedin.com/in/grace")
        code, _ = run_json(self.home, "contact", "set", str(grace["id"]), "profile_url=https://www.linkedin.com/in/ada")
        self.assertEqual(code, 1)

    def test_unknown_contact_id_exits_1(self):
        self.assertEqual(run_json(self.home, "contact", "show", "999")[0], 1)


if __name__ == "__main__":
    unittest.main()
