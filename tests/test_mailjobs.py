"""Tests for scripts/mailjobs.py: which links of a mail are followed, and to where."""

import importlib.util
import unittest
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("mailjobs", Path(__file__).resolve().parent.parent / "scripts" / "mailjobs.py")
mailjobs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mailjobs)

TAIL = "/1/010101a2bc3a0b76-9c46fad5-b14c-000000/abc=1"


class MailJobsTests(unittest.TestCase):
    def test_the_page_is_read_out_of_the_tracking_link_without_a_visit(self):
        with mock.patch.object(mailjobs, "next_stop", return_value=None) as visited:
            self.assertEqual(mailjobs.job_page("https://post.test/CL0/https:%2F%2Facme.test%2Fjobs%2F7%3Futm_source=mail%26id=9" + TAIL), "https://acme.test/jobs/7?id=9")
        self.assertEqual([call[0][0] for call in visited.call_args_list], ["https://acme.test/jobs/7?utm_source=mail&id=9"])

    def test_a_link_that_applies_by_itself_is_never_opened(self):
        with mock.patch.object(mailjobs, "next_stop", side_effect=AssertionError("opened")):
            self.assertEqual(mailjobs.job_page("https://postoffice.hirist.com/CL0/https:%2F%2Fwww.hirist.com%2Fone-click-apply%3FjobId=1691460%26jsAuth=b0750b" + TAIL), "https://www.hirist.com/j/-1691460")
            self.assertIsNone(mailjobs.job_page("https://acme.test/one-click-apply?job=7"))
        with mock.patch.object(mailjobs, "next_stop", side_effect=["https://acme.test/quick-apply?t=1", AssertionError("opened")]):
            self.assertIsNone(mailjobs.job_page("https://click.test/ls?x=1"))

    def test_addresses_of_this_machine_are_refused(self):
        for address in ("http://127.0.0.1:8790/", "http://2130706433/", "http://169.254.169.254/latest", "file:///etc/passwd"):
            with self.assertRaises((ValueError, OSError)):
                mailjobs.next_stop(address)

    def test_housekeeping_links_are_left_out(self):
        mail = {"text": "", "html": '<a href="https://a.test/j/1"><b>Data Scientist</b></a><a href="https://a.test/j/1">Apply</a><a href="https://a.test/unsubscribe?u=1">here</a><a href="https://a.test/x">Email preferences</a>'}
        self.assertEqual(mailjobs.links_of(mail), [("Data Scientist", "https://a.test/j/1")])
        self.assertEqual(mailjobs.links_of({"html": "", "text": "See https://b.test/7."}), [("", "https://b.test/7.")])
