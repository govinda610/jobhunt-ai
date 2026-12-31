"""The person's safe (kabootar/safe.py): a program under an account of its own that holds their Google login, their key to the
browser and the browser's port. The bot can't open it; it can ask for a few exact things through the socket named in JH_SAFE."""

import http.client
import json
import os
import socket

from jh.shared import UsageError


class Line(http.client.HTTPConnection):
    """HTTP over a Unix socket."""

    def __init__(self, path, timeout):
        super().__init__("local", timeout=timeout)
        self.path = str(path)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


def on():
    return bool(os.environ.get("JH_SAFE"))


def call(what, body, timeout=180):
    """One request to the safe; `body` is JSON, or a file to stream. Returns its answer."""
    line = Line(os.environ["JH_SAFE"], timeout)
    try:
        if isinstance(body, dict):
            line.request("POST", f"/{what}", json.dumps(body).encode())
        else:
            line.request("POST", f"/{what}", body, {"Content-Length": str(os.fstat(body.fileno()).st_size)})
        answer = line.getresponse()
        result = json.loads(answer.read())
    except (OSError, http.client.HTTPException, ValueError) as error:
        raise UsageError(f"the safe did not answer ({error})") from None
    finally:
        line.close()
    if answer.status != 200:
        raise UsageError(result.get("error", "the safe refused"))
    return result
