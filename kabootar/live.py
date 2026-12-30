"""What the bot is writing right now. An add-on inside Pots (bot/live) passes on every answer while the model writes it; here it
becomes a few plain events for the app, and Stop goes the other way.

Events, one JSON object a line:
  {"at": "begin", "chats": [...]}       it started on something for these chats
  {"at": "step", "step": {...}}         one thing it does, in words (workspace.step_of)
  {"at": "text", "n", "from", "text"}   words of its answer; "to": the chat, once that is known; "whole": the answer is complete
  {"at": "end", "stopped": bool}        this piece of work is over
  {"at": "news", "n": NUMBER}           something was written in the log: the app reads it (`chat`)"""

import json
import os
import queue
import shutil
import socket
import subprocess
import threading
import time

from kabootar import workspace

QUIET = 15  # seconds without a word until a sign of life, so that neither nginx nor a phone gives the line up
MOST_WAITING = 2000  # events an app may be behind before its line is closed: it comes back and starts from now


class Live:
    def __init__(self, bot_dir):
        self.bot_dir = bot_dir
        self.listeners = set()
        self.lock = threading.Lock()
        self.now = None  # the piece of work that is going on: what somebody who opens the app now has missed
        self.link = None
        threading.Thread(target=self.follow, daemon=True).start()
        threading.Thread(target=self.watch_log, daemon=True).start()

    # ------------------------------------------------------------ from the bot

    def follow(self):
        while True:
            try:
                with socket.socket(socket.AF_UNIX) as link:
                    link.connect(str(self.bot_dir.parents[1] / "live.sock"))
                    self.link = link
                    for line in link.makefile(encoding="utf-8"):
                        self.heard(json.loads(line))
            except (OSError, ValueError):
                pass
            except Exception as error:  # noqa: BLE001 - the bot's records are busy, say: this line goes on
                print(f"live: {error!r}", flush=True)
            self.link = None
            if self.now:  # the bot went away in the middle of it
                self.tell({"at": "end", "stopped": False})
            time.sleep(2)

    def heard(self, event):
        at = event["at"]
        if at == "begin":
            if not self.now:
                self.tell({"at": "begin", "chats": workspace.working_in(self.bot_dir), "since": int(time.time() * 1000)})
        elif at == "think":
            self.tell({"at": "think"})
        elif at == "step":
            self.tell({"at": "step", "step": workspace.step_of(event["name"], event["args"])})
        elif at == "text":
            said = {"at": "text", "n": f"{event['run']}.{event['n']}", "from": event["from"], "text": event["text"]}
            if event.get("whole"):
                said |= {"whole": True, "to": workspace.chat_of(*channel_and_place(event["to"]))}
            self.tell(said)
        elif at == "end":
            if event["stopped"]:
                self.tell({"at": "end", "stopped": True})
            else:
                threading.Thread(target=self.maybe_over, daemon=True).start()

    def maybe_over(self):
        """An answer ended: it goes on after its next step, unless nothing is left to do."""
        for wait in (0.4, 1, 2, 4):
            time.sleep(wait)
            if not workspace.main_is_busy(self.bot_dir):
                if self.now:
                    self.tell({"at": "end", "stopped": False})
                return

    # ------------------------------------------------------------ to the apps

    def tell(self, event):
        with self.lock:
            if event["at"] == "begin":
                self.now = {"begin": event, "steps": [], "texts": {}}
            elif event["at"] == "end":
                self.now = None
            elif self.now and event["at"] == "step":
                self.now["steps"] = [*self.now["steps"], event][-40:]
            elif self.now and event["at"] == "text":
                had = self.now["texts"].get(event["n"], {"text": ""})
                self.now["texts"][event["n"]] = {**had, **event, "from": 0, "text": had["text"][:event["from"]] + event["text"]}
            for listener in list(self.listeners):
                try:
                    listener.put_nowait(event)
                except queue.Full:
                    self.listeners.discard(listener)

    def events(self):
        """Everything of the work that is going on, then each event as it comes. None: nothing new for a while."""
        mine = queue.Queue(MOST_WAITING)
        with self.lock:
            self.listeners.add(mine)
            missed = [self.now["begin"], *self.now["steps"], *self.now["texts"].values()] if self.now else [{"at": "idle"}]
        try:
            yield from missed
            while mine in self.listeners:
                try:
                    yield mine.get(timeout=QUIET)
                except queue.Empty:
                    yield None
        finally:
            self.listeners.discard(mine)

    def watch_log(self):
        """Say it when a line is added to the bot's log, so that the app need not ask again and again."""
        newest = None
        while True:
            if self.listeners:
                try:
                    found = workspace.newest_line(self.bot_dir)
                    if newest is not None and found != newest:
                        self.tell({"at": "news", "n": found[0]})
                    newest = found
                except Exception as error:  # noqa: BLE001 - the app still asks by itself, only later
                    print(f"live: {error!r}", flush=True)
            time.sleep(0.4)

    # ------------------------------------------------------------ stop

    def stop(self, call):
        """End what the bot is doing: the answer it is writing, its helpers, and the commands they run. `call(method, path, body)` asks Pots."""
        reached = self.say_to_bot({"do": "stop"})
        helpers = call("POST", "/children/stop", {"all": True, "by": "the person, in the app"})
        if shutil.which("systemctl"):
            subprocess.run(["systemctl", "--user", "stop", "--no-block", f"pots-*-{self.bot_dir.name}-*.scope"], capture_output=True, timeout=15, check=False,
                           env={"XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}", **os.environ})  # a service of the system isn't told where the person's own systemd is
        return {"stopped": reached, "helpers": 0 if "No children" in str(helpers) else str(helpers).count("Stopped ")}

    def go(self):
        """They wrote something new: a stop that is still waiting for its moment must not end the answer to that."""
        self.say_to_bot({"do": "go"})

    def say_to_bot(self, line):
        try:
            self.link.sendall(json.dumps(line).encode() + b"\n")
            return True
        except (OSError, AttributeError):
            return False


def channel_and_place(address):
    """("telegram", "") or ("terminal", "dm-name--chat") of where a message goes."""
    channel, _, rest = str(address).partition(":")
    return channel, rest.lstrip("#@").split("/")[0]
