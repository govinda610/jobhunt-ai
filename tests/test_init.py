"""Tests for `jh init` and `jh status`, run through the real CLI."""

import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest

from jh import db
from contextlib import closing
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PREFERENCES = Path("profile") / "preferences.toml"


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


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


class InitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"

    def test_creates_layout_with_permissions(self):
        result = run_jh("init", home=self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ["profile", "people", "companies", "pay", "templates", "out", "vault"]:
            self.assertTrue((self.home / name).is_dir(), name)
        self.assertTrue((self.home / PREFERENCES).is_file())
        self.assertEqual(mode(self.home / "out"), 0o700)
        self.assertEqual(mode(self.home / "vault"), 0o700)
        self.assertEqual(mode(self.home / "jh.db"), 0o600)

    def test_schema_version_is_current_and_all_six_tables_exist(self):
        run_jh("init", home=self.home)
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertEqual(version, len(db.MIGRATIONS))
        expected = {"companies", "jobs", "applications", "contacts", "gigs", "events"}
        self.assertTrue(expected.issubset(tables), tables)

    def test_any_command_upgrades_a_workspace_made_by_an_older_jh(self):
        run_jh("init", home=self.home)
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:  # back to version 1, as an old jh left it
            conn.execute("DROP INDEX companies_name_key")
            conn.execute("ALTER TABLE companies DROP COLUMN parent_id")
            conn.execute("ALTER TABLE companies DROP COLUMN name_key")
            conn.execute("PRAGMA user_version = 1")
        result = run_jh("company", "add", "Acme India Pvt Ltd", home=self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], len(db.MIGRATIONS))
            self.assertEqual(conn.execute("SELECT name_key FROM companies").fetchone()[0], "acme")

    def test_database_uses_wal_mode(self):
        run_jh("init", home=self.home)
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        self.assertEqual(journal_mode, "wal")

    def test_second_run_changes_nothing(self):
        run_jh("init", home=self.home)
        prefs_before = (self.home / PREFERENCES).read_text()
        result = run_jh("init", "--json", home=self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["created"], [])
        self.assertEqual((self.home / PREFERENCES).read_text(), prefs_before)

    def test_never_overwrites_edited_preferences(self):
        run_jh("init", home=self.home)
        edited = 'timezone = "Europe/London"\n'
        (self.home / PREFERENCES).write_text(edited)
        run_jh("init", home=self.home)
        self.assertEqual((self.home / PREFERENCES).read_text(), edited)

    def test_missing_home_exits_1(self):
        result = run_jh("init")
        self.assertEqual(result.returncode, 1)
        self.assertIn("JH_HOME", result.stderr)

    def test_home_flag_works_without_env(self):
        result = run_jh("init", "--home", str(self.home))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.home / "jh.db").exists())

    def test_json_output_has_home_and_created(self):
        result = run_jh("init", "--json", home=self.home)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["home"], str(self.home))
        self.assertIn("jh.db", payload["created"])


class StatusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"

    def test_status_before_init_exits_1(self):
        result = run_jh("status", home=self.home)
        self.assertEqual(result.returncode, 1)

    def test_status_json_reports_counts(self):
        run_jh("init", home=self.home)
        result = run_jh("status", "--json", home=self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["counts"]["jobs"], 0)
        self.assertEqual(payload["events"]["proposed"], 0)

    def test_workspace_is_found_from_a_subfolder_without_flags(self):
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)
        env = {key: value for key, value in os.environ.items() if key != "JH_HOME"}
        env["PYTHONPATH"] = str(REPO)
        result = subprocess.run(
            [sys.executable, "-m", "jh.cli", "status", "--json"],
            cwd=self.home / "profile", env=env, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["ok"])


if __name__ == "__main__":
    unittest.main()
