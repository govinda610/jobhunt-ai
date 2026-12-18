"""Every skill's frontmatter must load: pi drops a skill whose YAML does not parse (a bare `: ` in the description
does that), silently from the bot's point of view."""

import json
import re
import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parent.parent / "skills"


class SkillFrontmatterTests(unittest.TestCase):
    def test_each_skill_has_a_name_and_a_quoted_description(self):
        skill_files = sorted(SKILLS.glob("*/SKILL.md"))
        self.assertEqual(len(skill_files), 12)
        for path in skill_files:
            with self.subTest(skill=path.parent.name):
                header = re.match(r"---\n(.*?)\n---\n", path.read_text(), re.S)
                self.assertIsNotNone(header, "no frontmatter")
                fields = dict(line.split(": ", 1) for line in header.group(1).splitlines())
                self.assertEqual(set(fields), {"name", "description"})
                self.assertEqual(fields["name"], path.parent.name)
                description = json.loads(fields["description"])  # a double-quoted string is valid YAML and JSON
                self.assertTrue(0 < len(description) <= 1024)


if __name__ == "__main__":
    unittest.main()
