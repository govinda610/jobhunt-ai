"""Print HTML to PDF with a running Chrome over the DevTools protocol (stdlib only), or have the safe do it (jh/safe.py) for an
account that may not touch the browser.

The server's Chrome runs as another user and cannot read the bot's files, so the HTML is sent as text
(Page.setDocumentContent) in a new tab and the PDF comes back as base64. The endpoint is JH_CHROME_CDP
(default http://127.0.0.1:9333)."""

import base64
import json
import os
import re
import socket
import struct
import urllib.error
import urllib.request
from urllib.parse import urlparse

from jh import safe
from jh.shared import UsageError

DEFAULT_ENDPOINT = "http://127.0.0.1:9333"
TIMEOUT = 60
PAGE_SIZES = {"A4": (8.27, 11.69), "Letter": (8.5, 11.0)}  # inches


# A document may only use what it carries itself. Without this, a page address in a template would be printed into the PDF.
SELF_CONTAINED = ("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; "
                  "font-src data:; img-src data:\">")


def sealed(html):
    """`html` with the rule above as the first thing in its head."""
    head = re.search(r"<head[^>]*>", html, re.IGNORECASE) or re.match(r"\s*<!doctype[^>]*>", html, re.IGNORECASE)
    at = head.end() if head else 0
    return html[:at] + SELF_CONTAINED + html[at:]


def print_pdf(html, page_size=None, scale=1.0):
    """PDF bytes of `html`. page_size None keeps the page's own CSS @page size; "A4" or "Letter" overrides it."""
    if safe.on():
        return base64.b64decode(safe.call("print", {"html": html, "page_size": page_size, "scale": scale})["pdf"])
    endpoint = os.environ.get("JH_CHROME_CDP", DEFAULT_ENDPOINT)
    try:
        with urllib.request.urlopen(f"{endpoint}/json/version", timeout=10) as response:
            browser_url = json.load(response)["webSocketDebuggerUrl"]
    except (urllib.error.URLError, OSError) as error:
        raise UsageError(f"no Chrome at {endpoint} ({error}); start it or set JH_CHROME_CDP")
    with Connection(browser_url) as chrome:
        room = chrome.call("Target.createBrowserContext", disposeOnDetach=True)["browserContextId"]  # without anybody's logins
        target = chrome.call("Target.createTarget", url="about:blank", browserContextId=room)["targetId"]
        try:
            session = chrome.call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
            frame = chrome.call("Page.getFrameTree", session=session)["frameTree"]["frame"]["id"]
            chrome.call("Page.setDocumentContent", session=session, frameId=frame, html=sealed(html))
            chrome.call("Runtime.evaluate", session=session, awaitPromise=True,
                        expression="document.fonts.ready.then(() => new Promise(r => setTimeout(r, 50)))")
            options = {"printBackground": True, "scale": scale, "preferCSSPageSize": page_size is None}
            if page_size:
                options["paperWidth"], options["paperHeight"] = PAGE_SIZES[page_size]
            data = chrome.call("Page.printToPDF", session=session, **options)["data"]
        finally:
            chrome.call("Target.disposeBrowserContext", browserContextId=room)
    return base64.b64decode(data)


class Connection:
    """One WebSocket to Chrome; `call` sends a command and waits for its answer, skipping events."""

    def __init__(self, url):
        parsed = urlparse(url)
        self.sock = socket.create_connection((parsed.hostname, parsed.port), timeout=TIMEOUT)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {parsed.path} HTTP/1.1\r\nHost: {parsed.netloc}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        reply = b""
        while b"\r\n\r\n" not in reply:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("Chrome closed the connection during the handshake")
            reply += chunk
        if b" 101 " not in reply.split(b"\r\n", 1)[0]:
            raise ConnectionError(f"Chrome refused the WebSocket: {reply.split(b'\r\n', 1)[0].decode()}")
        self.buffer = reply.split(b"\r\n\r\n", 1)[1]
        self.next_id = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.sock.close()

    def call(self, method, session=None, **params):
        self.next_id += 1
        message = {"id": self.next_id, "method": method, "params": params}
        if session:
            message["sessionId"] = session
        self.send(json.dumps(message).encode())
        while True:
            answer = json.loads(self.receive())
            if answer.get("id") == self.next_id:
                if "error" in answer:
                    raise RuntimeError(f"{method}: {answer['error'].get('message')}")
                return answer.get("result", {})

    def send(self, payload, opcode=0x1):
        mask = os.urandom(4)
        size = len(payload)
        if size < 126:
            header = struct.pack("!BB", 0x80 | opcode, 0x80 | size)
        elif size < 1 << 16:
            header = struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, size)
        else:
            header = struct.pack("!BBQ", 0x80 | opcode, 0x80 | 127, size)
        self.sock.sendall(header + mask + bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload)))

    def receive(self):
        """One whole text message (fragments joined; pings answered)."""
        message = b""
        while True:
            first, second = self.read(2)
            size = second & 0x7F
            if size == 126:
                size = struct.unpack("!H", self.read(2))[0]
            elif size == 127:
                size = struct.unpack("!Q", self.read(8))[0]
            payload = self.read(size)
            opcode = first & 0x0F
            if opcode == 0x9:
                self.send(payload, opcode=0xA)
                continue
            if opcode == 0x8:
                raise ConnectionError("Chrome closed the connection")
            message += payload
            if first & 0x80:
                return message.decode()

    def read(self, count):
        while len(self.buffer) < count:
            chunk = self.sock.recv(max(65536, count - len(self.buffer)))
            if not chunk:
                raise ConnectionError("Chrome closed the connection")
            self.buffer += chunk
        data, self.buffer = self.buffer[:count], self.buffer[count:]
        return data
