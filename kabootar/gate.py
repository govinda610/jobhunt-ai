"""The socket the bots ask through. The kernel says which Unix account is calling, so a bot can only ever ask for its
own person, and there is no secret to steal. A bot can ask, check and report; it cannot say yes (kabootar/ledger.py)."""

import json
import os
import pwd
import socket
import socketserver
import struct
import sys

from kabootar import ledger, store


FROM_THE_SAFE = ("leaving", "left")  # a bot could teach the door wrong things with made-up requests


def peer_user(link):
    """The account name of the process at the other end of a Unix socket."""
    if sys.platform == "linux":
        _, uid, _ = struct.unpack("3i", link.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    else:  # macOS, for development: struct xucred from LOCAL_PEERCRED
        uid = struct.unpack("2I", link.getsockopt(0, 1, 76)[:8])[1]
    return pwd.getpwuid(uid).pw_name


class Ask(socketserver.StreamRequestHandler):
    timeout = 30

    def handle(self):
        try:
            person = self.server.only or store.one("SELECT id FROM people WHERE unix_user = ?", peer_user(self.request).removesuffix("-safe"))  # their safe (kabootar/safe.py) speaks for the same person
            if person is None:
                return self.answer({"refused": "this account has no person in Kabootar"})
            asked = json.loads(self.rfile.readline(2_000_000))
            if asked["op"] in FROM_THE_SAFE and not self.server.only and not peer_user(self.request).endswith("-safe"):
                return self.answer({"refused": "only their safe may ask that"})
            self.answer({"result": self.server.act(person["id"], asked.pop("op"), asked)})
        except ledger.act.remote.GateError as error:
            self.answer({"refused": str(error)})
        except LookupError as error:
            self.answer({"missing": str(error)})
        except (ValueError, TypeError, KeyError) as error:
            self.answer({"refused": f"bad request: {error}"})

    def answer(self, result):
        self.wfile.write(json.dumps(result, ensure_ascii=False).encode() + b"\n")


class Gate(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path, act, only=None):
        self.act = act  # (person, op, fields) -> result
        self.only = only  # the demo: one account plays several people, so each gets a socket of their own
        if os.path.exists(path):
            os.unlink(path)
        super().__init__(str(path), Ask)
        os.chmod(path, 0o666)  # anyone may knock; who they are decides what they get
