"""Tests for scripts/model_fallback.py: it picks the first working model in a chain and writes it to bot.json."""

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "model_fallback.py"


def make_fake_pi(folder, working_models):
    """A stand-in for `pi`: succeeds only for the models listed, like `pi --no-session --model M -p ...`."""
    path = folder / "fakepi"
    path.write_text(
        "#!/bin/sh\n"
        'model=""\n'
        'while [ "$#" -gt 0 ]; do [ "$1" = "--model" ] && model=$2; shift; done\n'
        'case " ' + " ".join(working_models) + ' " in *" $model "*) echo ok; exit 0;; esac\n'
        'echo "429 limit" >&2; exit 1\n'
    )
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


class ModelFallbackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.bot_json = self.folder / "bot.json"
        self.wake_log = self.folder / "wake.log"
        wake = self.folder / "fakewake"
        wake.write_text(f'#!/bin/sh\necho "$@" >> {self.wake_log}\n')
        wake.chmod(wake.stat().st_mode | stat.S_IEXEC)
        self.wake = wake

    def write_bot(self, model):
        self.bot_json.write_text(json.dumps({"name": "career", "model": model, "channels": []}))

    def run_script(self, working, chain="a/one,b/two,c/three"):
        pi = make_fake_pi(self.folder, working)
        env = {**os.environ, "PI_CMD": str(pi), "WAKE_CMD": str(self.wake)}
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--bot-json", str(self.bot_json), "--chain", chain],
            env=env, capture_output=True, text=True,
        )

    def model(self):
        return json.loads(self.bot_json.read_text())["model"]

    def test_current_model_working_changes_nothing(self):
        self.write_bot("a/one")
        result = self.run_script(["a/one", "b/two"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.model(), "a/one")
        self.assertFalse(self.wake_log.exists())

    def test_failing_preferred_model_switches_to_next_working(self):
        self.write_bot("a/one")
        result = self.run_script(["b/two", "c/three"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.model(), "b/two")
        self.assertIn("a/one", self.wake_log.read_text())
        self.assertIn("b/two", self.wake_log.read_text())

    def test_returns_to_preferred_model_when_it_recovers(self):
        self.write_bot("c/three")
        self.run_script(["a/one", "c/three"])
        self.assertEqual(self.model(), "a/one")

    def test_nothing_working_keeps_current_and_exits_1(self):
        self.write_bot("a/one")
        result = self.run_script([])
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.model(), "a/one")

    def test_chain_entry_can_probe_under_a_different_name(self):
        self.write_bot("a/one")
        self.run_script(["pi-name/three"], chain="a/one,pots-name/three|pi-name/three")
        self.assertEqual(self.model(), "pots-name/three")

    def test_other_bot_json_fields_survive(self):
        self.write_bot("a/one")
        self.run_script(["b/two"])
        data = json.loads(self.bot_json.read_text())
        self.assertEqual(data["name"], "career")
        self.assertEqual(data["channels"], [])


if __name__ == "__main__":
    unittest.main()
