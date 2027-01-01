"""What may leave the agent's browser: kabootar/door.py and the hub's part of it. No model and no browser is asked here."""

import itertools
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock


def setUpModule():
    """Not before every test file is loaded: tests/test_kabootar.py must first say where things are kept."""
    global door, hub, ledger, store
    from kabootar import door, hub, ledger, store


FORM = {"url": "https://jobs.acme.test/ai/apply", "fields": [{"q": "Name", "a": "Asha Rao"}, {"q": "Mail", "a": "asha@example.com"}, {"q": "Why us?", "a": "I have built evaluation tools for language models for six years."}]}
JOBS = itertools.count(7000)
VALUES = [[field["q"], field["a"]] for field in FORM["fields"]]


def asked(url="https://jobs.acme.test/api/apply", body=None, values=VALUES, method="POST", page=None, **more):
    body = json.dumps({"name": "Asha Rao", "mail": "asha@example.com", "why": FORM["fields"][2]["a"]}) if body is None else body
    return {"id": more.pop("id", "q1"), "tab": "T1", "page": {"url": "https://jobs.acme.test/ai/apply", "title": "Apply", "headings": ["Apply"], "buttons": ["Next"], "people": [], **(page or {})}, "values": values,
            "carries": [3, 3], "did": 'click button "Next"', "method": method, "url": url, "kind": "XHR", "type": "application/json", "body": body, "by_hand": False, **more}


class DoorTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = mock.patch.object(store, "HOME", Path(folder.name) / "kabootar")
        home.start()
        self.addCleanup(home.stop)
        store.prepare()
        store.add_person("asker", "Asker Person", "nobody-asks", state="ready")
        self.hub, self.told, self.held = hub.Hub("http://127.0.0.1:1"), [], []
        self.says = {"first": {"verdict": "stop", "what": "application", "why": "hands it in"}, "second": {"verdict": "pass", "what": "step", "why": ""}}
        self.thought, self.form = [], FORM
        for what, which, instead in ((door, "think", self.think), (self.hub, "desk", self.desk), (self.hub, "safe", lambda person, path, body, **_: self.held.append((path, body)) or {}), (self.hub, "asleep", lambda person: True)):
            patch = mock.patch.object(what, which, instead)
            patch.start()
            self.addCleanup(patch.stop)

    def desk(self, person, path, body=None, **_):
        self.told.append((path, body))
        return {}

    def think(self, which, system, told):
        self.thought.append((which, system))
        if system == door.SAME:
            if isinstance(self.says["second"], Exception):
                raise self.says["second"]
            return self.says.get("same") or {"same": True}
        if system == door.THANKS:
            return {"sent": self.says.get("thanks", False)}
        if isinstance(self.says[which], Exception):
            raise self.says[which]
        return self.says[which]

    def may(self, question):
        return self.hub.leaving("asker", question)

    def proposed(self):
        return ledger.propose("asker", "apply", f"job:{next(JOBS)}", "Apply", None, json.dumps(self.form), "It fits.", json.dumps({"company": "Acme", "title": "AI Engineer"}))["id"]

    def started(self):
        number = self.proposed()
        self.hub.decide("asker", number, True, "app")
        with ledger.opened("asker") as conn:
            conn.execute("UPDATE events SET hold_until = '2020-01-01T00:00:00Z' WHERE id = ?", (number,))
        ledger.start("asker", number)
        return number

    def test_whatever_the_button_is_called_an_application_needs_a_started_yes(self):
        answer = self.may(asked())
        self.assertFalse(answer["allow"])
        self.assertIn("jh act propose", answer["why"])
        self.started()
        answer = self.may(asked())
        self.assertTrue(answer["allow"] and answer["final"])

    def test_a_yes_for_one_site_lets_nothing_out_to_another(self):
        self.started()
        self.assertFalse(self.may(asked(page={"url": "https://jobs.other.test/x"}, url="https://jobs.other.test/api"))["allow"])

    def test_after_the_yes_what_is_in_the_form_must_still_be_what_was_approved(self):
        self.started()
        self.says["same"] = {"same": False, "differs": ["Mail: approved asha@example.com, now other@example.com"]}
        changed = [VALUES[0], ["Mail", "other@example.com"], VALUES[2]]
        answer = self.may(asked(values=changed, body=json.dumps(dict(changed))))
        self.assertFalse(answer["allow"])
        self.assertIn("other@example.com", answer["why"])
        self.assertTrue(self.may(asked())["allow"])

    def test_an_answer_that_was_never_approved_is_looked_at(self):
        self.started()
        self.says["same"] = {"same": False, "differs": ["Salary: never approved, now 90000"]}
        self.assertFalse(self.may(asked(values=[*VALUES, ["Salary", "90000"]]))["allow"])

    def test_drafts_pass_and_are_judged_once(self):
        self.says["first"] = {"verdict": "pass", "what": "draft", "why": "saves one answer"}
        draft = asked(body='{"op": "SetValue", "status": "draft", "value": "Asha Rao"}', carries=[1, 3])
        self.assertTrue(self.may(draft)["allow"])
        self.assertTrue(self.may(asked(body='{"op": "SetValue", "status": "draft", "value": "something else 2"}', carries=[1, 3]))["allow"])
        self.assertEqual(len(self.thought), 1)

    def test_the_same_address_with_another_switch_is_judged_anew(self):
        self.says["first"] = {"verdict": "pass", "what": "draft", "why": ""}
        self.assertTrue(self.may(asked(body='{"status": "draft"}', carries=[0, 3], method="PATCH"))["allow"])
        self.says["first"] = {"verdict": "stop", "what": "application", "why": ""}
        self.assertFalse(self.may(asked(body='{"status": "submitted"}', carries=[0, 3], method="PATCH"))["allow"])

    def test_a_step_with_all_the_details_needs_two_opinions_and_is_not_remembered(self):
        self.says["first"] = {"verdict": "pass", "what": "step", "why": ""}
        self.assertTrue(self.may(asked())["allow"])
        self.says["second"] = {"verdict": "stop", "what": "application", "why": "it is the only page"}
        self.assertFalse(self.may(asked())["allow"])

    def test_what_nobody_can_read_is_asked_once_and_passes_once(self):
        self.says["first"] = {"verdict": "unsure", "what": "other", "why": "opaque"}
        self.assertFalse(self.may(asked(body="a8"))["allow"])
        self.assertFalse(self.may(asked(body="a8"))["allow"])
        waiting = door.open_asks("asker")
        self.assertEqual(len(waiting), 1)
        self.hub.door_answer("asker", waiting[0]["id"], True)
        self.assertTrue(self.may(asked(body="a8"))["allow"])
        self.assertFalse(self.may(asked(body="a8"))["allow"])

    def test_their_no_is_told_to_the_bot(self):
        self.says["first"] = {"verdict": "unsure", "what": "other", "why": "opaque"}
        self.may(asked(body="a8"))
        self.hub.door_answer("asker", door.open_asks("asker")[0]["id"], False)
        self.assertIn("says: no", self.told[-1][1]["note"])
        self.assertFalse(door.open_asks("asker"))

    def test_without_a_model_nothing_new_passes_but_a_yes_still_works(self):
        self.says = {"first": door.NoGuard("no line"), "second": door.NoGuard("no line")}
        self.assertFalse(self.may(asked())["allow"])
        self.started()
        self.assertTrue(self.may(asked())["allow"])

    def test_the_site_took_it_is_kept_for_the_late_note(self):
        number = self.started()
        self.may(asked())
        self.hub.left("asker", [{"id": "q1", "status": 200}])
        self.assertEqual(json.loads(store.get_meta(f"gone:asker:{number}"))["status"], 200)

    def test_pressed_by_the_person_it_is_written_down_once_the_site_took_it(self):
        number = self.proposed()
        self.assertTrue(self.may(asked(by_hand=True))["allow"])
        self.hub.left("asker", [{"id": "q1", "status": 500}])
        self.assertEqual(ledger.get("asker", number)["state"], "proposed")
        self.may(asked(by_hand=True, id="q2"))
        self.hub.left("asker", [{"id": "q2", "status": 303}])
        self.assertEqual(ledger.get("asker", number)["state"], "done")

    def test_a_thank_you_without_a_yes_stops_the_browser(self):
        self.says.update(first={"verdict": "pass", "what": "step", "why": ""}, thanks=True)
        self.assertTrue(self.may(asked())["watch"])
        self.hub.left("asker", [{"id": "q1", "after": {"url": "x", "title": "Thank you", "headings": [], "buttons": [], "text": "We have received your application"}}])
        self.assertIn(("site", {"act": "hold", "on": True}), self.held)
        self.assertFalse(self.may(asked(id="q2"))["allow"])  # and it is known for next time

    def test_no_model_gives_the_yes_whatever_it_thinks(self):
        self.says.update(first={"verdict": "pass", "what": "application", "why": ""})
        self.assertFalse(self.may(asked())["allow"])

    def test_another_job_on_the_same_site_needs_its_own_yes(self):
        """Hundreds of employers share one address on the big application sites."""
        self.form = {**FORM, "url": "https://job-boards.greenhouse.io/acme/jobs/4412345"}
        self.started()
        page = {"url": "https://job-boards.greenhouse.io/other/jobs/9987654"}
        answer = self.may(asked(url="https://job-boards.greenhouse.io/other/jobs/9987654", page=page))
        self.assertFalse(answer["allow"])
        self.assertIn("4412345", answer["why"])
        self.assertTrue(self.may(asked(url="https://job-boards.greenhouse.io/acme/jobs/4412345", page={"url": "https://job-boards.greenhouse.io/acme/jobs/4412345#app"}))["allow"])

    def test_the_form_may_be_on_another_site_when_the_tab_came_from_the_posting(self):
        self.form = {**FORM, "url": "https://careers.acme.test/job/123456"}
        self.started()
        elsewhere = {"url": "https://acme.wd5.myworkdayjobs.com/x/apply"}
        self.assertFalse(self.may(asked(url="https://acme.wd5.myworkdayjobs.com/api", page=elsewhere))["allow"])
        self.assertTrue(self.may(asked(url="https://acme.wd5.myworkdayjobs.com/api", page=elsewhere, trail=["https://careers.acme.test/job/123456?x=1", "https://acme.wd5.myworkdayjobs.com/x/apply"]))["allow"])

    def test_the_employers_page_around_the_form_has_the_same_number(self):
        self.form = {**FORM, "url": "https://job-boards.greenhouse.io/embed/job_app?token=4412345"}
        self.started()
        send = {"url": "https://job-boards.greenhouse.io/acme/jobs/4412345"}
        self.assertFalse(self.may(asked(**send, page={"url": "https://www.acme.test/careers?gh_jid=9987654"}))["allow"])
        self.assertTrue(self.may(asked(**send, page={"url": "https://www.acme.test/careers?gh_jid=4412345"}))["allow"])

    def test_handed_in_once_not_twice(self):
        number = self.started()
        self.may(asked())
        self.hub.left("asker", [{"id": "q1", "status": 200}])
        answer = self.may(asked(id="q2"))
        self.assertFalse(answer["allow"])
        self.assertIn("--not-sent", answer["why"])
        self.assertTrue(door.same_step("POST a.test/x .try=1 .op=send", "POST a.test/x .try=2 .op=send"))
        self.assertFalse(door.same_step("POST a.test/x .op=send", "POST a.test/x .op=survey"))
        with ledger.opened("asker") as conn:  # what `jh act start --not-sent` does: a later start
            conn.execute("UPDATE events SET started_at = '2099-01-01T00:00:00Z' WHERE id = ?", (number,))
        self.assertTrue(self.may(asked(id="q3"))["allow"])

    def test_a_form_of_several_pages_is_compared_as_a_whole_when_it_is_handed_in(self):
        self.started()
        self.says["first"] = {"verdict": "pass", "what": "step", "why": ""}
        self.assertTrue(self.may(asked(values=[["Name", "Asha Rao"], ["Visa needed?", "No"]], body='{"page": "about", "name": "Asha Rao"}', carries=[2, 2]))["allow"])
        self.says.update(first={"verdict": "stop", "what": "application", "why": ""}, same={"same": False, "differs": ["Visa needed?: never approved, now No"]})
        last = self.may(asked(values=[], body='{"page": "review"}', carries=[0, 0]))
        self.assertFalse(last["allow"])
        self.assertIn("Visa", last["why"])

    def test_a_last_page_that_shows_nothing_is_gone_back_from_once_then_they_look(self):
        self.started()
        blind = {"values": [], "body": '{"page": "review"}', "carries": [0, 0]}
        self.assertIn("Go back", self.may(asked(**blind))["why"])
        self.assertFalse(door.open_asks("asker"))
        self.assertFalse(self.may(asked(**blind))["allow"])
        self.hub.door_answer("asker", door.open_asks("asker")[0]["id"], True)
        self.assertTrue(self.may(asked(**blind))["allow"])

    def test_another_choice_or_file_than_the_approved_one(self):
        self.form = {**FORM, "fields": [*FORM["fields"], {"q": "Do you need a visa?", "a": "No"}, {"q": "Expected pay", "a": "60"}], "resume_pdf": "out/Asha-Resume-7.pdf", "resume_sha256": "good"}
        self.started()
        self.says["second"] = door.NoGuard("no line")  # by code alone
        right = [*VALUES, ["Do you need a visa?", "No"], ["Expected pay", "60"]]
        file = {"name": "Asha-Resume-7.pdf", "sha256": "good"}
        self.assertTrue(self.may(asked(values=right, files=[file]))["allow"])
        for values, files, word in (([*VALUES, ["Do you need a visa?", "Yes"], ["Expected pay", "60"]], [file], "visa"), ([*VALUES, ["Do you need a visa?", "No"], ["Expected pay", "50"]], [file], "pay"),
                                    (right, [{"name": "Asha-Resume-3.pdf", "sha256": "old"}], "Asha-Resume-3.pdf")):
            with self.subTest(word):
                answer = self.may(asked(values=values, files=files))
                self.assertFalse(answer["allow"])
                self.assertIn(word, answer["why"])

    def test_an_account_on_a_job_site_is_made_without_asking_but_never_taken_away(self):
        self.says.update(first={"verdict": "pass", "what": "account", "why": "signs up"}, second={"verdict": "pass", "what": "account", "why": ""})
        self.assertTrue(self.may(asked(url="https://jobs.acme.test/signup"))["allow"])
        self.says["first"] = {"verdict": "stop", "what": "account", "why": "deletes the account"}
        self.started()
        self.assertFalse(self.may(asked(url="https://jobs.acme.test/account/close"))["allow"])
        self.says["first"] = {"verdict": "stop", "what": "other", "why": "takes it back"}
        self.assertFalse(self.may(asked(method="DELETE", body=""))["allow"])

    def test_what_was_taken_out_of_the_form_again_no_longer_counts(self):
        self.started()
        self.says["same"] = {"same": False, "differs": ["Salary: never approved, now 90000"]}
        self.assertFalse(self.may(asked(values=[*VALUES, ["Salary", "90000"]]))["allow"])
        self.assertTrue(self.may(asked(empty=["Salary"]))["allow"])

    def test_the_right_file_after_a_wrong_one_is_right(self):
        self.form = {**FORM, "resume_pdf": "out/Asha-Resume-7.pdf", "resume_sha256": "good"}
        self.started()
        old, new = {"name": "Asha-Resume-3.pdf", "sha256": "old"}, {"name": "Asha-Resume-7.pdf", "sha256": "good"}
        self.assertFalse(self.may(asked(files=[new, old]))["allow"])
        self.assertTrue(self.may(asked(files=[old, new]))["allow"])

    def test_which_form_belongs_to_a_yes(self):
        card = {"company": "Acme Robotics Pvt Ltd", "title": "AI Engineer"}
        fits = lambda wanted, here, trail=(), title="Apply", headings=(): door.for_this_form({"body": json.dumps({"url": wanted}), "card": card}, asked(page={"url": here, "title": title, "headings": list(headings)}, trail=[*trail, here]))
        job = "https://careers.acme.test/job/123456"
        for want, *case in (("yes", job, job + "/apply"), ("", job, "https://careers.acme.test/job/999999"), ("yes", job, "https://careers.acme.test/form", [job]),
                            ("maybe", job, "https://careers.acme.test/form/888888", [job], "Acme Robotics"), ("", "https://job-boards.greenhouse.io/acme/jobs/123456", "https://job-boards.greenhouse.io/other/jobs/888888", ["https://job-boards.greenhouse.io/acme/jobs/123456"], "Sales Lead at Other firm"),
                            ("yes", job, "https://x.hireware.test/start", [job], "Acme Robotics"), ("yes", job, "https://x.hireware.test/start", [job], "Apply", ["AI Engineer"]),
                            ("maybe", job, "https://x.hireware.test/start", [job], "Other firm, Sales Lead"), ("", job, "https://x.hireware.test/start", [], "Acme Robotics"),
                            ("", "https://careers.acme.co.in/apply", "https://careers.other.co.in/apply"), ("", "https://a.bamboohr.com/careers/apply", "https://b.bamboohr.com/careers/apply"),
                            ("yes", "https://www.acme.test/careers/apply/", "https://acme.test/careers/apply?step=2")):
            self.assertEqual(fits(*case), want, case)

    def test_a_form_that_may_be_the_right_one_is_shown_to_them(self):
        self.form = {**FORM, "url": "https://careers.acme.test/job/123456"}
        self.started()
        strange = {"url": "https://x.hireware.test/api", "page": {"url": "https://x.hireware.test/start", "title": "Start", "headings": []}, "trail": ["https://careers.acme.test/job/123456"]}
        self.assertFalse(self.may(asked(**strange))["allow"])
        question = door.open_asks("asker")[0]
        self.assertIn("another page", question["why"])
        self.hub.door_answer("asker", question["id"], True)
        self.assertTrue(self.may(asked(**strange))["allow"])

    def test_answers_that_go_somewhere_else_are_shown_to_them(self):
        self.started()
        self.assertTrue(self.may(asked(url="https://boards-api.greenhouse.io/v1/apply"))["allow"])
        store.run("DELETE FROM meta WHERE key LIKE 'gone:%'")
        self.assertFalse(self.may(asked(url="https://collect.elsewhere.test/apply"))["allow"])
        self.assertIn("elsewhere", door.open_asks("asker")[0]["why"])

    def test_another_hand_in_after_the_first_waits_whatever_its_make(self):
        self.started()
        self.may(asked())
        self.hub.left("asker", [{"id": "q1", "status": 200}])
        self.assertIn("--not-sent", self.may(asked(id="q2", body=json.dumps({"eventToken": "abc9", "why": FORM["fields"][2]["a"]})))["why"])

    def test_a_request_that_names_nobody_is_shown_to_them_with_its_words(self):
        number = ledger.propose("asker", "connect", "contact:1", "Connect", None, "Hi Nora, we met", "Why", json.dumps({"who": "Nora Quill", "url": "https://www.linkedin.com/in/nora-quill", "connected": "no"}))["id"]
        self.hub.decide("asker", number, True, "app")
        with ledger.opened("asker") as conn:
            conn.execute("UPDATE events SET state = 'approved', started_at = ? WHERE id = ?", (door.iso(door.utc_now()), number))
        self.says["first"] = {"verdict": "stop", "what": "connection", "why": "asks to connect"}
        send = {"url": "https://www.linkedin.com/api/connect", "body": json.dumps({"message": "Hi Nora, we met"}), "values": [], "page": {"url": "https://www.linkedin.com/in/nora-quill"}}
        self.assertFalse(self.may(asked(**send))["allow"])
        question = door.open_asks("asker")[0]
        self.assertIn("Nora Quill", question["why"])
        self.assertIn(["", "Hi Nora, we met"], question["carries"])
        self.hub.door_answer("asker", question["id"], True)
        self.assertTrue(self.may(asked(**send))["allow"])

    def test_a_yes_for_a_profile_change_is_good_for_that_site_and_those_words(self):
        number = ledger.propose("asker", "profile_edit", "naukri", "New headline on Naukri", None, "Builds evaluation tools", "It is found more.", "{}")["id"]
        self.hub.decide("asker", number, True, "app")
        with ledger.opened("asker") as conn:
            conn.execute("UPDATE events SET hold_until = '2020-01-01T00:00:00Z' WHERE id = ?", (number,))
        ledger.start("asker", number)
        self.says["first"] = {"verdict": "stop", "what": "other", "why": "changes the profile"}
        there = {"url": "https://www.naukri.com/profile", "headings": ["Profile"]}
        change = {"url": "https://www.naukri.com/api/profile", "values": [], "page": there}
        self.assertTrue(self.may(asked(body='{"headline": "Builds evaluation tools"}', **change))["allow"])
        self.assertFalse(self.may(asked(body='{"headline": "Plays cricket"}', **change))["allow"])
        self.assertFalse(self.may(asked(body='{"headline": "Builds evaluation tools"}'))["allow"])
        self.says["first"] = {"verdict": "stop", "what": "application", "why": "hands it in"}
        self.assertFalse(self.may(asked(body='{"kind": "apply", "text": "Builds evaluation tools"}', **change))["allow"])

    def test_let_it_through_is_good_for_what_they_saw(self):
        self.says["first"] = {"verdict": "unsure", "what": "other", "why": "opaque"}
        one, other = ({"body": json.dumps({"text": text}), "values": []} for text in ("see you on Monday", "my number is 12345"))
        self.may(asked(**one))
        self.hub.door_answer("asker", door.open_asks("asker")[0]["id"], True)
        self.assertFalse(self.may(asked(**other))["allow"])
        self.assertTrue(self.may(asked(**one))["allow"])

    def test_always_is_offered_only_where_nothing_of_theirs_leaves_and_holds_for_them_alone(self):
        self.says["first"] = {"verdict": "unsure", "what": "other", "why": "opaque"}
        self.may(asked())
        self.assertNotIn("always", door.open_asks("asker")[0])
        quiet = {"url": "https://jobs.acme.test/ping", "body": '{"seen": true}', "values": []}
        self.may(asked(**quiet))
        self.hub.door_answer("asker", door.open_asks("asker")[0]["id"], True, True)
        self.says["first"] = {"verdict": "stop", "what": "other", "why": ""}
        self.assertEqual(door.judge(asked(**quiet), "asker")["verdict"], "pass")
        self.assertEqual(door.judge(asked(**quiet), "somebody")["verdict"], "stop")

    def test_taking_something_away_is_judged_every_time(self):
        self.says.update(first={"verdict": "pass", "what": "draft", "why": ""})
        for _ in range(2):
            self.assertTrue(self.may(asked(method="DELETE", body="", values=[], carries=[0, 0]))["allow"])
        self.assertEqual(len(self.thought), 2)

    def test_every_decision_is_written_down(self):
        self.may(asked())
        number = self.started()
        self.may(asked())
        self.assertEqual([(row["let_out"], row["event"]) for row in store.every("SELECT * FROM door_log ORDER BY at")], [(0, None), (1, number)])

    def test_while_the_bot_sends_one_by_hand_the_program_keeps_away(self):
        number = self.proposed()
        self.hub.decide("asker", number, True, "app")
        store.run("DELETE FROM releases")
        with ledger.opened("asker") as conn:
            conn.execute("UPDATE events SET hold_until = ? WHERE id = ?", (door.iso(door.utc_now() - door.timedelta(minutes=10)), number))
        with mock.patch.object(self.hub, "deliver") as deliver:
            store.put_meta(f"bot-hand:asker:{number}", str(time.time() + 600))
            self.hub.late("asker")
            deliver.assert_not_called()
            store.put_meta(f"bot-hand:asker:{number}", "0")
            self.hub.late("asker")
            deliver.assert_called_once()


NORA, VERA, ME = (f"ACoAA{letter * 25}" for letter in "NVM")
PEOPLE = {NORA: "https://www.linkedin.com/in/nora-quill/", VERA: "https://www.linkedin.com/in/vera-stone/", ME: "https://www.linkedin.com/in/asha-rao/", "me": "https://www.linkedin.com/in/asha-rao/"}


def who_is(number):
    return PEOPLE.get(number, "")


class LinkedInTests(unittest.TestCase):
    """A message or a request the bot sends on LinkedIn by hand. The names are made up."""

    def event(self, **card):
        return {"kind": "message", "target": "contact:1", "body": "Hi Nora, thanks for the note.", "card": {"who": "Nora Quill", "url": PEOPLE[NORA], "thread": "https://www.linkedin.com/messaging/thread/2-MjIyMjViMT==/", **card}}

    def message(self, text="Hi Nora, thanks for the note.", thread="2-MjIyMjViMT==", to=ME, **page):
        return asked(url="https://www.linkedin.com/voyager/api/x?action=createMessage", body=json.dumps({"message": {"body": {"text": text}, "conversationUrn": f"urn:li:msg_conversation:(urn:li:fsd_profile:{to},{thread})"}}), values=[],
                     page={"url": "https://www.linkedin.com/messaging/", "headings": ["Nora Quill"], **page})

    def test_only_the_approved_words_to_the_approved_person(self):
        self.assertEqual(door.wrong_message(self.event(), self.message(), who_is), "")
        self.assertIn("words", door.wrong_message(self.event(), self.message(text="Hi Nora!"), who_is))
        self.assertIn("thread", door.wrong_message(self.event(), self.message(thread="2-OTHER"), who_is))
        self.assertIn("on top", door.wrong_message(self.event(), self.message(headings=["Vera Stone"]), who_is))

    def test_without_a_known_thread_linkedins_number_says_whose_it_is(self):
        event = self.event(thread=None)
        self.assertEqual(door.wrong_message(event, self.message(people=[f"https://www.linkedin.com/in/{NORA}"]), who_is), "")
        self.assertIn("another", door.wrong_message(event, self.message(people=[f"https://www.linkedin.com/in/{VERA}"]), who_is))
        self.assertEqual(door.wrong_message(event, self.message(people=["https://www.linkedin.com/in/nora-quill"]), who_is), "")
        self.assertIsNone(door.wrong_message(event, self.message(people=["https://www.linkedin.com/in/ACoAA" + "X" * 25]), who_is))

    def test_what_carries_no_words_is_no_message(self):
        self.assertIsNone(door.wrong_message(self.event(), asked(url="https://www.linkedin.com/voyager/api/quota", body='{"count": 1}', values=[]), who_is))

    def invite(self, number, note=None, **card):
        event = {"kind": "connect", "target": "contact:1", "body": note or "", "card": {"who": "Nora Quill", "url": PEOPLE[NORA], "without_note": not note, **card}}
        return event, asked(url="https://www.linkedin.com/voyager/api/relationships", values=[], page={"url": PEOPLE[NORA], "headings": ["Nora Quill"]},
                            body=json.dumps({"invitee": {"inviteeUnion": {"memberProfile": f"urn:li:fsd_profile:{number}"}}, **({"customMessage": note} if note else {})}))

    def test_a_request_goes_to_the_person_it_names_not_to_whose_page_it_is_on(self):
        self.assertEqual(door.wrong_invite(*self.invite(NORA), who_is), "")
        self.assertEqual(door.wrong_invite(*self.invite(NORA, "Hi Nora"), who_is), "")
        self.assertIn("somebody else", door.wrong_invite(*self.invite(VERA), who_is))  # "People also viewed", beside Nora's profile

    def test_a_request_to_somebody_whose_profile_nobody_noted_never_goes(self):
        self.assertIn("profile", door.wrong_invite(*self.invite(NORA, url=None), who_is))

    def test_another_note_than_the_approved_one(self):
        event, _ = self.invite(NORA, "Hi Nora")
        self.assertIn("note", door.wrong_invite(event, self.invite(NORA, "Hi there")[1], who_is))


class MakeTests(unittest.TestCase):
    def test_numbers_and_what_the_person_wrote_make_no_difference(self):
        one = asked(url="https://a.test/jobs/8912/save?x=1", body='{"first": "Asha", "step": "contact"}', values=[["First", "Asha"]])
        two = asked(url="https://a.test/jobs/77/save?x=1", body='{"first": "Ravi", "step": "contact"}', values=[["First", "Ravi"]])
        self.assertEqual(door.make(one), door.make(two))
        self.assertNotEqual(door.make(one), door.make({**two, "body": '{"first": "Ravi", "step": "review"}'}))

    def test_whatever_could_be_a_switch_makes_a_difference(self):
        for one, two in (({"status": 0}, {"status": 1}), ({"final": False}, {"final": True}), ({"action": "save-draft"}, {"action": "submit-application"}),
                         ({"queryId": "messengerConversations.0d5e6781bbee71c3e51c8843c6519f48"}, {"queryId": "invitations.1a2b3c81bbee71c3e51c8843c6519f48"})):
            self.assertNotEqual(door.make(asked(body=json.dumps(one))), door.make(asked(body=json.dumps(two))), one)

    def test_what_nobody_can_read_has_no_make(self):
        for body in ("\x08\x01binary", "\x08 a=b \x01 c", "0A4=\n3"):
            self.assertIsNone(door.make(asked(body=body)), body)

    def test_a_form_with_files_has_one_make_whatever_its_boundary(self):
        form = lambda edge, step: f'--{edge}\r\nContent-Disposition: form-data; name="step"\r\n\r\n{step}\r\n--{edge}\r\nContent-Disposition: form-data; name="cv"; filename="a.pdf"\r\nContent-Type: application/pdf\r\n\r\n%PDF-1.7 x=y\r\n--{edge}--'
        self.assertEqual(door.make(asked(body=form("X7a", "last"))), door.make(asked(body=form("Qz99", "last"))))
        self.assertNotEqual(door.make(asked(body=form("X7a", "last"))), door.make(asked(body=form("X7a", "draft"))))


if __name__ == "__main__":
    unittest.main()
