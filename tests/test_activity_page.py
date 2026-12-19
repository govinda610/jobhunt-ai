"""Tests for scripts/activity_page.py: the bot's recent steps (thinking, commands, results) as one HTML page."""

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "activity_page.py"


def entry(kind, *messages):
    return json.dumps({"kind": kind, "model": list(messages)})


class ActivityPageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "bot.sqlite"
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("CREATE TABLE pi_entries (id INTEGER PRIMARY KEY, conversation_id INTEGER, head INTEGER, "
                         "commit_seq INTEGER, record TEXT)")
            rows = [
                (1, entry("bot.wake", {"role": "user", "timestamp": 1797600000000,
                                       "content": [{"type": "text", "text": "Morning brief <now>"}]})),
                (1, entry("pi.assistant", {"role": "assistant", "timestamp": 1797600001000, "model": "glm",
                                           "content": [{"type": "thinking", "thinking": "Check the queue first"},
                                                       {"type": "toolCall", "id": "c1", "name": "bash",
                                                        "arguments": {"command": "jh list --json"}}]})),
                (1, entry("pi.tool-result", {"role": "toolResult", "timestamp": 1797600002000, "toolName": "bash",
                                             "isError": False, "content": [{"type": "text", "text": "x" * 5000}]})),
                (7, entry("pi.assistant", {"role": "assistant", "timestamp": 1797600003000,
                                           "content": [{"type": "text", "text": "child done"}]})),
            ]
            conn.executemany("INSERT INTO pi_entries (conversation_id, record) VALUES (?, ?)", rows)
            conn.commit()
        self.out = self.root / "pages" / "activity"

    def render(self):
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.db), str(self.out)], capture_output=True,
                                text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return (self.out / "index.html").read_text()

    def test_page_shows_wake_thinking_command_and_result_newest_first(self):
        page = self.render()
        for text in ("Morning brief", "Check the queue first", "jh list --json", "child done"):
            self.assertIn(text, page)
        self.assertLess(page.index("child done"), page.index("jh list --json"))  # newest first

    def test_everything_is_escaped(self):
        page = self.render()
        self.assertIn("&lt;now&gt;", page)
        self.assertNotIn("<now>", page)

    def test_long_results_are_trimmed_and_thinking_is_folded(self):
        page = self.render()
        self.assertNotIn("x" * 2000, page)
        self.assertIn("<details", page)

    def test_children_are_labelled(self):
        self.assertIn("child 7", self.render())


if __name__ == "__main__":
    unittest.main()
