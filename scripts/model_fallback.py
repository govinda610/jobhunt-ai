#!/usr/bin/env python3
"""Keep a Pots bot on the best model that answers.

Usage: model_fallback.py --bot-json PATH --chain provider/a,provider/b,...

A chain entry may be `pots_name|pi_name` when the two tools name a model differently, for example
`agy/gemini-4-hydrogen|antigravity/gemini-4-hydrogen`: the first is written to bot.json, the second is probed.

Tries the models in order with one tiny `pi` call each and writes the first that answers into bot.json (Pots
reloads it within seconds). Because the chain is tried from the top, the bot returns to the preferred model as
soon as it recovers. Wakes the bot only when it switches. Exit 1 when no model in the chain answers.
Standard library only. `PI_CMD` and `WAKE_CMD` override the commands (used by the tests).
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PROBE = "reply with the single word: ok"
PROBE_TIMEOUT_SECONDS = 90


def answers(pi_cmd, model):
    try:
        result = subprocess.run(
            [pi_cmd, "--no-session", "--model", model, "-p", PROBE],
            capture_output=True, text=True, timeout=PROBE_TIMEOUT_SECONDS,
        )
    except (subprocess.TimeoutExpired, OSError):
        return False
    return result.returncode == 0 and bool(result.stdout.strip())


def write_model(bot_json, model):
    data = json.loads(bot_json.read_text())
    data["model"] = model
    with tempfile.NamedTemporaryFile("w", dir=bot_json.parent, delete=False) as temp:
        json.dump(data, temp, indent=2)
    os.replace(temp.name, bot_json)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bot-json", required=True, type=Path)
    parser.add_argument("--chain", required=True, help="comma-separated provider/model, best first")
    args = parser.parse_args()

    pi_cmd = os.environ.get("PI_CMD", "pi")
    wake_cmd = os.environ.get("WAKE_CMD", "pots")
    chain = []  # (name for bot.json, name for pi)
    for entry in args.chain.split(","):
        if entry.strip():
            pots_name, _, pi_name = entry.strip().partition("|")
            chain.append((pots_name, pi_name or pots_name))
    current = json.loads(args.bot_json.read_text())["model"]

    for model, pi_model in chain:
        if not answers(pi_cmd, pi_model):
            continue
        if model != current:
            write_model(args.bot_json, model)
            note = f"Model switched from {current} to {model}."
            wake = [wake_cmd, "wake", "--from", "model-fallback", "--note", note] if wake_cmd == "pots" else [wake_cmd, note]
            subprocess.run(wake, capture_output=True, text=True)
            print(note)
        return 0

    print("no model in the chain answered; keeping", current, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
