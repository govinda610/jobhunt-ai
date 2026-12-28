"""What a "not for me" teaches and the lines of a resume that can be corrected."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import judge  # noqa: E402

from jh import templating  # noqa: E402
from jh.shared import open_db  # noqa: E402
from kabootar import workspace  # noqa: E402
from tests.test_speed import Workspace  # noqa: E402


class ReasonTests(Workspace):
    def test_a_reason_reaches_the_judge_until_it_is_taken_back(self):
        with open_db(self.home) as conn:
            job = self.job(conn, "Night Auditor")
        lessons = self.home / "profile" / "lessons.md"
        lessons.write_text("- 2026-01-02: a form failed: upload the file first\n")
        workspace.mark_job(self.home, job, "no")
        self.assertNotIn("turned down", lessons.read_text())  # no reason, no lesson
        workspace.mark_job(self.home, job, "no", "The pay")
        self.assertRegex(lessons.read_text(), rf"turned down job {job}, Night Auditor at .+: The pay\n")
        told = judge.person(self.home)
        self.assertIn("Night Auditor", told)
        self.assertNotIn("a form failed", told)
        workspace.mark_job(self.home, job, "yes")
        self.assertEqual(lessons.read_text(), "- 2026-01-02: a form failed: upload the file first\n")
        self.assertNotIn("turned down", judge.person(self.home))


class PlaceTests(unittest.TestCase):
    def test_a_country_is_a_code_or_a_name(self):
        for country, shown in (("IN", "Pune, India"), ("Nepal", "Pune, Nepal"), ("", "Pune")):
            self.assertEqual(templating.prepare({"city": "Pune", "countryCode": country})["display"], shown)


if __name__ == "__main__":
    unittest.main()
