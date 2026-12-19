"""Companies: name keys, one lookup for exact or normalized names, migration 2 (merging duplicates) and groups
(`jh company link|unlink|group|suggest-groups`). Most checks run through the real CLI in a temp workspace."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from jh import db
from jh.jobs_store import name_key

REPO = Path(__file__).resolve().parent.parent
STAMP = "2026-01-01T00:00:00Z"


def run_json(home, *args):
    """Run the jh CLI with --json in a workspace; return (exit code, parsed stdout)."""
    env = {key: value for key, value in os.environ.items() if key != "JH_HOME"}
    env["JH_HOME"] = str(home)
    result = subprocess.run([sys.executable, "-m", "jh.cli", *args, "--json"], cwd=REPO, env=env,
                            capture_output=True, text=True)
    return result.returncode, json.loads(result.stdout)


class NameKeyTests(unittest.TestCase):
    def test_legal_suffixes_and_punctuation_do_not_change_the_key(self):
        self.assertEqual(name_key("DoorWay International Pvt. Ltd."), "doorway international")
        self.assertEqual(name_key("DoorWay International Pvt. Ltd"), "doorway international")

    def test_country_suffix_is_dropped_and_ampersand_is_and(self):
        self.assertEqual(name_key("PwC India"), "pwc")
        self.assertEqual(name_key("Infosys Limited"), "infosys")
        self.assertEqual(name_key("Procter & Gamble"), "procter and gamble")

    def test_a_name_of_only_legal_or_country_words_keeps_a_key_of_its_own(self):
        self.assertEqual(name_key("India"), "india")
        self.assertEqual(name_key("Pvt. Ltd."), "pvt. ltd.")
        self.assertNotEqual(name_key("India"), name_key("Pvt Ltd"))

    def test_group_words_are_kept_so_different_arms_stay_apart(self):
        self.assertEqual(name_key("Walmart Global Tech India"), "walmart global tech")
        self.assertNotEqual(name_key("Tech Mahindra"), name_key("Mahindra Group"))


class MigrationTwoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.conn = db.connect(Path(tmp.name) / "jh.db")
        self.addCleanup(self.conn.close)
        self.conn.executescript(db.MIGRATIONS[0])
        self.conn.execute("PRAGMA user_version = 1")

    def company(self, name, notes=None):
        cursor = self.conn.execute(
            "INSERT INTO companies (name, notes, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (name, notes, STAMP, STAMP))
        return cursor.lastrowid

    def value(self, sql, params=()):
        return self.conn.execute(sql, params).fetchone()[0]

    def test_existing_companies_get_their_name_key(self):
        self.company("PwC India")
        self.conn.commit()
        db.migrate(self.conn)
        self.assertEqual(self.value("SELECT name_key FROM companies"), "pwc")

    def test_duplicate_keys_merge_into_the_lowest_id_and_fill_its_empty_columns(self):
        kept = self.company("DoorWay International Pvt. Ltd.")
        dropped = self.company("DoorWay International Pvt. Ltd", notes="slow hiring")
        self.company("Acme")
        job = self.conn.execute(
            "INSERT INTO jobs (company_id, title, first_seen, last_seen) VALUES (?, 'Engineer', ?, ?)",
            (dropped, STAMP, STAMP)).lastrowid
        contact = self.conn.execute(
            "INSERT INTO contacts (name, company_id, created_at, updated_at) VALUES ('Ada', ?, ?, ?)",
            (dropped, STAMP, STAMP)).lastrowid
        self.conn.commit()

        db.migrate(self.conn)

        names = [row[0] for row in self.conn.execute("SELECT name FROM companies ORDER BY id")]
        self.assertEqual(names, ["DoorWay International Pvt. Ltd.", "Acme"])
        self.assertEqual(self.value("SELECT notes FROM companies WHERE id = ?", (kept,)), "slow hiring")
        self.assertEqual(self.value("SELECT company_id FROM jobs WHERE id = ?", (job,)), kept)
        self.assertEqual(self.value("SELECT company_id FROM contacts WHERE id = ?", (contact,)), kept)
        self.assertEqual(self.value("PRAGMA user_version"), len(db.MIGRATIONS))


class WorkspaceTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "workspace"
        self.assertEqual(run_json(self.home, "init")[0], 0)

    def call(self, *args):
        return run_json(self.home, *args)

    def ok(self, *args):
        code, data = self.call(*args)
        self.assertEqual(code, 0, data)
        return data

    def names(self, *args):
        return sorted(company["name"] for company in self.ok(*args)["companies"])


class LookupTests(WorkspaceTestCase):
    def test_legal_or_country_variant_is_the_same_company(self):
        first = self.ok("company", "add", "PwC India", "--tier", "target")
        second = self.ok("company", "add", "PwC")
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(second["id"], first["id"])

    def test_group_arms_are_different_companies(self):
        self.ok("company", "add", "Walmart Global Tech India")
        self.ok("company", "add", "Walmart")
        self.assertEqual(self.names("company", "list"), ["Walmart", "Walmart Global Tech India"])

    def test_contacts_use_the_same_lookup(self):
        self.ok("contact", "add", "Ada Lovelace", "--company", "Acme Pvt. Ltd.")
        self.ok("contact", "add", "Grace Hopper", "--company", "Acme")
        self.assertEqual(self.names("company", "list"), ["Acme Pvt. Ltd."])


class GroupTests(WorkspaceTestCase):
    def test_link_creates_the_parent_and_show_names_both_sides(self):
        self.ok("company", "add", "Walmart Global Tech")
        self.ok("company", "link", "Walmart Global Tech", "Walmart")
        child = self.ok("company", "show", "Walmart Global Tech")
        parent = self.ok("company", "show", "Walmart")
        self.assertEqual(child["parent"], "Walmart")
        self.assertEqual(parent["children"], ["Walmart Global Tech"])

    def test_group_is_the_root_and_every_company_under_it(self):
        for name in ("Alpha", "Beta", "Gamma"):
            self.ok("company", "add", name)
        self.ok("company", "link", "Alpha", "Root")
        self.ok("company", "link", "Beta", "Alpha")
        self.ok("company", "link", "Gamma", "Root")
        self.ok("company", "add", "Unrelated")
        group = self.ok("company", "group", "Beta")
        self.assertEqual(group["root"], "Root")
        self.assertEqual(sorted(member["name"] for member in group["members"]), ["Alpha", "Beta", "Gamma", "Root"])

    def test_unlink_removes_the_parent(self):
        self.ok("company", "add", "Walmart Global Tech")
        self.ok("company", "link", "Walmart Global Tech", "Walmart")
        self.ok("company", "unlink", "Walmart Global Tech")
        self.assertIsNone(self.ok("company", "show", "Walmart Global Tech")["parent"])

    def test_link_that_would_make_a_cycle_exits_1(self):
        self.ok("company", "add", "Alpha")
        self.ok("company", "add", "Beta")
        self.ok("company", "link", "Alpha", "Beta")
        self.assertEqual(self.call("company", "link", "Beta", "Alpha")[0], 1)
        self.assertEqual(self.call("company", "link", "Alpha", "Alpha")[0], 1)

    def test_link_needs_an_existing_child(self):
        self.assertEqual(self.call("company", "link", "Nobody", "Parent")[0], 1)


class SuggestGroupsTests(WorkspaceTestCase):
    def test_suggests_the_longest_whole_word_prefix_as_parent(self):
        self.ok("company", "add", "Walmart")
        self.ok("company", "add", "Walmart Global")
        self.ok("company", "add", "Walmart Global Tech India")
        self.ok("company", "add", "Walmartian")
        pairs = self.ok("company", "suggest-groups")["pairs"]
        self.assertEqual(pairs, [
            {"child": "Walmart Global", "parent": "Walmart"},
            {"child": "Walmart Global Tech India", "parent": "Walmart Global"},
        ])

    def test_linked_child_is_not_suggested_again(self):
        self.ok("company", "add", "Walmart")
        self.ok("company", "add", "Walmart Global Tech")
        self.ok("company", "link", "Walmart Global Tech", "Walmart")
        self.assertEqual(self.ok("company", "suggest-groups")["pairs"], [])


if __name__ == "__main__":
    unittest.main()
