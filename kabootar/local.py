"""A small HTTP server on a Unix socket. The kernel says which account calls, so there is no password to steal."""

import json
import os
import socketserver
import traceback
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from jh import remote
from jh.shared import UsageError
from kabootar.gate import peer_user


class Answer(BaseHTTPRequestHandler):
    """Subclasses give `routes()` (name -> function of what was asked) and, if they have any, GET answers."""

    def why(self, error):
        """(status, what the app says) of a problem; None: nobody foresaw it."""
        if isinstance(error, LookupError):
            return 404, str(error)
        return (400, str(error)) if isinstance(error, (UsageError, remote.GateError)) else None

    def may(self, name):
        return peer_user(self.request) in self.server.friends

    def do_POST(self):
        length, name = int(self.headers.get("Content-Length") or 0), self.path.strip("/")
        self.work(self.routes().get(name), json.loads(self.rfile.read(length) or b"{}"), name)

    def stream(self, events, name):
        """Each thing as it happens: one JSON object a line, an empty line now and then."""
        if not self.may(name):
            return self.reply(403, {"error": "not for you"})
        self.send_response(200)
        self.end_headers()
        try:
            for event in events:
                self.wfile.write(b"\n" if event is None else json.dumps(event, ensure_ascii=False).encode() + b"\n")
        except OSError:
            events.close()  # the app was closed

    def work(self, do, asked, name=""):
        try:
            if not self.may(name):
                return self.reply(403, {"error": "not for you"})
            if do is None:
                return self.reply(404, {"error": "no such thing"})
            self.reply(200, do(asked))
        except Exception as error:  # noqa: BLE001 - the app shows a sentence, the journal keeps the rest
            code, said = self.why(error) or (500, f"something went wrong on my side ({type(error).__name__})")
            if code == 500:
                traceback.print_exc()
            self.reply(code, {"error": said})

    def reply(self, code, result):
        body = result if isinstance(result, bytes) else json.dumps(result, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def address_string(self):
        return "app"

    def log_message(self, *args):
        pass


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, path, handler, friends):
        self.friends = friends  # accounts that are answered
        Path(path).unlink(missing_ok=True)
        super().__init__(str(path), handler)
        os.chmod(path, 0o666)  # anyone may knock; the kernel says who it is
