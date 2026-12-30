"""`kabootar`: the person's Kabootar from any computer or agent, over its address for agents (kabootar/agents.py).

  kabootar login https://kabootar.example      asks for the key made in the app (Me, Other agents) and keeps it for this account
  kabootar tools                               what it can do
  kabootar jobs words="data analyst" limit=5   one tool, its settings as name=value; the answer is JSON
  kabootar ask "Which three jobs first?"       the first setting that is needed may stand alone"""

import getpass
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

KEPT = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "kabootar" / "login.json"


def call(login, method, asked=None):
    ask = urllib.request.Request(f"{login['url']}/mcp", json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": asked or {}}).encode(),
                                 {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "Authorization": f"Bearer {login['key']}"})
    try:
        with urllib.request.urlopen(ask, timeout=230) as said:
            found = json.load(said)
    except urllib.error.HTTPError as error:
        sys.exit("kabootar: this key doesn't open anything (any more). Make a new one in the app: Me, Other agents." if error.code == 401 else f"kabootar: the server said {error.code}")
    except OSError as error:
        sys.exit(f"kabootar: {login['url']} doesn't answer: {error}")
    if "error" in found:
        sys.exit(f"kabootar: {found['error']['message']}")
    return found["result"]


def sign_in(url):
    login = {"url": url.rstrip("/"), "key": os.environ.get("KABOOTAR_KEY") or getpass.getpass("The key from the app (it doesn't show): ").strip()}
    call(login, "tools/list")
    KEPT.parent.mkdir(parents=True, exist_ok=True)
    with os.fdopen(os.open(KEPT, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
        json.dump(login, file)
    print(f"Good. Kept in {KEPT}.")


def known():
    if os.environ.get("KABOOTAR_URL") and os.environ.get("KABOOTAR_KEY"):
        return {"url": os.environ["KABOOTAR_URL"].rstrip("/"), "key": os.environ["KABOOTAR_KEY"]}
    if not KEPT.exists():
        sys.exit("kabootar: not signed in. Run: kabootar login https://ADDRESS-OF-YOUR-KABOOTAR")
    return json.loads(KEPT.read_text())


def main():
    words = sys.argv[1:]
    if not words or words[0] in ("-h", "--help", "help"):
        return print(__doc__)
    if words[0] == "login":
        return sign_in(words[1]) if len(words) == 2 else sys.exit("kabootar: login needs the address, like https://kabootar.example")
    login = known()
    tools = {tool["name"]: tool for tool in call(login, "tools/list")["tools"]}
    if words[0] == "tools" or words[0] not in tools:
        for tool in tools.values():
            takes = tool["inputSchema"]
            print(tool["name"], *(f"{name}=..." if name in takes["required"] else f"[{name}=...]" for name in takes["properties"]), f"\n    {tool['description']}")
        return None if words[0] == "tools" else sys.exit(f"kabootar: no tool named {words[0]}")
    takes, asked = tools[words[0]]["inputSchema"], {}
    for word in words[1:]:
        name, is_, value = word.partition("=")
        alone = [*takes["required"], *takes["properties"]][:1]
        if is_ and name in takes["properties"]:
            asked[name] = value
        elif alone and alone[0] not in asked:
            asked[alone[0]] = word
        else:
            sys.exit(f"kabootar: {words[0]} doesn't know {word}")
    said = call(login, "tools/call", {"name": words[0], "arguments": asked})
    text = said["content"][0]["text"]
    if said.get("isError"):
        sys.exit(f"kabootar: {text}")
    found = json.loads(text)
    print(found["answer"] or found["note"] if words[0] == "ask" else json.dumps(found, indent=2, ensure_ascii=False))
    return None


if __name__ == "__main__":
    main()
