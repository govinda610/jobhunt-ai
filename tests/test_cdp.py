"""The print page may load nothing from outside itself."""

import unittest

from jh.cdp import SELF_CONTAINED, sealed


class SealedTests(unittest.TestCase):
    def test_the_rule_comes_first_in_the_head(self):
        self.assertEqual(sealed("<!doctype html><html><head lang='en'><style>p{}</style></head>"),
                         f"<!doctype html><html><head lang='en'>{SELF_CONTAINED}<style>p{{}}</style></head>")

    def test_a_page_without_a_head_keeps_its_doctype_first(self):
        self.assertEqual(sealed("<!doctype html><p>Hi"), f"<!doctype html>{SELF_CONTAINED}<p>Hi")
        self.assertEqual(sealed("<p>Hi"), f"{SELF_CONTAINED}<p>Hi")


if __name__ == "__main__":
    unittest.main()
