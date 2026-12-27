"""Tests for scripts/posts.py: reading what `ws` prints for LinkedIn posts, and what is kept of an opening."""

import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("posts", Path(__file__).resolve().parent.parent / "scripts" / "posts.py")
posts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(posts)

PRINTED = """LinkedIn feed: 3 posts (1 hiring)
1. [hiring][direct] Asha Verma · 13h · We are hiring · author https://www.linkedin.com/in/asha/
- author https://www.linkedin.com/in/asha/ · Asha Verma · Data lead at Acme · 13h
  We are hiring a forward-deployed engineer in Pune.
  Apply: https://lnkd.in/abc
  links: https://lnkd.in/abc, https://acme.test/jobs/7
- https://www.linkedin.com/feed/update/urn:li:share:1/ · Dev Pillai · Recruiter · Talent · 2h
  Send your CV to dev@acme.test
- (no link in the page) · (unknown) · - · -
  Nothing here
"""


class PostsTests(unittest.TestCase):
    def test_every_post_is_read_whatever_its_link(self):
        read = posts.parse(PRINTED)
        self.assertEqual([(post["name"], post["url"]) for post in read],
                         [("Asha Verma", "https://www.linkedin.com/in/asha/"), ("Dev Pillai", "https://www.linkedin.com/feed/update/urn:li:share:1/"), ("(unknown)", "(no link in the page)")])
        self.assertEqual((read[0]["links"], read[1]["about"]), (["https://lnkd.in/abc", "https://acme.test/jobs/7"], "Recruiter · Talent"))

    def test_somebody_who_liked_a_post_did_not_write_it(self):
        post = posts.parse("- author https://www.linkedin.com/in/asha/ · Asha Verma · Asha Verma likes this · 13h\n  We are hiring.\n")[0]
        self.assertEqual((post["name"], post["through"], post["about"]), ("Somebody", "Asha Verma likes this", ""))

    def test_a_link_the_model_made_up_is_not_used(self):
        post = posts.parse(PRINTED)[0]
        self.assertEqual(posts.real_link("https://acme.test/jobs/7", post), "https://acme.test/jobs/7")
        self.assertEqual(posts.real_link("https://evil.test/", post), "https://www.linkedin.com/in/asha/?post=we-are-hiring-a-forward-deployed-engineer")
        self.assertIsNone(posts.real_link("", posts.parse(PRINTED)[2]))


if __name__ == "__main__":
    unittest.main()
