"""Tests for jh/synonyms.py: the default term groups, the person's extra groups, and canonical text. Pure functions;
the loader reads a temp workspace."""

import tempfile
import unittest
from pathlib import Path

from jh import synonyms


class CanonicalTests(unittest.TestCase):
    CASES = [
        ("abbreviation becomes the canonical form", "ML Engineer", "machine learning engineer"),
        ("dotted abbreviation", "Sr. ML Engineer", "senior machine learning engineer"),
        ("genai spellings", "GenAI, gen ai and Gen-AI", "generative ai, generative ai and generative ai"),
        ("longest term wins over its prefix", "MLOps and ML ops", "machine learning operations and machine learning operations"),
        ("python only as a whole word", "pythonic py", "pythonic python"),
        ("lead is kept alone", "Tech Lead", "tech lead"),
        ("location spellings", "Bangalore or BLR", "bengaluru or bengaluru"),
        ("no partial words", "Dev ops, DevOps", "developer ops, devops"),
        ("phrase-only group is unchanged", "Computer Vision", "computer vision"),
    ]

    def test_canonical_table(self):
        for name, text, expected in self.CASES:
            with self.subTest(name):
                self.assertEqual(synonyms.canonical(text, synonyms.DEFAULT_GROUPS), expected)

    def test_user_group_terms_are_canonicalized(self):
        groups = [["agentic ai", "ai agents", "agents"]]
        self.assertEqual(synonyms.canonical("Builds AI Agents", groups), "builds agentic ai")

    def test_a_replacement_is_not_replaced_again(self):
        groups = [["one", "uno"], ["uno two", "two"]]
        self.assertEqual(synonyms.canonical("two", groups), "uno two")


class LoadGroupsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        (self.home / "profile").mkdir()

    def write(self, text):
        (self.home / "profile" / "synonyms.toml").write_text(text)

    def test_no_file_gives_the_defaults(self):
        self.assertEqual(synonyms.load_groups(self.home), synonyms.DEFAULT_GROUPS)

    def test_a_group_overlapping_a_default_is_merged_into_it(self):
        self.write('groups = [["ml", "machine-learning-pro"]]\n')
        groups = synonyms.load_groups(self.home)
        machine_learning = next(group for group in groups if group[0] == "machine learning")
        self.assertIn("machine-learning-pro", machine_learning)
        self.assertEqual(sum(1 for group in groups if "ml" in group), 1)

    def test_a_new_group_is_added(self):
        self.write('groups = [["agentic ai", "ai agents", "agents"]]\n')
        groups = synonyms.load_groups(self.home)
        self.assertEqual(groups[-1], ["agentic ai", "ai agents", "agents"])
        self.assertEqual(groups[:len(synonyms.DEFAULT_GROUPS)], synonyms.DEFAULT_GROUPS)

    def test_the_defaults_are_not_changed_by_a_load(self):
        before = [list(group) for group in synonyms.DEFAULT_GROUPS]
        self.write('groups = [["ml", "new term"]]\n')
        synonyms.load_groups(self.home)
        self.assertEqual(synonyms.DEFAULT_GROUPS, before)


if __name__ == "__main__":
    unittest.main()
