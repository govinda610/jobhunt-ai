#!/bin/sh
# Install or refresh the career agent in a Pots bot's workspace. Safe to run again.
# Usage: bot/install.sh [BOT_NAME]          (default: career; POTS_HOME defaults to ~/.pots)
#
# What it does:
#   1. creates the workspace (jh init) if needed
#   2. links skills/<name> into <workspace>/.pi/skills/ (links, so repo updates apply at once)
#   3. marks the workspace folder trusted in pi's trust file, so the bot loads its project skills
#   4. installs the operating instructions (bot/AGENTS.career.md) into the bot's AGENTS.md between markers
#   5. copies the per-bot MCP config (bot/mcp.json) to <workspace>/.pi/mcp.json
#   6. lets the app see the bot's words as they are written, and stop it (bot/live, a Pots add-on; loaded when Pots starts)
#   7. sets click_log in preferences.toml, so an approval needs a real Telegram button press
set -eu

repo=$(cd "$(dirname "$0")/.." && pwd)
bot=${1:-career}
pots_home=${POTS_HOME:-$HOME/.pots}
bot_dir=$pots_home/bots/$bot
workspace=$bot_dir/workspace

[ -d "$bot_dir" ] || { echo "install: no bot at $bot_dir (run: pots init)" >&2; exit 1; }

# 1. workspace
jh init --home "$workspace" >/dev/null

# 2. skills
mkdir -p "$workspace/.pi/skills"
for skill in "$repo"/skills/*/; do
    [ -f "$skill/SKILL.md" ] || continue
    ln -sfn "${skill%/}" "$workspace/.pi/skills/$(basename "$skill")"
done

# 3. trust (pi reads project skills only from trusted folders)
python3 - "$workspace" <<'EOF'
import json, os, sys
path = os.path.expanduser("~/.pi/agent/trust.json")
trust = json.load(open(path)) if os.path.exists(path) else {}
if not trust.get(sys.argv[1]):
    trust[sys.argv[1]] = True
    json.dump(trust, open(path, "w"), indent=2)
EOF

# 4. operating instructions between markers in AGENTS.md
python3 - "$bot_dir/AGENTS.md" "$repo/bot/AGENTS.career.md" <<'EOF'
import re, sys
target, block_file = sys.argv[1], sys.argv[2]
block = open(block_file).read().strip() + "\n"
text = open(target).read() if __import__("os").path.exists(target) else ""
pattern = re.compile(r"<!-- BEGIN jobhuntai.*?<!-- END jobhuntai -->\n?", re.S)
text = pattern.sub(block, text) if pattern.search(text) else text.rstrip("\n") + "\n\n" + block
open(target, "w").write(text)
EOF

# 5. per-bot MCP config
mkdir -p "$workspace/.pi"
cp "$repo/bot/mcp.json" "$workspace/.pi/mcp.json"

# 6. the add-on for the app
python3 - "$pots_home/settings.json" "$repo/bot/live" <<'EOF'
import json, os, sys
path, addon = sys.argv[1], sys.argv[2]
settings = json.load(open(path)) if os.path.exists(path) else {}
if addon not in settings.get("extensions", []):
    settings["extensions"] = [*settings.get("extensions", []), addon]
    json.dump(settings, open(path + ".new", "w"), indent=2)
    os.replace(path + ".new", path)
    print("install: restart Pots once, so that it loads", addon)
EOF

# 7. approvals need a real button press: point jh at Pots' message log (bot.sqlite, next to the workspace)
python3 - "$workspace/profile/preferences.toml" <<'EOF'
import re, sys
path = sys.argv[1]
text = open(path).read()
line = 'click_log = "../bot.sqlite"'
if re.search(r"^click_log\s*=", text, re.M):
    text = re.sub(r"^click_log\s*=.*$", line, text, count=1, flags=re.M)
else:  # a top-level key must come before the first [table]
    text = re.sub(r"^\[", line + "\n\n[", text, count=1, flags=re.M)
open(path, "w").write(text)
EOF

echo "installed: skills=$(ls "$workspace/.pi/skills" | wc -l | tr -d ' ') workspace=$workspace"
