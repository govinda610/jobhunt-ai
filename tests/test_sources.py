"""Tests for jh/sources.py and `jh source`: the registry file round trip, source validation, the failure rules, and the
CLI (`add`, `list`, `test`, `retire`, `health`). `ws` is a small shell fake; the real `ws` is never called."""

import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jh import cmd_source, sources
from jh.shared import UsageError

REPO = Path(__file__).resolve().parent.parent
FIXTURE = REPO / "tests" / "fixtures" / "ws_jobs_sample.txt"
FORMAT = "%Y-%m-%dT%H:%M:%SZ"

FAKE_WS = """#!/bin/sh
case "$*" in
  *FAIL*) echo "ws: source broke" >&2; exit 1 ;;
  *LOGIN*) echo "LOGIN NEEDED: sign in to naukri in the agent Chrome" ;;
  *EMPTY*) echo "sources: none" ;;
  *) cat "@FIXTURE@" ;;
esac
"""


def run_jh(*args, home=None, env=None):
    """Run the jh CLI as a subprocess. Every JH_* variable from the shell is dropped, so only `env` sets them."""
    base = {key: value for key, value in os.environ.items() if not key.startswith("JH_")}
    if home is not None:
        base["JH_HOME"] = str(home)
    base.update(env or {})
    return subprocess.run(
        [sys.executable, "-m", "jh.cli", *args],
        cwd=REPO,
        env=base,
        capture_output=True,
        text=True,
    )


def run_json(home, *args, env=None):
    """Run a command with --json; return (exit code, parsed stdout)."""
    result = run_jh(*args, "--json", home=home, env=env)
    return result.returncode, json.loads(result.stdout)


class RegistryFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        (self.home / "profile").mkdir()

    def test_round_trip_keeps_every_field(self):
        entries = [
            sources.new_source("naukri-ml-blr", "ws", args='jobs "machine learning engineer" --in Bangalore --days 3',
                               serves=["India", "ML roles"]),
            sources.new_source("acme-careers", "company", company="Acme", query="ml"),
            sources.new_source("scripted", "script", command='cat "/tmp/a b.txt" --label "x\\y"', active=False),
        ]
        sources.write_sources(self.home, entries)
        self.assertEqual(sources.read_sources(self.home), entries)
        self.assertEqual(len(tomllib.loads((self.home / sources.REGISTRY).read_text())["source"]), 3)

    def test_missing_registry_reads_as_empty(self):
        self.assertEqual(sources.read_sources(self.home), [])


class NewSourceTests(unittest.TestCase):
    def test_defaults_make_an_active_source(self):
        source = sources.new_source("x", "ws", args='jobs "ml"')
        self.assertTrue(source["active"])
        self.assertEqual(source["serves"], [])

    def test_each_kind_needs_its_field(self):
        cases = [
            ("ws", {}),
            ("company", {"query": "ml"}),
            ("script", {"args": "jobs"}),
        ]
        for kind, fields in cases:
            with self.subTest(kind):
                with self.assertRaises(UsageError):
                    sources.new_source("x", kind, **fields)

    def test_unknown_kind_is_refused(self):
        with self.assertRaises(UsageError):
            sources.new_source("x", "rss", args="jobs")


class FailureRuleTests(unittest.TestCase):
    def run_of(self, jobs=(), warnings=(), error=None):
        return {"jobs": [{"title": "t"} for _ in jobs], "warnings": list(warnings), "error": error}

    def test_failure_rules(self):
        cases = [
            ("command failed", self.run_of(error="exit 1: boom"), 0, "exit 1: boom"),
            ("login needed", self.run_of(jobs=[1], warnings=["LOGIN NEEDED: sign in"]), 0, "LOGIN NEEDED: sign in"),
            ("zero jobs after a good run", self.run_of(), 5, "returned no jobs"),
            ("zero jobs, nothing was found before", self.run_of(), 0, None),
            ("jobs returned", self.run_of(jobs=[1, 2]), 5, None),
        ]
        for name, run, last_found, expected in cases:
            with self.subTest(name):
                error = sources.failure(run, last_found)
                if expected is None:
                    self.assertIsNone(error)
                else:
                    self.assertIn(expected, error)


class SourceCLITestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"
        self.assertEqual(run_jh("init", home=self.home).returncode, 0)
        fake = Path(self.tmp.name) / "fake_ws.sh"
        fake.write_text(FAKE_WS.replace("@FIXTURE@", str(FIXTURE)))
        self.env = {"JH_WS": f"sh {fake}"}

    def call(self, *args):
        return run_json(self.home, *args, env=self.env)

    def ok(self, *args):
        code, data = self.call(*args)
        self.assertEqual(code, 0, data)
        return data

    def add(self, name, kind="ws", *flags):
        return self.ok("source", "add", name, "--kind", kind, *flags)


class SourceCommandTests(SourceCLITestCase):
    def test_add_then_list_and_a_duplicate_name_is_refused(self):
        self.add("good", "ws", "--args", 'jobs "machine learning engineer"')
        listed = self.ok("source", "list")["sources"]
        self.assertEqual([source["name"] for source in listed], ["good"])
        self.assertEqual(self.call("source", "add", "good", "--kind", "ws", "--args", "jobs")[0], 1)

    def test_test_reports_count_sample_and_writes_nothing(self):
        self.add("good", "ws", "--args", 'jobs "ml"')
        report = self.ok("source", "test", "good")
        self.assertEqual(report["count"], 12)
        self.assertEqual(len(report["sample"]), 3)
        self.assertEqual(report["warnings"], [])
        self.assertIsNone(report["error"])
        self.assertFalse((self.home / sources.STATE_FILE).exists())

    def test_test_reports_login_needed_as_the_error(self):
        self.add("login", "ws", "--args", 'jobs "LOGIN"')
        report = self.ok("source", "test", "login")
        self.assertEqual(report["count"], 0)
        self.assertIn("LOGIN NEEDED", report["error"])

    def test_script_source_runs_its_command(self):
        self.add("scripted", "script", "--command", f"cat {FIXTURE}")
        self.assertEqual(self.ok("source", "test", "scripted")["count"], 12)

    def test_retire_hides_a_source_from_health(self):
        self.add("good", "ws", "--args", 'jobs "ml"')
        self.add("bad", "ws", "--args", 'jobs "FAIL"')
        self.ok("source", "retire", "bad")
        code, data = self.call("source", "health", "--run")
        self.assertEqual(code, 0)
        self.assertEqual(data["failing"], [])
        self.assertEqual(data["healthy"], 1)

    def test_retire_unknown_source_is_a_usage_error(self):
        self.assertEqual(self.call("source", "retire", "nope")[0], 1)

    def test_health_exits_2_and_names_each_failing_source(self):
        self.add("good", "ws", "--args", 'jobs "ml"')
        self.add("bad", "ws", "--args", 'jobs "FAIL"')
        code, data = self.call("source", "health", "--run")
        self.assertEqual(code, 2)
        self.assertEqual([failure["name"] for failure in data["failing"]], ["bad"])
        self.assertEqual(data["healthy"], 1)
        state = json.loads((self.home / sources.STATE_FILE).read_text())
        self.assertIsNotNone(state["bad"]["last_error"])
        self.assertIsNone(state["good"]["last_error"])

    def test_health_fails_a_source_that_returns_nothing_after_a_good_run(self):
        (self.home / sources.STATE_FILE).write_text(json.dumps({"ghost": {"last_ok": None, "last_error": None, "runs": 1, "found": 5, "kept": 0}}))
        self.add("ghost", "ws", "--args", 'jobs "EMPTY"')
        code, data = self.call("source", "health", "--run")
        self.assertEqual(code, 2)
        self.assertIn("returned no jobs", data["failing"][0]["error"])

    def test_health_fails_a_source_that_times_out(self):
        self.env = {**self.env, "JH_TIMEOUT": "1"}
        self.add("slow", "script", "--command", "sleep 5")
        code, data = self.call("source", "health", "--run")
        self.assertEqual(code, 2)
        self.assertIn("timed out", data["failing"][0]["error"])

    def test_health_fails_a_source_whose_program_is_missing(self):
        self.env = {"JH_WS": "/nonexistent/ws-for-this-test"}
        self.add("gone", "ws", "--args", 'jobs "ml"')
        code, data = self.call("source", "health", "--run")
        self.assertEqual(code, 2)
        self.assertIn("command not found", data["failing"][0]["error"])


class StateFailureTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)

    def stamp(self, age):
        return (self.now - age).strftime(FORMAT)

    def test_recorded_error_is_the_reason(self):
        entry = {"last_ok": self.stamp(timedelta(hours=1)), "last_error": "exit 1: boom"}
        self.assertEqual(cmd_source.state_failure(entry, self.now), "exit 1: boom")

    def test_success_within_two_days_passes(self):
        entry = {"last_ok": self.stamp(timedelta(days=1)), "last_error": None}
        self.assertIsNone(cmd_source.state_failure(entry, self.now))

    def test_success_older_than_two_days_fails(self):
        entry = {"last_ok": self.stamp(timedelta(days=3)), "last_error": None}
        self.assertIn("no successful run since", cmd_source.state_failure(entry, self.now))

    def test_never_run_fails(self):
        self.assertEqual(cmd_source.state_failure({}, self.now), "no successful run recorded")


class HealthFromStateTests(SourceCLITestCase):
    """`jh source health` judges the recorded state and runs nothing, unless --run is given."""

    def seed_state(self, state):
        (self.home / sources.STATE_FILE).write_text(json.dumps(state))

    def recent(self, **fields):
        stamp = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime(FORMAT)
        return {"last_ok": stamp, "last_error": None, "runs": 1, "found": 3, "kept": 0, **fields}

    def test_recent_success_passes_without_running_the_source(self):
        self.add("good", "ws", "--args", 'jobs "FAIL"')
        self.seed_state({"good": self.recent()})
        code, data = self.call("source", "health")
        self.assertEqual((code, data["healthy"], data["failing"]), (0, 1, []))

    def test_recorded_error_fails_with_its_reason(self):
        self.add("good", "ws", "--args", 'jobs "ml"')
        self.seed_state({"good": self.recent(last_error="exit 1: boom")})
        code, data = self.call("source", "health")
        self.assertEqual(code, 2)
        self.assertEqual(data["failing"], [{"name": "good", "error": "exit 1: boom"}])

    def test_source_never_run_fails(self):
        self.add("new-one", "ws", "--args", 'jobs "ml"')
        code, data = self.call("source", "health")
        self.assertEqual(code, 2)
        self.assertEqual(data["failing"][0]["name"], "new-one")

    def test_retired_source_is_not_judged(self):
        self.add("old", "ws", "--args", 'jobs "ml"')
        self.ok("source", "retire", "old")
        code, data = self.call("source", "health")
        self.assertEqual((code, data["failing"], data["healthy"]), (0, [], 0))

    def test_state_only_health_writes_nothing(self):
        self.add("good", "ws", "--args", 'jobs "ml"')
        self.seed_state({"good": self.recent()})
        before = (self.home / sources.STATE_FILE).read_text()
        self.call("source", "health")
        self.assertEqual((self.home / sources.STATE_FILE).read_text(), before)

    def test_run_flag_runs_every_active_source_and_records_it(self):
        self.add("bad", "ws", "--args", 'jobs "FAIL"')
        code, data = self.call("source", "health", "--run")
        self.assertEqual(code, 2)
        self.assertEqual([failure["name"] for failure in data["failing"]], ["bad"])
        state = json.loads((self.home / sources.STATE_FILE).read_text())
        self.assertIsNotNone(state["bad"]["last_error"])


if __name__ == "__main__":
    unittest.main()
