"""The approval service (kabootar/), for accounts that have one. The ledger then belongs to another Unix user, so the
bot can ask for a yes but can never write one. JH_GATE names the service's socket. When it is set and the service is
down, everything outward is refused: falling back to the local ledger would be a way around it."""

import json
import os
import socket

TIMEOUT = 60  # the door may ask two models first


class GateError(Exception):
    """The service refused, or could not be reached."""


def on():
    return bool(os.environ.get("JH_GATE"))


def call(op, **fields):
    """One request, one answer, both a line of JSON. The service knows who is asking from the socket itself."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as link:
            link.settimeout(TIMEOUT)
            link.connect(os.environ["JH_GATE"])
            link.sendall(json.dumps({"op": op, **fields}).encode() + b"\n")
            with link.makefile("rb") as reader:
                answer = json.loads(reader.readline() or b"{}")
    except (OSError, ValueError) as error:
        raise GateError(f"the approval service did not answer ({error}): nothing may go out until it does") from None
    if "missing" in answer:
        raise LookupError(answer["missing"])
    if "refused" in answer or "result" not in answer:
        raise GateError(answer.get("refused") or "the approval service gave no answer")
    return answer["result"]
