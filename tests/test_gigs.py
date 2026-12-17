"""Tests for freelance gigs (`jh gig ...`), run through the real CLI."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GIG_URL = "https://www.upwork.com/jobs/~01"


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


class GigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)

    def command(self, *args):
        code, data = run_json(self.home, *args)
        self.assertEqual(code, 0, data)
        return data

    def gig(self, gig_id):
        listed = self.command("gig", "list")["gigs"]
        return next(row for row in listed if row["id"] == gig_id)

    def test_add_is_an_upsert_by_url(self):
        first = self.command("gig", "add", GIG_URL, "--platform", "upwork", "--budget", "500")
        second = self.command("gig", "add", GIG_URL, "--rate", "50")
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(second["id"], first["id"])
        gig = self.gig(first["id"])
        self.assertEqual((gig["budget"], gig["rate"], gig["status"]), ("500", 50.0, "found"))

    def test_lifecycle_from_found_to_paid(self):
        gig_id = self.command("gig", "add", GIG_URL)["id"]
        self.command("gig", "set", str(gig_id), "status=won", "hours=12")
        self.assertEqual(self.gig(gig_id)["status"], "won")

        self.command("gig", "invoice", str(gig_id), "--no", "INV-7", "--amount", "1200", "--currency", "USD", "--due", "2026-12-31")
        invoiced = self.gig(gig_id)
        self.assertEqual(invoiced["status"], "invoiced")
        self.assertEqual(invoiced["invoice_no"], "INV-7")
        self.assertEqual(invoiced["due"], "2026-12-31T00:00:00Z")
        self.assertEqual((invoiced["amount"], invoiced["currency"]), (1200.0, "USD"))

        self.command("gig", "paid", str(gig_id))
        paid = self.gig(gig_id)
        self.assertEqual(paid["status"], "paid")
        self.assertIsNotNone(paid["paid_at"])

    def test_list_filters_by_status(self):
        found = self.command("gig", "add", GIG_URL)["id"]
        won = self.command("gig", "add", "https://www.upwork.com/jobs/~02")["id"]
        self.command("gig", "set", str(won), "status=won")
        listed = self.command("gig", "list", "--status", "won")["gigs"]
        self.assertEqual([row["id"] for row in listed], [won])
        self.assertNotIn(found, [row["id"] for row in listed])

    def test_out_of_range_scores_exit_1(self):
        code, _ = run_json(self.home, "gig", "add", GIG_URL, "--fit", "101")
        self.assertEqual(code, 1)
        gig_id = self.command("gig", "add", GIG_URL)["id"]
        self.assertEqual(run_json(self.home, "gig", "set", str(gig_id), "client_quality=11")[0], 1)

    def test_unknown_key_and_bad_status_exit_1(self):
        gig_id = self.command("gig", "add", GIG_URL)["id"]
        self.assertEqual(run_json(self.home, "gig", "set", str(gig_id), "bogus=1")[0], 1)
        self.assertEqual(run_json(self.home, "gig", "set", str(gig_id), "status=dreaming")[0], 1)

    def test_invoice_with_bad_due_date_exits_1(self):
        gig_id = self.command("gig", "add", GIG_URL)["id"]
        code, _ = run_json(
            self.home, "gig", "invoice", str(gig_id), "--no", "INV-1", "--amount", "10", "--currency", "USD", "--due", "next week"
        )
        self.assertEqual(code, 1)

    def test_unknown_gig_id_exits_1(self):
        self.assertEqual(run_json(self.home, "gig", "paid", "999")[0], 1)


if __name__ == "__main__":
    unittest.main()
