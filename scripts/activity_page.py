#!/usr/bin/env python3
"""The bot's recent work as one HTML page: each wake, its thinking, every command it ran and what came back.

Usage: activity_page.py BOT_SQLITE OUT_DIR [--limit N]
Reads Pots' conversation journal (pi_entries) read-only and writes OUT_DIR/index.html, newest first. Run it from a
routine every couple of minutes; it costs no model call. Serve it as a Pots page (`pots page link activity`).
Standard library only."""

import argparse
import html
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

RESULT_CHARS = 1200
TEXT_CHARS = 3000
IST = timezone(timedelta(hours=5, minutes=30))
STYLE = """body{font:14px/1.45 -apple-system,system-ui,sans-serif;margin:0 auto;max-width:900px;padding:12px;
background:#fafafa;color:#222}h1{font-size:18px}.e{overflow:hidden;background:#fff;border:1px solid #e3e3e3;border-radius:8px;
padding:8px 10px;margin:8px 0}.m{color:#777;font-size:12px}pre{white-space:pre-wrap;overflow-wrap:anywhere;word-break:break-word;max-width:100%;box-sizing:border-box;
background:#f3f3f3;padding:6px;border-radius:6px;margin:4px 0;font-size:12px}.err{border-color:#e99}
.wake{border-left:4px solid #4a8}.child{border-left:4px solid #a7c}summary{cursor:pointer;color:#555}"""


def stamp(ms):
    if not ms:
        return ""
    return datetime.fromtimestamp(ms / 1000, IST).strftime("%d %b %H:%M:%S")


def clip(text, limit):
    text = text or ""
    return text if len(text) <= limit else text[:limit] + f"\n… ({len(text) - limit} more characters)"


def esc(text):
    return html.escape(text or "")


def part_html(part):
    kind = part.get("type")
    if kind == "thinking":
        return f"<details><summary>thinking</summary><pre>{esc(clip(part.get('thinking'), TEXT_CHARS))}</pre></details>"
    if kind == "text":
        return f"<pre>{esc(clip(part.get('text'), TEXT_CHARS))}</pre>"
    if kind == "toolCall":
        args = part.get("arguments") or {}
        shown = args.get("command") if isinstance(args, dict) and "command" in args else json.dumps(args, ensure_ascii=False)
        return f"<div><b>{esc(part.get('name'))}</b><pre>{esc(clip(shown, TEXT_CHARS))}</pre></div>"
    return ""


def message_html(message, who):
    role = message.get("role")
    content = message.get("content")
    parts = content if isinstance(content, list) else [{"type": "text", "text": str(content or "")}]
    if role == "toolResult":
        text = "\n".join(p.get("text", "") for p in parts if p.get("type") == "text")
        label = f"result of {esc(message.get('toolName'))}" + (" (error)" if message.get("isError") else "")
        return "err" if message.get("isError") else "", label, f"<pre>{esc(clip(text, RESULT_CHARS))}</pre>"
    if role == "user":
        return "wake", "wake", "".join(part_html(p) for p in parts)
    if role == "assistant":
        return "", f"bot ({esc(message.get('model') or '')})", "".join(part_html(p) for p in parts)
    return None


def render(rows):
    blocks = []
    for conversation, record in rows:
        try:
            entry = json.loads(record)
        except ValueError:
            continue
        who = "main" if conversation == 1 else f"child {conversation}"
        for message in entry.get("model") or []:
            shown = message_html(message, who)
            if shown is None:
                continue
            css, label, body = shown
            classes = " ".join(c for c in ("e", css, "child" if who != "main" else "") if c)
            blocks.append(f'<div class="{classes}"><div class="m">{stamp(message.get("timestamp"))} · {who} · '
                          f'{label}</div>{body}</div>')
    updated = datetime.now(IST).strftime("%d %b %H:%M")
    return (f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta http-equiv="refresh" content="60"><title>Career bot activity</title><style>{STYLE}</style>'
            f'<h1>What the bot is doing</h1><div class="m">newest first · updated {updated} · refreshes every minute'
            f'</div>{"".join(blocks)}')


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("bot_sqlite")
    parser.add_argument("out_dir")
    parser.add_argument("--limit", type=int, default=150, help="journal entries to show (default 150)")
    args = parser.parse_args()
    with sqlite3.connect(f"file:{args.bot_sqlite}?mode=ro", uri=True) as conn:
        rows = conn.execute("SELECT conversation_id, record FROM pi_entries ORDER BY id DESC LIMIT ?",
                            (args.limit,)).fetchall()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    temporary = out / "index.html.tmp"
    temporary.write_text(render(rows), encoding="utf-8")
    os.replace(temporary, out / "index.html")


if __name__ == "__main__":
    main()
