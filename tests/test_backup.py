"""Tests for scripts/backup.sh, run as a real subprocess against a real workspace."""

import os
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import unittest

from jh import db
from contextlib import closing
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BACKUP_SCRIPT = REPO / "scripts" / "backup.sh"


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


def run_backup(home, dest):
    return subprocess.run(["sh", str(BACKUP_SCRIPT), str(home), str(dest)], capture_output=True, text=True)


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"
        self.dest = Path(self.tmp.name) / "backups"
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)
        (self.home / "vault" / "secret.txt").write_text("private")
        (self.home / "out" / "draft.md").write_text("draft")

    def backups(self, pattern):
        return sorted(self.dest.glob(pattern))

    def test_snapshot_opens_with_the_current_schema_version(self):
        result = run_backup(self.home, self.dest)
        self.assertEqual(result.returncode, 0, result.stderr)
        [snapshot] = self.backups("jh-*.db")
        with closing(sqlite3.connect(snapshot)) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], len(db.MIGRATIONS))

    def test_archive_has_workspace_files_but_no_db_or_vault(self):
        result = run_backup(self.home, self.dest)
        self.assertEqual(result.returncode, 0, result.stderr)
        [archive] = self.backups("jh-*.tar.gz")
        with tarfile.open(archive) as tar:
            names = [member.name.removeprefix("./") for member in tar.getmembers()]
        self.assertIn("profile/preferences.toml", names)
        self.assertIn("out/draft.md", names)
        leaked = [name for name in names if name.startswith("jh.db") or name == "vault" or name.startswith("vault/")]
        self.assertEqual(leaked, [])

    def test_keeps_newest_14_of_each_kind(self):
        self.dest.mkdir()
        for index in range(15):
            stamp = f"20250101T0000{index:02d}Z"
            (self.dest / f"jh-{stamp}.db").touch()
            (self.dest / f"jh-{stamp}.tar.gz").touch()
        result = run_backup(self.home, self.dest)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.backups("jh-*.db")), 14)
        self.assertEqual(len(self.backups("jh-*.tar.gz")), 14)
        self.assertFalse((self.dest / "jh-20250101T000000Z.db").exists())
        self.assertFalse((self.dest / "jh-20250101T000001Z.tar.gz").exists())

    def test_fails_without_database_and_creates_nothing(self):
        empty_home = Path(self.tmp.name) / "empty"
        empty_home.mkdir()
        result = run_backup(empty_home, self.dest)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((empty_home / "jh.db").exists())

    def test_with_a_bot_folder_the_conversation_database_and_memory_are_kept(self):
        bot = Path(self.tmp.name) / "bot"
        (bot / "memory").mkdir(parents=True)
        (bot / "memory" / "MEMORY.md").write_text("what the person told the bot")
        (bot / "AGENTS.md").write_text("rules")
        with closing(sqlite3.connect(bot / "bot.sqlite")) as conn:
            conn.execute("CREATE TABLE pi_entries (id INTEGER PRIMARY KEY, record TEXT)")
            conn.execute("INSERT INTO pi_entries (record) VALUES ('a conversation')")
            conn.commit()
        result = subprocess.run(["sh", str(BACKUP_SCRIPT), str(self.home), str(self.dest), str(bot)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        [snapshot] = self.backups("bot-*.sqlite")
        with closing(sqlite3.connect(snapshot)) as conn:
            self.assertEqual(conn.execute("SELECT record FROM pi_entries").fetchone()[0], "a conversation")
        [archive] = self.backups("bot-*.tar.gz")
        with tarfile.open(archive) as tar:
            names = tar.getnames()
        self.assertIn("./memory/MEMORY.md", names)
        self.assertIn("./AGENTS.md", names)
        self.assertFalse(any("bot.sqlite" in name or "workspace" in name for name in names))

    def test_an_unreadable_key_file_uploads_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "jh-20260101T000000Z.db").write_text("x")
            script = Path(__file__).resolve().parent.parent / "scripts" / "backup_drive.sh"
            run = subprocess.run(["sh", str(script), folder], capture_output=True, text=True,
                                 env={**os.environ, "JH_BACKUP_KEY_FILE": f"{folder}/none", "PATH": f"{folder}:/usr/bin:/bin"})
        self.assertEqual(run.returncode, 1)
        self.assertIn("cannot read the key file", run.stderr)

    def test_backups_are_private(self):
        self.assertEqual(run_backup(self.home, self.dest).returncode, 0)
        for path in self.dest.iterdir():
            self.assertEqual(path.stat().st_mode & 0o077, 0, path.name)

if __name__ == "__main__":
    unittest.main()
