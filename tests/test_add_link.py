"""Tests for a job added by its link alone (`jh add URL`, jh/add_link.py): read, scored, and never twice."""

from pathlib import Path

from jh.add_link import add_link, job_link
from jh.timeutil import utc_now
from tests.test_vet import FIXTURES, HIRIST_URL, VetTestCase


class JobLinkTests(VetTestCase):
    def test_a_link_is_spelled_as_the_boards_spell_it(self):
        for given, wanted in (
            ("Check out this job at Acme: https://www.linkedin.com/jobs/view/4012345678/?refId=x&trk=y.", "https://www.linkedin.com/jobs/view/4012345678"),
            ("https://in.linkedin.com/jobs/view/data-analyst-at-acme-4012345678?position=1", "https://www.linkedin.com/jobs/view/4012345678"),
            ("https://www.linkedin.com/jobs/collections/recommended/?currentJobId=4012345678&eBP=z", "https://www.linkedin.com/jobs/view/4012345678"),
            ("https://in.indeed.com/jobs?q=analyst&vjk=ab12", "https://in.indeed.com/viewjob?jk=ab12"),
            ("https://www.naukri.com/job-listings-analyst-acme-pune-151226025656?src=jobsearch&sid=17", "https://www.naukri.com/job-listings-analyst-acme-pune-151226025656"),
            ("https://acme.example/jobs/7", "https://acme.example/jobs/7"), ("no address here", None), ("", None),
        ):
            self.assertEqual(job_link(given), wanted, given)

    def test_a_link_alone_is_read_and_scored(self):
        self.answer("follow-nobroker-com-machine-learning-engineer-1689965", (FIXTURES / "ws_detail_hirist.txt").read_text())
        added = self.ok("add", HIRIST_URL)
        self.assertTrue(added["created"])
        job = self.ok("show", str(added["id"]))
        self.assertEqual((job["location"], job["exp_text"], job["freshness"]), ("Bangalore", "5-7 yrs", "verified_open"))
        self.assertTrue(job["title"] and job["company"])
        self.assertGreater(job["fit"], 0)
        again = self.ok("add", HIRIST_URL + "?utm_source=mail")
        self.assertEqual(again, {"ok": True, "id": added["id"], "created": False})
        self.assertEqual(len(self.calls()), 1)  # the second time the page is not even opened

    def test_a_whole_posting_on_a_site_we_do_not_know_is_open(self):
        self.answer("follow-77", "Data Scientist · Acme · Pune\nurl: https://careers.acme.example/jobs/77\n\n" + "We build models. " * 60)
        job = self.ok("show", str(self.ok("add", "https://careers.acme.example/jobs/77")["id"]))
        self.assertEqual((job["freshness"], job["verified_where"]), ("verified_open", "board"))

    def test_a_link_that_cannot_be_read_adds_nothing(self):
        code, said = self.call("add", "https://acme.example/jobs/locked")
        self.assertEqual(code, 1)
        self.answer("follow-gone", "This position has been filled.")
        code, said = self.call("add", "https://acme.example/jobs/gone")
        self.assertIn("closed", str(said))
        self.assertEqual(self.ok("list")["jobs"], [])

    def test_the_text_of_a_page_that_will_not_open(self):
        page = {"title": "Data Scientist", "company": "Acme", "location": "Pune", "description": "Pay: 20-30 LPA. At least 4 years of experience with Python. " * 12}
        added = add_link(Path(self.home), "https://acme.example/jobs/locked", utc_now(), page)
        job = self.ok("show", str(added["id"]))
        self.assertEqual((job["title"], job["company"], job["exp_text"]), ("Data Scientist", "Acme", "4+ years"))
        self.assertNotIn("the full posting read (jh vet)", job["missing"])

    def test_the_companys_own_address_finds_the_job(self):
        job = self.ok("add", "https://www.foundit.in/job/1", "--title", "Data Scientist", "--company", "Acme")["id"]
        self.ok("set", str(job), "employer_url=https://careers.acme.example/jobs/77")
        self.assertEqual(self.ok("add", "https://careers.acme.example/jobs/77")["id"], job)
