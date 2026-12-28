"""Tests for `jh prefs`: a setting is saved only when the file says so."""

import json
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path


class PrefsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.jh("init")
        self.file = self.home / "profile" / "preferences.toml"
        self.file.write_text('[search]\nskills = [\n  "Python", "SQL",\n]  # his choice\ncomp_floor = 10\n\n[freelance]\nhours_per_week = 10\n')

    def jh(self, *words, ok=0):
        done = subprocess.run([sys.executable, "-m", "jh.cli", *words, "--home", str(self.home), "--json"], capture_output=True, text=True, cwd=Path(__file__).parent.parent, check=False)
        self.assertEqual(done.returncode, ok, done.stdout + done.stderr)
        return json.loads(done.stdout)

    def test_a_list_grows_and_says_what_it_holds_now(self):
        said = self.jh("prefs", "add", "search.skills", "RL", "python")  # python is there already
        self.assertEqual((said["before"], said["saved"], said["changed"]), (["Python", "SQL"], ["Python", "SQL", "RL"], True))
        self.assertEqual(tomllib.loads(self.file.read_text())["search"]["skills"], ["Python", "SQL", "RL"])
        self.assertIn("# his choice", self.file.read_text())
        self.assertEqual(json.loads((self.home / "profile" / "changes.jsonl").read_text())["before"], ["Python", "SQL"])
        self.assertFalse(self.jh("prefs", "add", "search.skills", "RL")["changed"])

    def test_what_changes_nothing_is_an_error_not_a_silence(self):
        self.assertIn("not in search.skills", self.jh("prefs", "remove", "search.skills", "Rust", ok=1)["error"])
        self.assertIn("search.skills", self.jh("prefs", "set", "search.skils", "x", ok=1)["error"])

    def test_a_value_keeps_its_kind(self):
        self.assertEqual(self.jh("prefs", "set", "search.comp_floor_remote", "4000000")["saved"], 4000000)
        self.assertEqual(self.jh("prefs", "set", "search.remote_ok", "false")["saved"], False)
        self.assertEqual(self.jh("prefs", "set", "freelance.hours_per_week", "12")["saved"], 12)
        self.jh("prefs", "set", "search.comp_floor", "lots", ok=1)

    def test_what_the_bot_may_do_alone_is_not_changed_here(self):
        for name in ("never_auto", "caps.apply"):
            self.assertIn("in the app", self.jh("prefs", "set", name, "1", ok=1)["error"])


if __name__ == "__main__":
    unittest.main()
