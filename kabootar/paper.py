"""A document as a page that can be typed in: the person's own design filled with their words, each word marked with the place in the
document it comes from. The app shows it and prints nothing; what is sent is still the PDF (workspace.show_doc). Only for designs
that Chrome prints; the others are shown as pictures of their PDF."""

import html
import re
import shutil
import subprocess
from functools import cache
from pathlib import Path

from jh import prefs, resume, templating
from kabootar import workspace

BEGIN, THEN, END = "\ue000", "\ue001", "\ue002"  # private characters around each text while the design is filled: BEGIN place THEN text END
AS_THEY_ARE = {"startDate", "endDate", "date", "releaseDate", "url", "countryCode", "network", "image", "username"}  # the design computes with these
NEVER_GONE = {"position", "name", "institution", "studyType", "area", "issuer", "highlights", "keywords", "p"}  # shown when empty, to be typed in
SIZES = {"A4": (793.7, 1122.5), "Letter": (816, 1056)}  # CSS pixels
UNITS = {"in": 96, "cm": 37.795, "mm": 3.7795, "pt": 4 / 3, "px": 1, "": 1}
SAME_WIDTHS = {"arial": "liberation sans", "helvetica": "liberation sans", "times new roman": "liberation serif", "times": "liberation serif", "courier new": "liberation mono",
               "calibri": "carlito", "cambria": "caladea", "georgia": "gelasio"}  # what Chrome takes on Linux for a font that isn't there


def page(home, doc, data=None):
    """{"html", "css", "size": [width, height], "margin": [top, right, bottom, left]}, or {"pdf": True} for a design of another kind. `data`: words not saved yet."""
    path, template, _ = workspace.doc_file(home, doc)
    data = data or workspace.read_content(path)
    size = prefs.load(home)["resume"]["page"]
    if path.suffix != ".json":
        filled, size = workspace.letter_html(home, mark(data)), "A4"
    else:
        folder = resume.find_template(home, template)
        about = resume.read_about(folder)
        if about["engine"] != "chrome":
            return {"pdf": True}
        size = size if size in resume.PAGES else about.get("page", "Letter")
        ready = joined(templating.prepare(mark(data)), data)
        ready["page"], ready["paper"] = size, resume.PAGES[size][0]
        filled = templating.fill((folder / "template.html").read_text(), ready, "html", ("{{", "}}"))
    css = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", filled, re.DOTALL))
    body = re.search(r"<body([^>]*)>(.*)</body>", filled, re.DOTALL)
    return {"html": spans(body[2]), "css": real_fonts(without_marks(css)), "size": SIZES[size], "margin": margins(css)}


def mark(value, place=""):
    if isinstance(value, dict):
        return {key: item if key in AS_THEY_ARE else mark(item, f"{place}.{key}".lstrip(".")) for key, item in value.items()}
    if isinstance(value, list):
        return [mark(item, f"{place}.{number}") for number, item in enumerate(value)]
    if not isinstance(value, str) or not value and not NEVER_GONE & set(place.split(".")[-2:]):
        return value
    return f"{BEGIN}{place}{THEN}{value}{END}"


def joined(ready, data, place=""):
    """What `prepare` made of several fields gets the place of the whole: "a, b, c" of a list, dates, the short form of a link."""
    if isinstance(data, list):
        return [joined(one, other, f"{place}.{number}") for number, (one, other) in enumerate(zip(ready, data, strict=True))]
    if not isinstance(data, dict):
        return ready
    for key, value in data.items():
        here = f"{place}.{key}".lstrip(".")
        ready[key] = joined(ready[key], value, here)
        if f"{key}_joined" in ready:
            ready[f"{key}_joined"] = f"{BEGIN}{here}{THEN}{', '.join(value)}{END}"
    if "dates" in ready and "startDate" in data:
        ready["dates"] = f"{BEGIN}when:{place}{THEN}{ready['dates']}{END}"
    if "network" in data and "display" in ready:
        ready["display"] = f"{BEGIN}link:{place}.url{THEN}{ready['display']}{END}"
    return ready


def without_marks(text):
    return re.sub(f"{BEGIN}[^{THEN}]*{THEN}|{END}", "", text)


def spans(filled):
    """The marks become elements; inside a tag (an address, a style) they only go."""
    out = []
    for piece in re.split(r"(<[^>]*>)", filled):
        out.append(without_marks(piece) if piece.startswith("<") else re.sub(f"{BEGIN}([^{THEN}]*){THEN}", start, piece).replace(END, "</span>"))
    return "".join(out)


def start(found):
    kind, _, place = found[1].rpartition(":")
    return f'<span class="{kind or "blk"}" data-p="{html.escape(place)}">'


def margins(css):
    found = re.search(r"@page\s*\{[^}]*?margin:\s*([^;}]+)", css)
    sides = [float(number) * UNITS.get(unit, 1) for number, unit in re.findall(r"([\d.]+)\s*([a-z]*)", found[1])] if found else [37.8]  # what Chrome takes when nothing is said
    top, right, bottom, left = (sides * 4)[:4] if len(sides) in (1, 2, 4) else (sides[0], sides[1], sides[2], sides[1])
    return [top, right, bottom, left]


# ---------------------------------------------------------------- the fonts of the PDF

def real_fonts(css):
    """The page on a phone or a Mac must break its lines where the PDF does, so it uses the very fonts this computer prints with."""
    if not shutil.which("fc-match"):
        return css
    own = {name.strip(" \"'").lower() for name in re.findall(r"@font-face\s*\{[^}]*?font-family:\s*([^;}]+)", css)}
    faces = {}

    def named(found):
        families = [name.strip() for name in found[2].split(",")]
        if families[0].strip("\"'").lower() in own or "var(" in found[2]:
            return found[0]
        used = next((name for name in map(installed, families) if name), None) or installed("sans-serif")
        faces[used] = "".join(face(used, bold, italic) for bold in (False, True) for italic in (False, True))
        return f'{found[1]}"{used} of the page", {found[2]}'

    css = re.sub(r"(font-family:\s*)([^;}]+)", named, css)
    css = re.sub(r"(font:\s*[^;}]*?[\d.]+(?:pt|px|em|rem)(?:/[\d.]+)?\s+)([^;}]+)", named, css)
    return "".join(faces.values()) + css


@cache
def installed(family):
    """The name of the font Chrome uses here when a page asks for `family`, or None: then it takes the next one of the list."""
    wanted = family.strip("\"'").lower()
    got = subprocess.run(["fc-match", "-f", "%{family}", wanted], capture_output=True, text=True, check=False).stdout.split(",")[0]
    return got if wanted in ("serif", "sans-serif", "monospace", got.lower()) or SAME_WIDTHS.get(wanted) == got.lower() else None


@cache
def font_file(family, bold, italic):
    asked = f"{family}:weight={200 if bold else 80}:slant={100 if italic else 0}"
    return Path(subprocess.run(["fc-match", "-f", "%{file}", asked], capture_output=True, text=True, check=False).stdout)


def face(family, bold, italic):
    if font_file(family, bold, italic).suffix.lower() not in (".ttf", ".otf"):
        return ""
    return (f'@font-face {{ font-family: "{family} of the page"; font-weight: {700 if bold else 400}; font-style: {"italic" if italic else "normal"}; '
            f'src: url("/api/font/{re.sub(r"[^a-z0-9]+", "-", family.lower())}-{int(bold)}{int(italic)}") }}\n')


def font(name):
    """The file behind /api/font/NAME: one of the fonts a design here uses, nothing else of this computer."""
    found = re.fullmatch(r"([a-z0-9-]{2,60})-([01])([01])", name)
    families = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True, check=False).stdout.splitlines()
    family = found and next((line.split(",")[0] for line in families if re.sub(r"[^a-z0-9]+", "-", line.split(",")[0].lower()) == found[1]), None)
    if not family:
        raise workspace.NotFound("no such font")
    return font_file(family, found[2] == "1", found[3] == "1").read_bytes()
