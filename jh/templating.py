"""Fill a resume template with resume content: a small Mustache subset, stdlib only.

Tags (with the template's delimiters, `{{ }}` for HTML, `<< >>` for LaTeX): `{{name}}` a value, escaped for the
format, with `**text**` turned into bold; `{{#name}}...{{/name}}` repeats over a list, enters a mapping, or renders once
for a present value; `{{^name}}...{{/name}}` renders when the value is missing or empty; `{{.}}` the current item;
`{{! comment}}`. Names are looked up from the innermost item outward, and may be dotted (`basics.location.city`).
A section or comment tag alone on its line takes the line with it, so LaTeX gets no stray blank lines."""

import html
import re
from datetime import date

from jh import places

LATEX_SPECIALS = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{",
                  "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
                  # symbols the default TeX fonts lack, as math
                  "→": r"\ensuremath{\rightarrow}", "←": r"\ensuremath{\leftarrow}", "≈": r"\ensuremath{\approx}",
                  "≥": r"\ensuremath{\geq}", "≤": r"\ensuremath{\leq}", "×": r"\ensuremath{\times}",
                  "−": r"\ensuremath{-}"}
BOLD = re.compile(r"\*\*(.+?)\*\*")
BOLD_MARKUP = {"html": r"<b>\1</b>", "latex": r"\\textbf{\1}"}


def fill(text, data, fmt, delimiters):
    opener, closer = (re.escape(part) for part in delimiters)
    text = re.sub(rf"(?m)^[ \t]*({opener}[#^/!].*?{closer})[ \t]*\r?\n", r"\1", text)
    tokens = re.split(rf"{opener}\s*([#^/!]?)\s*(.*?)\s*{closer}", text, flags=re.DOTALL)
    tree, rest = parse(tokens, 0, None)
    if rest != len(tokens):
        raise ValueError("unexpected section end")
    return render(tree, [data], fmt)


def parse(tokens, start, section):
    """Nodes from tokens[start:] until the end of `section`: text strings, ("value", name) and
    ("section", name, inverted, children). Returns (nodes, index after the section's close tag)."""
    nodes, index = [], start
    while index < len(tokens):
        if tokens[index]:
            nodes.append(tokens[index])
        if index + 2 >= len(tokens):
            break
        kind, name = tokens[index + 1], tokens[index + 2]
        index += 3
        if kind in ("#", "^"):
            children, index = parse(tokens, index, name)
            nodes.append(("section", name, kind == "^", children))
        elif kind == "/":
            if name != section:
                raise ValueError(f"section end {name!r} does not match {section!r}")
            return nodes, index
        elif kind == "":
            nodes.append(("value", name))
    if section is not None:
        raise ValueError(f"section {section!r} is never closed")
    return nodes, len(tokens)


def render(nodes, stack, fmt):
    out = []
    for node in nodes:
        if isinstance(node, str):
            out.append(node)
        elif node[0] == "value":
            out.append(format_value(lookup(node[1], stack), fmt))
        else:
            _, name, inverted, children = node
            value = lookup(name, stack)
            if inverted:
                out.append("" if value else render(children, stack, fmt))
            elif isinstance(value, list):
                out.extend(render(children, stack + [item], fmt) for item in value)
            elif value:
                out.append(render(children, stack + [value], fmt))
    return "".join(out)


def lookup(name, stack):
    if name == ".":
        return stack[-1]
    first, *rest = name.split(".")
    for frame in reversed(stack):
        if isinstance(frame, dict) and first in frame:
            value = frame[first]
            for part in rest:
                value = value.get(part) if isinstance(value, dict) else None
            return value
    return None


def format_value(value, fmt):
    if value is None or isinstance(value, (dict, list, bool)):
        return ""
    text = str(value)
    escaped = html.escape(text) if fmt == "html" else "".join(LATEX_SPECIALS.get(char, char) for char in text)
    return BOLD.sub(BOLD_MARKUP[fmt], escaped)


def prepare(content):
    """A copy of JSON Resume content with fields templates need and Mustache cannot compute: `dates` on every entry
    with a startDate ("Feb 2026 – Present"), `has_<key>` for every non-empty list (to show a heading only when
    there are entries), `last_item` on every mapping in a list (true on the last one, to leave out a separator),
    `<key>_joined` for every list of strings, `display` on profiles (the
    URL without scheme, www. and trailing slash) and on basics.location ("Bengaluru, India")."""
    if isinstance(content, list):
        items = [prepare(item) for item in content]
        for index, item in enumerate(items):
            if isinstance(item, dict):
                item["last_item"] = index == len(items) - 1
        return items
    if not isinstance(content, dict):
        return content
    data = {key: prepare(value) for key, value in content.items()}
    for key, value in content.items():
        if isinstance(value, list) and value:
            data[f"has_{key}"] = True
            if all(isinstance(item, str) for item in value):
                data[f"{key}_joined"] = ", ".join(value)
    if "startDate" in content:
        data["dates"] = f"{month_year(content['startDate'])} – {month_year(content.get('endDate')) or 'Present'}"
    if content.get("url") and "network" in content:
        data["display"] = re.sub(r"^(https?://)?(www\.)?", "", content["url"]).rstrip("/")
    if "city" in content or "countryCode" in content:
        code = content.get("countryCode") or ""
        country = places.COUNTRY_WORDS.get(code, (code,))[0]
        country = country.title() if code in places.COUNTRY_WORDS else country  # a country typed by name stays as it is
        data["display"] = ", ".join(part for part in (content.get("city"), content.get("region"), country) if part)
    return data


def month_year(stamp):
    """"2026-02" -> "Feb 2026", "2020" -> "2020", "" -> ""."""
    if not stamp:
        return ""
    parts = stamp.split("-")
    if len(parts) == 1:
        return parts[0]
    return date(int(parts[0]), int(parts[1]), 1).strftime("%b %Y")
