"""Resume templates, rendering and checks.

A template is a folder with about.toml (name, description, engine, page, license, source) and, by engine:
  chrome    template.html, filled with {{ }} tags and printed by Chrome (jh/cdp.py)
  tectonic  template.tex, filled with << >> tags and compiled by tectonic
  rendercv  no file: the content is converted to RenderCV input and rendered with about.toml's `theme`
Templates come from the person's workspace (profile/templates/<id>/) first, then the gallery shipped with jh
(jh/resume_templates/<id>/). Content is JSON Resume (jsonresume.org/schema) with **bold** marks in any text."""

import json
import re
import shutil
import subprocess
import tempfile
import tomllib
import unicodedata
from pathlib import Path

from jh import cdp, synonyms, templating
from jh.shared import UsageError

GALLERY = Path(__file__).parent / "resume_templates"
SAMPLE_CONTENT = GALLERY / "sample.json"
PERSONAL = Path("profile") / "templates"
ENGINES = {"chrome": "template.html", "tectonic": "template.tex", "rendercv": None}
PAGES = {"A4": ("a4paper", "a4"), "Letter": ("letterpaper", "us-letter")}  # LaTeX option, RenderCV size
MAX_BYTES = 2_500_000  # Greenhouse stops parsing above 2.5 MB


def template_folders(home):
    """(where, folder) for every template: the person's own first, then the gallery."""
    found = []
    for where, root in (("mine", home / PERSONAL if home else None), ("gallery", GALLERY)):
        if root and root.is_dir():
            found += [(where, folder) for folder in sorted(root.iterdir()) if (folder / "about.toml").exists()]
    return found


def describe(where, folder):
    about = read_about(folder)
    preview = folder / "preview.png"
    return {"id": folder.name, "where": where, "name": about.get("name", folder.name), "engine": about["engine"],
            "page": about.get("page", "Letter"), "description": about.get("description", ""),
            "license": about.get("license", ""), "preview": str(preview) if preview.exists() else None}


def read_about(folder):
    with (folder / "about.toml").open("rb") as file:
        about = tomllib.load(file)
    if about.get("engine") not in ENGINES:
        raise UsageError(f"{folder / 'about.toml'}: engine must be one of {', '.join(ENGINES)}")
    return about


def find_template(home, template_id):
    for _, folder in template_folders(home):
        if folder.name == template_id:
            return folder
    raise UsageError(f"no template {template_id!r}; see: jh resume templates")


def load_content(path):
    try:
        content = json.loads(Path(path).read_text())
    except FileNotFoundError:
        raise UsageError(f"file not found: {path}")
    except json.JSONDecodeError as error:
        raise UsageError(f"{path} is not valid JSON: {error}")
    if not isinstance(content, dict) or not content.get("basics", {}).get("name"):
        raise UsageError(f"{path} needs JSON Resume content with basics.name")
    return content


def render(content, folder, out, page=None, scale=1.0):
    """Render `content` with the template in `folder` to the PDF `out`; the filled source is saved next to it.
    page: None keeps the template's size, else "A4" or "Letter". scale < 1 shrinks the type."""
    about = read_about(folder)
    page = page or about.get("page", "Letter")
    if page not in PAGES:
        raise UsageError("page must be A4 or Letter")
    data = templating.prepare(content)
    data["page"], data["paper"] = page, PAGES[page][0]
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    engine = about["engine"]
    if engine == "chrome":
        filled = templating.fill((folder / "template.html").read_text(), data, "html", ("{{", "}}"))
        if page != about.get("page", "Letter"):
            filled = filled.replace("</head>", f"<style>@page {{ size: {page}; }}</style></head>", 1)
        out.with_suffix(".html").write_text(filled)
        out.write_bytes(cdp.print_pdf(filled, scale=scale))
    elif engine == "tectonic":
        if scale != 1.0:
            raise UsageError("this LaTeX template cannot shrink the type; drop bullets or pick another template")
        filled = templating.fill((folder / "template.tex").read_text(), data, "latex", ("<<", ">>"))
        out.with_suffix(".tex").write_text(filled)
        compile_latex(filled, folder, out)
    else:
        source = rendercv_input(content, about, page, scale)
        out.with_suffix(".yaml").write_text(json.dumps(source, indent=2, ensure_ascii=False))
        run_rendercv(source, out)
    return {"pdf": str(out), "template": folder.name, "engine": engine, "page": page, "scale": scale,
            "pages": page_count(out)}


def compile_latex(filled, folder, out):
    tectonic = shutil.which("tectonic")
    if not tectonic:
        raise UsageError("tectonic not found on PATH; LaTeX templates need it")
    with tempfile.TemporaryDirectory() as work:
        shutil.copytree(folder, work, dirs_exist_ok=True)  # files the template \input-s
        (Path(work) / "resume.tex").write_text(filled)
        done = subprocess.run([tectonic, "--chatter", "minimal", "resume.tex"], cwd=work, capture_output=True,
                              text=True, timeout=600, check=False)
        if done.returncode != 0:
            raise UsageError(f"tectonic failed: {(done.stderr or done.stdout).strip()[-1500:]}")
        shutil.copyfile(Path(work) / "resume.pdf", out)


def rendercv_input(content, about, page, scale):
    """RenderCV's input (cv, design) for JSON Resume content."""
    basics = templating.prepare(content)["basics"]
    cv = {"name": basics["name"]}
    for ours, theirs in (("label", "headline"), ("email", "email"), ("phone", "phone"), ("url", "website")):
        if basics.get(ours):
            cv[theirs] = basics[ours]
    if basics.get("location", {}).get("display"):
        cv["location"] = basics["location"]["display"]
    links = [{"placeholder": profile["display"], "url": profile["url"], "fontawesome_icon": "link"}
             for profile in basics.get("profiles", []) if profile.get("url")]  # shown as text: icons are off
    if links:
        cv["custom_connections"] = links
    sections = {}
    if basics.get("summary"):
        sections["summary"] = [basics["summary"]]
    if content.get("work"):
        sections["experience"] = [entry({"company": job.get("name"), "position": job.get("position"),
                                         "location": job.get("location"), "summary": job.get("summary"),
                                         "highlights": job.get("highlights")}, job) for job in content["work"]]
    if content.get("projects"):
        sections["projects"] = [entry({"name": project.get("name"), "summary": project.get("description"),
                                       "highlights": project.get("highlights")}, project)
                                for project in content["projects"]]
    if content.get("skills"):
        sections["skills"] = [{"label": group["name"], "details": ", ".join(group.get("keywords", []))}
                              for group in content["skills"]]
    if content.get("education"):
        sections["education"] = [entry({"institution": school.get("institution"), "area": school.get("area"),
                                        "degree": school.get("studyType"), "location": school.get("location"),
                                        "summary": school.get("summary"), "highlights": school.get("courses")}, school)
                                 for school in content["education"]]
    if content.get("certificates"):
        sections["certifications"] = [{"bullet": f"**{cert['issuer']}:** {cert['name']}" if cert.get("issuer")
                                       else cert["name"]} for cert in content["certificates"]]
    if content.get("awards"):
        sections["awards"] = [{"bullet": " — ".join(part for part in (award.get("title"), award.get("awarder"),
                                                                      award.get("date")) if part)}
                              for award in content["awards"]]
    cv["sections"] = sections
    design = {"theme": about["theme"], "page": {"size": PAGES[page][1], "show_footer": False, "show_top_note": False},
              "header": {"connections": {"show_icons": False,  # icon-font glyphs extract as garbage
                                         "phone_number_format": "international"}}}
    if scale != 1.0:
        if "font_size" not in about:
            raise UsageError("this template cannot shrink the type; drop bullets or pick another template")
        design["typography"] = {"font_size": {"body": f"{about['font_size'] * scale:.1f}pt"}}
    return {"cv": cv, "design": design}


def entry(fields, source):
    """RenderCV entry: the fields that have values, plus the dates of a JSON Resume entry."""
    result = {key: value for key, value in fields.items() if value}
    if source.get("startDate"):
        result["start_date"] = year_or_date(source["startDate"])
        result["end_date"] = year_or_date(source.get("endDate")) or "present"
    return result


def year_or_date(stamp):
    """RenderCV reads a bare year only as a number ("2016" as text becomes Jan 2016)."""
    return int(stamp) if stamp and stamp.isdigit() else stamp


def run_rendercv(source, out):
    rendercv = shutil.which("rendercv")
    if not rendercv:
        raise UsageError("rendercv not found on PATH; RenderCV templates need it")
    with tempfile.TemporaryDirectory() as work:
        (Path(work) / "cv.yaml").write_text(json.dumps(source, ensure_ascii=False))  # JSON is YAML
        done = subprocess.run([rendercv, "render", "cv.yaml", "--pdf-path", "cv.pdf", "-nomd", "-nohtml", "-nopng",
                               "--quiet"], cwd=work, capture_output=True, text=True, timeout=600, check=False)
        if done.returncode != 0 or not (Path(work) / "cv.pdf").exists():
            raise UsageError(f"rendercv failed: {(done.stderr or done.stdout).strip()[-1500:]}")
        shutil.copyfile(Path(work) / "cv.pdf", out)


def run_tool(name, *args):
    try:
        done = subprocess.run([name, *args], capture_output=True, encoding="utf-8", errors="replace", check=False)
    except FileNotFoundError:
        raise UsageError(f"{name} not found on PATH (install poppler-utils)")
    if done.returncode != 0:
        raise UsageError(f"{name} could not read the PDF: {done.stderr.strip()}")
    return done.stdout


def page_count(pdf):
    return int(re.search(r"^Pages:\s+(\d+)", run_tool("pdfinfo", str(pdf)), re.MULTILINE).group(1))


def write_png(pdf, png, dpi=60):
    """Page 1 of the PDF as a PNG."""
    with tempfile.TemporaryDirectory() as work:
        run_tool("pdftoppm", "-png", "-r", str(dpi), "-f", "1", "-l", "1", "-singlefile", str(pdf), f"{work}/page")
        shutil.copyfile(f"{work}/page.png", png)


# ---------------------------------------------------------------- checks

LIGATURES = re.compile("[\ufb00-\ufb06\ue000-\uf8ff\ufffd]")  # ligature glyphs, private-use codes, U+FFFD
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"\+?\d(?:[\s().-]?\d){9,}")
DATE_RANGE = re.compile(r"\b(?:[A-Z][a-z]{2,8}\.? )?(?:19|20)\d\d\s*[–—-]+\s*(?:(?:[A-Z][a-z]{2,8}\.? )?(?:19|20)\d\d|"
                        r"[Pp]resent|[Cc]urrent|[Nn]ow)\b")
NUMERIC_DATE = re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b")
PRINT_ARTEFACTS = re.compile(r"about:blank|file://|\b\d{1,2}/\d{1,2}/\d{2},? \d{1,2}:\d\d")
HEADINGS = {
    "summary": r"(professional )?(summary|profile|objective|about me)",
    "experience": r"((work|professional|relevant) )?(experience|employment( history)?|work history|career history)",
    "education": r"education|academics?|qualifications",
    "skills": r"((technical|core|key) )?(skills|technologies|competencies)( (&|and) tools)?|tech stack|tools",
}
FILLER = ("hardworking", "hard-working", "team player", "results-driven", "detail-oriented", "passionate",
          "self-starter", "go-getter", "synergy", "think outside the box")
WEAK_START = re.compile(r"^(responsible for|worked on|helped|assisted|involved in|duties included)", re.IGNORECASE)
STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "over", "across", "using", "used", "were",
    "was", "are", "has", "have", "its", "our", "their", "your", "via", "per", "all", "any", "but", "not", "one",
    "two", "more", "than", "each"
}


def check(pdf, content=None, keywords=None, groups=None, like=None, max_pages=1, master_text=None):
    """ATS and quality checks of a rendered resume. Each check is pass, warn or fail; a fail means the file
    may not parse well and must be fixed before it is sent."""
    pdf = Path(pdf)
    if not pdf.exists():
        raise UsageError(f"file not found: {pdf}")
    text = run_tool("pdftotext", str(pdf), "-")
    info = run_tool("pdfinfo", str(pdf))
    pages = int(re.search(r"^Pages:\s+(\d+)", info, re.MULTILINE).group(1))
    results = []

    def add(name, result, detail=""):
        results.append({"check": name, "result": result, "detail": detail})

    size = pdf.stat().st_size
    add("file size", "pass" if size <= MAX_BYTES else "fail", f"{size // 1024} KB (limit 2.5 MB)")
    chars = len("".join(text.split()))
    add("text layer", "pass" if chars >= 300 else "fail", f"{chars} characters of text")
    broken = sorted(set(LIGATURES.findall(text)))
    add("broken characters", "fail" if broken else "pass",
        f"found {' '.join(broken)}: words around them will not match" if broken else "")
    add_font_checks(pdf, add)
    add("pages", "pass" if pages <= max_pages else "warn", f"{pages} (wanted at most {max_pages})")
    page_size = re.search(r"^Page size:\s+(.*)$", info, re.MULTILINE).group(1)
    add("page size", "pass" if re.search(r"\((A4|letter)\)", page_size) else "warn", page_size)
    add("reading order", *column_check(pdf))
    artefacts = PRINT_ARTEFACTS.findall(text)
    add("print headers", "fail" if artefacts else "pass", ", ".join(artefacts))
    contact = {"email": bool(EMAIL.search(text)), "phone": bool(PHONE.search(text))}
    add("contact details", "pass" if all(contact.values()) else "fail",
        ", ".join(f"{key} {'found' if found else 'missing'}" for key, found in contact.items()))
    lines = [line.strip() for line in text.splitlines()]
    found = [name for name, pattern in HEADINGS.items()
             if any(re.fullmatch(pattern, line, re.IGNORECASE) for line in lines)]
    add("section headings", "pass" if len(found) >= 3 else "fail",
        f"found {', '.join(found) or 'none'} of {', '.join(HEADINGS)}")
    ranges = len(DATE_RANGE.findall(text))
    numeric = NUMERIC_DATE.findall(text)
    add("dates", "pass" if ranges and not numeric else "warn",
        f"{ranges} date ranges" + (f"; ambiguous numeric dates {', '.join(numeric)}" if numeric else ""))
    add_stuffing_check(text, add)
    if any(word in text.lower() for word in FILLER):
        add("filler words", "warn", ", ".join(word for word in FILLER if word in text.lower()))
    if content:
        add_content_checks(content, text, add)
    if keywords:
        add("keywords", *keyword_check(text, keywords, groups or []))
    if master_text is not None:
        add("facts", *facts_check(text, master_text))
    if like:
        add_likeness_checks(pdf, Path(like), add)
    failed = [item["check"] for item in results if item["result"] == "fail"]
    return {"pdf": str(pdf), "pages": pages, "ok": not failed, "failed": failed, "checks": results}


def add_font_checks(pdf, add):
    rows = run_tool("pdffonts", str(pdf)).splitlines()[2:]
    not_embedded = [row.split()[0] for row in rows if row.split()[-5:-4] == ["no"]]  # rows end: emb sub uni id gen
    type3 = [row.split()[0] for row in rows if " Type 3 " in row]
    add("fonts embedded", "fail" if not_embedded else "pass", ", ".join(not_embedded))
    add("no bitmap fonts", "fail" if type3 else "pass", ", ".join(type3))


def column_check(pdf):
    """Wide text side by side means columns, which parsers read across. A narrow box beside a line (a date or a
    place pushed to the right) is normal; only pairs where both lines are wider than a fifth of the page count."""
    layout = run_tool("pdftotext", "-bbox-layout", str(pdf), "-")
    width = float(re.search(r'<page width="([\d.]+)"', layout).group(1))
    boxes = [tuple(float(value) for value in found) for found in
             re.findall(r'<line xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"', layout)]
    wide = [box for box in boxes if box[2] - box[0] > width / 5]
    side_by_side = sum(1 for index, (x0, y0, x1, y1) in enumerate(wide) if any(
        other != index and min(y1, oy1) - max(y0, oy0) > 0.5 * (y1 - y0) and (ox0 >= x1 or ox1 <= x0)
        for other, (ox0, oy0, ox1, oy1) in enumerate(wide)))
    share = side_by_side / max(len(boxes), 1)
    return ("pass" if share <= 0.1 else "fail"), f"{side_by_side} of {len(boxes)} lines sit beside another wide line"


def add_stuffing_check(text, add):
    words = [word for word in re.findall(r"[a-z][a-z+#.-]{2,}", text.lower()) if word not in STOPWORDS]
    counts = {}
    for word in words:
        counts[word] = counts.get(word, 0) + 1
    heavy = [f"{word} ×{count}" for word, count in sorted(counts.items(), key=lambda item: -item[1])
             if count > 0.03 * len(words) and count >= 10]
    add("keyword stuffing", "warn" if heavy else "pass", ", ".join(heavy))


def plain(text):
    """Letters and digits only, lowercased: what survives any line break, hyphenation or spacing in a PDF."""
    return re.sub(r"[^0-9a-z]", "", unicodedata.normalize("NFKD", text.replace("**", "")).lower())


def add_content_checks(content, text, add):
    pdf_text = plain(text)
    items = [content["basics"]["name"], content["basics"].get("label", ""), content["basics"].get("summary", "")]
    bullets = []
    for job in content.get("work", []):
        items += [job.get("name", ""), job.get("position", "")]
        bullets += job.get("highlights", [])
    for project in content.get("projects", []):
        items += [project.get("name", ""), project.get("description", "")]
        bullets += project.get("highlights", [])
    missing = [item for item in items + bullets if plain(item) and plain(item) not in pdf_text]
    add("text round trip", "fail" if missing else "pass",
        "; ".join(f"not found in the PDF text: {item[:60]}" for item in missing[:5]))
    work_bullets = [bullet for job in content.get("work", []) for bullet in job.get("highlights", [])]
    long_ones = [bullet[:50] for bullet in bullets if len(bullet.replace("**", "")) > 300]
    add("bullet length", "warn" if long_ones else "pass",
        f"{len(long_ones)} over 300 characters: " + "; ".join(long_ones) if long_ones else "")
    with_numbers = sum(1 for bullet in work_bullets if re.search(r"\d", bullet))
    share = with_numbers / max(len(work_bullets), 1)
    add("numbers in bullets", "pass" if share >= 0.2 else "warn", f"{with_numbers} of {len(work_bullets)} work bullets")
    weak = [bullet[:50] for bullet in bullets if WEAK_START.match(bullet.replace("**", "").strip())]
    add("strong openings", "warn" if weak else "pass", "; ".join(weak))


def keyword_check(text, keywords, groups):
    """Each must-have keyword, matched through the synonym groups, in the PDF's text."""
    canonical_text = synonyms.canonical(text, groups)
    missing = [word for word in keywords if not re.search(
        rf"(?<!\w){re.escape(synonyms.canonical(word, groups))}(?!\w)", canonical_text)]
    covered = len(keywords) - len(missing)
    share = covered / len(keywords)
    result = "pass" if share >= 0.8 else "warn"
    return result, f"{covered} of {len(keywords)} ({share:.0%})" + (f"; missing: {', '.join(missing)}" if missing else "")


def facts_check(text, master_text):
    """Every figure in the PDF (percentages, money, counts with units, years) must appear in the master CV."""
    from jh.cmd_tools import find_claims, is_supported, normalise
    source = normalise(master_text)
    unsupported = sorted({claim for claim, _ in find_claims(text) if not is_supported(claim, source)})
    return ("fail" if unsupported else "pass"), ("not in the master CV: " + ", ".join(unsupported)) if unsupported else ""


def add_likeness_checks(pdf, reference, add):
    """Compare with a PDF made from the original design: same page size, same fonts, and, when the content is
    the same, how much of the page looks different."""
    if not reference.exists():
        raise UsageError(f"file not found: {reference}")
    sizes = [re.search(r"^Page size:\s+([\d.]+ x [\d.]+)", run_tool("pdfinfo", str(path)), re.MULTILINE).group(1)
             for path in (pdf, reference)]
    add("same page size", "pass" if sizes[0] == sizes[1] else "warn", " vs ".join(sizes))
    fonts = [font_families(path) for path in (pdf, reference)]
    add("same fonts", "pass" if fonts[0] == fonts[1] else "warn",
        "" if fonts[0] == fonts[1] else f"{', '.join(sorted(fonts[0]))} vs {', '.join(sorted(fonts[1]))}")
    difference = visual_difference(pdf, reference)
    add("looks the same", "pass" if difference is not None and difference <= 0.02 else "warn",
        "different page sizes" if difference is None else f"{difference:.1%} of the page differs")


def font_families(pdf):
    """Font families without the subset prefix or style: AAAAAA+HelveticaNeue-Bold -> HelveticaNeue."""
    rows = run_tool("pdffonts", str(pdf)).splitlines()[2:]
    return {re.split(r"[-,]", row.split()[0].split("+")[-1])[0] for row in rows if row.strip()}


def visual_difference(first, second, dpi=40):
    """Share of pixels of page 1 that differ clearly between two PDFs (None when the sizes differ)."""
    images = []
    with tempfile.TemporaryDirectory() as work:
        for index, path in enumerate((first, second)):
            run_tool("pdftoppm", "-gray", "-r", str(dpi), "-f", "1", "-l", "1", "-singlefile", str(path),
                     f"{work}/{index}")
            images.append(read_pgm(Path(f"{work}/{index}.pgm")))
    (size_a, pixels_a), (size_b, pixels_b) = images
    if size_a != size_b:
        return None
    return sum(1 for a, b in zip(pixels_a, pixels_b) if abs(a - b) > 64) / len(pixels_a)


def read_pgm(path):
    data = path.read_bytes()
    header = re.match(rb"P5\s+(\d+)\s+(\d+)\s+(\d+)\s", data)
    width, height = int(header.group(1)), int(header.group(2))
    return (width, height), data[header.end():header.end() + width * height]
