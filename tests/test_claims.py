"""Tests for `jh claims` (checks a draft's numbers against the master CV), run through the real CLI."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MASTER_CV = Path("profile") / "master_cv.md"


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


class ClaimsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)
        (self.home / MASTER_CV).write_text("Led payments for 5 years. Grew revenue 40% in 2021. Cut costs by $2M.\n")

    def check(self, draft_text, *extra):
        draft = Path(self.tmp.name) / "draft.md"
        draft.write_text(draft_text)
        return run_json(self.home, "claims", str(draft), *extra)

    def test_supported_claims_exit_zero(self):
        code, data = self.check("Led payments for 5 years.\nGrew revenue 40% in 2021.\n")
        self.assertEqual(code, 0, data)
        self.assertEqual(data["checked"], 3)
        self.assertEqual(data["unsupported"], [])

    def test_invented_figure_is_named_with_its_line(self):
        code, data = self.check("Led payments for 5 years.\nManaged a $9M budget.\n")
        self.assertEqual(code, 2, data)
        self.assertEqual(data["unsupported"], [{"claim": "$9M", "line": 2}])

    def test_a_figure_inside_a_longer_number_is_not_support(self):
        (self.home / MASTER_CV).write_text("Led payments for 15 years. Grew revenue 140% in 2021. Cut costs by $12M.\n")
        code, data = self.check("Led payments for 5 years.\nGrew revenue 40%.\nCut costs by $2M.\n")
        self.assertEqual(code, 2, data)
        self.assertEqual([item["claim"] for item in data["unsupported"]], ["5 years", "40%", "$2M"])

    def test_a_figure_after_another_number_is_still_found(self):
        (self.home / MASTER_CV).write_text("Self-hosted Gemma-4 12B on one L4. Grew sales 40 % across 1,200 stores.\n")
        code, data = self.check("Ran a 12B model.\nSales up 40% in 1200 stores.\n")
        self.assertEqual(code, 0, data)

    def test_list_numbers_are_ignored(self):
        code, data = self.check("1. Built the API\n2. Shipped v3\n3. Hired a team\n")
        self.assertEqual(code, 0, data)
        self.assertEqual(data["checked"], 0)

    def test_stories_file_is_a_default_source(self):
        (self.home / "profile" / "stories.md").write_text("Saved $9M for the bank in 2019.\n")
        code, data = self.check("Saved $9M in 2019.\n")
        self.assertEqual(code, 0, data)

    def test_explicit_source_replaces_the_defaults(self):
        other = Path(self.tmp.name) / "other.md"
        other.write_text("Managed a $9M budget.\n")
        code, data = self.check("Managed a $9M budget.\n", "--source", str(other))
        self.assertEqual(code, 0, data)

    def test_missing_master_cv_is_a_usage_error(self):
        (self.home / MASTER_CV).unlink()
        code, data = self.check("Led payments for 5 years.\n")
        self.assertEqual(code, 1, data)


if __name__ == "__main__":
    unittest.main()
