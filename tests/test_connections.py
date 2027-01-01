"""Who the person is already connected to, and what a proposal to a person must carry. Run through the real CLI."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jh import db, profiles

REPO = Path(__file__).resolve().parent.parent
APPROVER = "telegram:1"
NOTE = "Hi Asha, I saw your post about the agents role."
HEADER = "First Name,Last Name,URL,Email Address,Company,Position,Connected On\n"
ASHA = "https://www.linkedin.com/in/asha-verma-1"


def day(offset=0):
    return (datetime.now(timezone.utc) + timedelta(days=offset)).date().isoformat()


class ProfileUrlTests(unittest.TestCase):
    def test_every_spelling_of_one_profile_is_one_url(self):
        for url in (ASHA + "/", ASHA + "?utm_source=share", "http://linkedin.com/in/asha-verma-1", "linkedin.com/in/Asha-Verma-1/",
                    "https://in.linkedin.com/in/asha-verma-1", ASHA + "/details/experience/", "https://www.linkedin.com/comm/in/asha-verma-1?midToken=x", f" {ASHA}#top "):
            self.assertEqual(profiles.canonical(url), ASHA, url)

    def test_encoded_letters_match_plain_ones(self):
        self.assertEqual(profiles.canonical("https://www.linkedin.com/in/n%C3%BA%C3%B1ez"),
                         profiles.canonical("https://www.linkedin.com/in/núñez/"))

    def test_an_internal_id_keeps_its_capitals(self):
        self.assertEqual(profiles.canonical("https://www.linkedin.com/in/ACoAAB12xY/"), "https://www.linkedin.com/in/ACoAAB12xY")

    def test_other_urls_only_lose_the_ending(self):
        self.assertEqual(profiles.canonical("https://github.com/Asha/"), "https://github.com/Asha")
        self.assertIsNone(profiles.canonical(""))


class ConnectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "workspace"
        self.jh("init")
        settings = self.home / "profile" / "preferences.toml"
        settings.write_text(settings.read_text().replace("approvers = []", f'approvers = ["{APPROVER}"]'))
        self.note = Path(self.tmp.name) / "note.txt"
        self.note.write_text(NOTE)

    def jh(self, *args, expect=0):
        run = subprocess.run([sys.executable, "-m", "jh.cli", *args, "--json"], cwd=REPO, capture_output=True, text=True,
                             env={**os.environ, "JH_HOME": str(self.home)})
        self.assertEqual(run.returncode, expect, run.stdout + run.stderr)
        return json.loads(run.stdout)

    def rows(self, sql, *params):
        with closing(sqlite3.connect(self.home / "jh.db")) as conn:
            conn.row_factory = sqlite3.Row
            found = [dict(row) for row in conn.execute(sql, params)]
            conn.commit()
        return found

    def import_connections(self, *lines, as_of=None):
        path = Path(self.tmp.name) / "Connections.csv"
        path.write_text(HEADER + "\n".join(lines) + "\n")
        return self.jh("contact", "import-linkedin", str(path), "--as-of", as_of or day(-9))

    def connected_asha(self):
        self.import_connections(f"Asha,Verma,{ASHA},,Acme,Data Scientist,01 Jan 2020")
        return self.rows("SELECT id FROM contacts")[0]["id"]

    def stranger(self, connected="no"):
        return self.jh("contact", "add", "Ravi Rao", "--company", "Globex", "--kind", "hiring-manager", "--profile-url",
                       "https://www.linkedin.com/in/ravi-rao/", "--connected", connected)["id"]

    def propose(self, target, kind="connect", expect=0, text=True, why=True, as_it_is="a test"):
        extra = [*(["--payload", str(self.note)] if text else []), *(["--why", "Hires for the agents role"] if why else [])]
        return self.jh("act", "propose", "--kind", kind, "--target", target, *extra, *(["--as-it-is", as_it_is] if as_it_is else []), expect=expect)

    def test_words_that_read_like_a_mass_mailing_are_not_proposed_until_changed_or_kept_on_purpose(self):
        first, second = f"contact:{self.connected_asha()}", f"contact:{self.stranger()}"
        self.note.write_text("Hi Asha, your talk on agents that fail in production stayed with me. Could we talk?")
        self.propose(first, "message", as_it_is=None)
        self.propose(first, "message", as_it_is=None)  # the same person again is a new version, not a copy
        self.propose(second, "message", expect=2, as_it_is=None)
        self.propose(second, "message", as_it_is="both were on that panel")

    # --- one person, one record

    def test_a_connection_met_again_with_a_slash_stays_one_connected_person(self):
        contact_id = self.connected_asha()
        again = self.jh("contact", "add", "Asha Verma", "--company", "Globex", "--kind", "hiring-manager", "--profile-url", ASHA + "/")
        self.assertEqual((again["id"], again["created"], again["connected"]), (contact_id, False, "yes"))
        row = self.jh("contact", "show", str(contact_id))["contact"]
        self.assertEqual((row["kind"], row["connected"], row["company"]), ("hiring-manager", "yes", "Globex"))

    def test_the_same_name_elsewhere_is_reported(self):
        contact_id = self.connected_asha()
        again = self.jh("contact", "add", "asha verma", "--company", "Globex")
        self.assertEqual([(row["id"], row["connected"]) for row in again["same_name"]], [(contact_id, "yes")])

    def test_an_older_export_does_not_undo_what_was_learned_later(self):
        contact_id = self.connected_asha()
        self.jh("contact", "set", str(contact_id), "company=Globex", "title=Head of AI")
        self.import_connections(f"Asha,Verma,{ASHA},,Acme,Data Scientist,01 Jan 2020")
        row = self.jh("contact", "show", str(contact_id))["contact"]
        self.assertEqual((row["company"], row["title"]), ("Globex", "Head of AI"))

    def test_find_people_by_name_and_by_connection(self):
        contact_id = self.connected_asha()
        self.stranger()
        self.assertEqual([row["id"] for row in self.jh("contact", "list", "--name", "verma")["contacts"]], [contact_id])
        self.assertEqual([row["id"] for row in self.jh("contact", "list", "--connected", "yes")["contacts"]], [contact_id])

    def test_the_path_puts_a_connection_before_a_stranger_with_a_better_role(self):
        contact_id = self.connected_asha()
        self.jh("contact", "set", str(contact_id), "company=Globex", "kind=leader")
        ravi = self.stranger()
        self.rows("INSERT INTO jobs (company_id, title, first_seen, last_seen) SELECT id, 'Role', '2026-01-01', '2026-01-01' "
                  "FROM companies WHERE name = 'Globex'")
        people = self.jh("contact", "path", "1")["contacts"]
        self.assertEqual([(row["id"], row["connected"]) for row in people], [(contact_id, "yes"), (ravi, "no")])

    # --- proposals

    def test_no_connection_request_to_a_connection_however_the_target_is_written(self):
        contact_id = self.connected_asha()
        for target in (f"contact:{contact_id}", ASHA + "/", f"linkedin:{ASHA}", "Asha Verma (linkedin.com/in/asha-verma-1)"):
            self.assertIn("already connected", self.propose(target, expect=2)["error"], target)
        self.assertEqual(self.propose(f"contact:{contact_id}", kind="first_message_known")["state"], "proposed")

    def test_a_connection_request_needs_a_recorded_person_checked_lately(self):
        self.assertIn("jh contact add", self.propose("https://www.linkedin.com/in/nobody/", expect=2)["error"])
        unknown = self.jh("contact", "add", "Una Known", "--profile-url", "https://www.linkedin.com/in/una")["id"]
        self.assertIn("open the profile", self.propose(f"contact:{unknown}", expect=2)["error"])
        ravi = self.stranger()
        self.rows("UPDATE contacts SET connected_as_of = ? WHERE id = ?", day(-4), ravi)
        self.assertIn("open the profile", self.propose(f"contact:{ravi}", expect=2)["error"])
        self.jh("contact", "set", str(ravi), "connected=no")
        self.assertEqual(self.propose(f"contact:{ravi}")["state"], "proposed")

    def test_no_second_request_while_one_is_pending(self):
        ravi = self.stranger()
        event_id = self.propose(f"contact:{ravi}")["id"]
        self.jh("act", "approve", str(event_id), "--by", APPROVER)
        self.jh("act", "start", str(event_id))
        self.jh("act", "done", str(event_id), "--seen", "pending on the profile")
        self.assertEqual(self.jh("contact", "show", str(ravi))["contact"]["connected"], "pending")
        self.note.write_text("Another try")
        self.assertIn("already sent", self.propose(f"contact:{ravi}", expect=2)["error"])

    def test_approval_and_the_last_check_refuse_once_connected(self):
        ravi = self.stranger()
        event_id = str(self.propose(f"contact:{ravi}")["id"])
        self.jh("contact", "set", str(ravi), "connected=yes")
        self.assertIn("already connected", self.jh("act", "approve", event_id, "--by", APPROVER, expect=2)["error"])
        self.jh("contact", "set", str(ravi), "connected=no")
        self.jh("act", "approve", event_id, "--by", APPROVER)
        self.jh("contact", "set", str(ravi), "connected=yes")
        self.assertIn("already connected", self.jh("act", "check", event_id, expect=2)["error"])
        self.assertIn("already connected", self.jh("act", "start", event_id, expect=2)["error"])

    def test_a_message_needs_its_words_and_its_reason_and_both_are_kept(self):
        target = f"contact:{self.connected_asha()}"
        for kind in ("message", "referral_ask", "email_send", "follow_up"):
            self.assertIn("--payload", self.propose(target, kind, expect=2, text=False)["error"])
            self.assertIn("--why", self.propose(target, kind, expect=2, why=False)["error"])
        event_id = self.propose(target, "message")["id"]
        self.note.unlink()  # drafts live in /tmp and vanish; the approved words must not
        row = self.rows("SELECT * FROM events WHERE id = ?", event_id)[0]
        self.assertEqual((row["body"], row["reason"]), (NOTE, "Hires for the agents role"))
        self.jh("act", "approve", str(event_id), "--by", APPROVER)
        self.assertEqual(self.jh("act", "check", str(event_id))["body"], NOTE)

    def test_an_empty_or_missing_payload_is_no_wording(self):
        target = f"contact:{self.connected_asha()}"
        self.note.write_text("  \n")
        self.propose(target, "message", expect=2)
        self.note.write_text('{"draft": "Hi"}')
        self.assertIn("not JSON", self.propose(target, "message", expect=2)["error"])
        self.note.unlink()
        self.propose(target, "message", expect=2)

    def test_new_words_make_a_new_request_and_the_old_button_is_dead(self):
        target = f"contact:{self.connected_asha()}"
        first = self.propose(target, "message")
        self.assertTrue(self.propose(target, "message")["existing"])
        self.note.write_text("Hi Asha, a shorter one.")
        second = self.propose(target, "message")
        self.assertNotEqual(second["id"], first["id"])
        self.jh("act", "approve", str(first["id"]), "--by", APPROVER, expect=2)
        self.jh("act", "approve", str(second["id"]), "--by", APPROVER)
        self.note.write_text("Third version.")
        self.assertIn("approved", self.propose(target, "message", expect=2)["error"])

    def test_an_old_expired_message_never_approves_new_words(self):
        target = f"contact:{self.connected_asha()}"
        first = self.propose(target, "message")["id"]
        self.rows("UPDATE events SET expires_at = '2000-01-01T00:00:00Z'")
        self.note.write_text("New words")
        self.assertNotEqual(self.propose(target, "message")["id"], first)
        self.jh("act", "approve", str(first), "--by", APPROVER, expect=2)

    def test_auto_never_writes_first_to_someone_the_person_knows(self):
        settings = self.home / "profile" / "preferences.toml"
        settings.write_text(settings.read_text().replace('message = "ask"', 'message = "auto"').replace('connect = "ask"', 'connect = "auto"'))
        self.assertEqual(self.propose(f"contact:{self.connected_asha()}", "message")["state"], "proposed")
        self.assertEqual(self.propose(f"contact:{self.stranger()}", "message")["state"], "approved")

    def test_the_bot_can_withdraw_its_own_request(self):
        event_id = str(self.propose(f"contact:{self.connected_asha()}", "message")["id"])
        self.assertEqual(self.jh("act", "withdraw", event_id)["state"], "expired")
        self.jh("act", "approve", event_id, "--by", APPROVER, expect=2)
        self.jh("act", "withdraw", event_id, expect=2)


class MigrationTests(unittest.TestCase):
    def test_duplicates_merge_and_stay_connected(self):
        with tempfile.TemporaryDirectory() as folder, closing(db.connect(Path(folder) / "jh.db")) as conn:
            steps, db.MIGRATIONS[:] = list(db.MIGRATIONS), db.MIGRATIONS[:4]
            try:
                db.migrate(conn)
            finally:
                db.MIGRATIONS[:] = steps
            add = ("INSERT INTO contacts (id, name, title, as_of, kind, strength, profile_url, email, last_contact, do_not_contact, "
                   "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '2026-12-18', '2026-12-18')")
            conn.execute(add, (1, "Asha Verma", "Data Scientist", "2026-12-18", "first-degree", 5, ASHA, "a@x.test", "2026-06-01", 0))
            conn.execute(add, (2, "Asha Verma", "Head of AI", "2026-12-26", "hiring-manager", None, ASHA + "/", None, None, 1))
            conn.execute(add, (3, "Ravi Rao", None, "2026-12-26", "stranger", None, "https://www.linkedin.com/in/ravi/", None, None, 0))
            for event_id, target in ((1, "contact:1"), (2, "contact:2"), (3, "contact:3")):
                conn.execute("INSERT INTO events (id, created_at, direction, kind, target, state, idem_key) "
                             "VALUES (?, '2026-12-26', 'out', 'connect', ?, 'proposed', ?)", (event_id, target, f"connect:{target}"))
            conn.commit()
            db.migrate(conn)
            asha, ravi = [dict(row) for row in conn.execute("SELECT * FROM contacts ORDER BY id")]
            targets = [row[0] for row in conn.execute("SELECT target FROM events ORDER BY id")]
        self.assertEqual({key: asha[key] for key in ("id", "title", "kind", "strength", "email", "last_contact", "do_not_contact", "connected", "connected_as_of")},
                         {"id": 1, "title": "Head of AI", "kind": "hiring-manager", "strength": 5, "email": "a@x.test", "last_contact": "2026-06-01",
                          "do_not_contact": 1, "connected": "yes", "connected_as_of": "2026-12-18"})
        self.assertEqual((ravi["profile_url"], ravi["connected"]), ("https://www.linkedin.com/in/ravi", None))
        self.assertEqual(targets, ["contact:1", "contact:1", "contact:3"])


if __name__ == "__main__":
    unittest.main()
