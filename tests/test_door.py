"""What may leave the agent's browser: kabootar/door.py and the hub's part of it. No model and no browser is asked here."""

import itertools
import json
import tempfile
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
        self.thought = []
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
            return self.says.get("same") or {"same": True}
        if system == door.THANKS:
            return {"sent": self.says.get("thanks", False)}
        if isinstance(self.says[which], Exception):
            raise self.says[which]
        return self.says[which]

    def may(self, question):
        return self.hub.leaving("asker", question)

    def proposed(self):
        return ledger.propose("asker", "apply", f"job:{next(JOBS)}", "Apply", None, json.dumps(FORM), "It fits.", json.dumps({"company": "Acme", "title": "AI Engineer"}))["id"]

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


class LinkedInTests(unittest.TestCase):
    """A message the bot puts into LinkedIn by hand, after our program lost its way there."""

    def event(self, **card):
        return {"kind": "message", "target": "contact:1", "body": "Hi Linnea, thanks for the note.", "card": {"who": "Linnea Zhang", "thread": "https://www.linkedin.com/messaging/thread/2-MjIyMjViMT==/", **card}}

    def message(self, text="Hi Linnea, thanks for the note.", thread="2-MjIyMjViMT==", **page):
        return asked(url="https://www.linkedin.com/voyager/api/x?action=createMessage", body=json.dumps({"message": {"body": {"text": text}, "conversationUrn": f"urn:li:msg_conversation:(urn:li:fsd_profile:me,{thread})"}}), values=[],
                     page={"url": "https://www.linkedin.com/messaging/", **page})

    def test_only_the_approved_words_to_the_approved_person(self):
        self.assertEqual(door.wrong_message(self.event(), self.message()), "")
        self.assertIn("words", door.wrong_message(self.event(), self.message(text="Hi Linnea!")))
        self.assertIn("thread", door.wrong_message(self.event(), self.message(thread="2-OTHER")))

    def test_without_a_known_thread_the_name_and_the_profile_must_be_on_the_page(self):
        event = self.event(thread=None, url="https://www.linkedin.com/in/linnea-zhang/")
        good = {"headings": ["Linnea Zhang"], "people": ["https://www.linkedin.com/in/linnea-zhang"]}
        self.assertEqual(door.wrong_message(event, self.message(**good)), "")
        self.assertTrue(door.wrong_message(event, self.message(**{**good, "people": ["https://www.linkedin.com/in/somebody"]})))
        self.assertTrue(door.wrong_message(event, self.message(**{**good, "headings": ["Vasudha Tucker"]})))


class MakeTests(unittest.TestCase):
    def test_numbers_and_what_the_person_wrote_make_no_difference(self):
        one = asked(url="https://a.test/jobs/8912/save?x=1", body='{"first": "Asha", "step": "contact"}', values=[["First", "Asha"]])
        two = asked(url="https://a.test/jobs/77/save?x=2", body='{"first": "Ravi", "step": "contact"}', values=[["First", "Ravi"]])
        self.assertEqual(door.make(one), door.make(two))
        self.assertNotEqual(door.make(one), door.make({**two, "body": '{"first": "Ravi", "step": "review"}'}))


if __name__ == "__main__":
    unittest.main()
