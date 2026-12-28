"""Tests for `jh comp` (India CTC to in-hand pay), run through the real CLI."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RULES_FILE = Path("pay") / "india_rules.toml"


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


class CompTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)

    def comp(self, *args):
        return run_json(self.home, "comp", *args)

    def test_worked_example_matches_spec(self):
        code, data = self.comp("--fixed", "3000000", "--basic-pct", "0.4", "--epf", "full")
        self.assertEqual(code, 0, data)
        self.assertEqual(data["basic"], 1200000)
        self.assertEqual(data["epf"], 144000)
        self.assertEqual(data["gratuity"], 57720)
        self.assertEqual(data["cash_fixed"], 2798280)
        self.assertEqual(data["taxable"], 2723280)
        self.assertEqual(data["tax_before_cess"], 396984)
        self.assertEqual(data["tax"], 412863.36)
        self.assertAlmostEqual(data["in_hand_monthly"], 186584.72, delta=1)
        self.assertEqual(data["rules_source"], "default")

    def test_taxable_income_under_rebate_limit_pays_no_tax(self):
        code, data = self.comp("--fixed", "1000000", "--basic-pct", "0.4", "--epf", "full")
        self.assertEqual(code, 0, data)
        self.assertEqual(data["taxable"], 857760)
        self.assertEqual(data["tax"], 0)
        self.assertEqual(data["in_hand_monthly"], 73530)

    def test_capped_epf_uses_wage_ceiling(self):
        code, data = self.comp("--fixed", "3000000", "--basic-pct", "0.4", "--epf", "capped")
        self.assertEqual(code, 0, data)
        self.assertEqual(data["epf"], 21600)
        self.assertEqual(data["cash_fixed"], 2920680)

    def test_rules_file_overrides_defaults(self):
        (self.home / RULES_FILE).write_text("cess_rate = 0.0\n")
        code, data = self.comp("--fixed", "3000000", "--basic-pct", "0.4", "--epf", "full")
        self.assertEqual(code, 0, data)
        self.assertEqual(data["tax"], 396984)
        self.assertEqual(data["rules_source"], str(self.home / RULES_FILE))

    def test_show_rules_prints_defaults(self):
        code, data = self.comp("--show-rules")
        self.assertEqual(code, 0, data)
        self.assertEqual(data["rules_source"], "default")
        self.assertEqual(data["rules"]["standard_deduction"], 75000)
        self.assertEqual(data["rules"]["cess_rate"], 0.04)

    def test_write_rules_writes_default_file_once(self):
        code, data = self.comp("--write-rules")
        self.assertEqual(code, 0, data)
        self.assertTrue(data["written"])
        text = (self.home / RULES_FILE).read_text()
        self.assertIn("# VERIFY against the current Finance Act every April", text)

        code, data = self.comp("--write-rules")
        self.assertEqual(code, 0, data)
        self.assertFalse(data["written"])

    def test_other_country_is_not_computed(self):
        result = run_jh("comp", "--fixed", "1000", "--country", "france", home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("france", result.stderr)

    def test_just_above_the_rebate_limit_the_tax_is_never_more_than_what_is_above_it(self):
        code, data = self.comp("--fixed", "1370000", "--basic-pct", "0.4", "--epf", "full")
        self.assertEqual(code, 0, data)
        self.assertEqual(data["tax_before_cess"], round(data["taxable"] - 1200000, 2))

    def test_fixed_is_required_to_compute(self):
        result = run_jh("comp", home=self.home)
        self.assertEqual(result.returncode, 1)
        self.assertIn("--fixed", result.stderr)

    def test_zero_esop_years_is_a_usage_error(self):
        result = run_jh("comp", "--fixed", "1000", "--esop-years", "0", home=self.home)
        self.assertEqual(result.returncode, 1)


if __name__ == "__main__":
    unittest.main()
