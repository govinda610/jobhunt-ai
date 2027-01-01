"""Where each line of a tailored resume comes from. Models that rewrite a resume for a posting add things nobody ever did (16 of 25 rewrites, SSRN 7591719), and a screener likes those best;
in an interview they end the conversation. Code can't judge meaning, so it does two things: names every tool, product or skill the sources don't know, and puts each new or reworded line beside the
source line nearest to it, for whoever reads it over."""

import json
import re

from jh import synonyms

TOKEN = re.compile(r"(?<![\w.+#/-])[A-Za-z][\w.+#/-]*[\w+#]")
COMMON = {"i", "a", "ai", "ml", "us", "uk", "eu", "phd", "msc", "bsc", "hr", "it", "pdf", "q&a"}
NEAR = 0.35  # share of a line's words its nearest source line must have; below that the line has no source anybody could point to


def words(text):
    return re.findall(r"[a-z0-9][a-z0-9+#.%]*", text.replace("**", "").lower())


def lines_of(content):
    """Every sentence of a resume that says something the person did, and the skills by name."""
    said = [content["basics"].get("summary") or ""]
    for part in ("work", "projects", "volunteer"):
        for one in content.get(part) or []:
            said += [one.get("summary") or "", one.get("description") or "", *(one.get("highlights") or [])]
    return [line for line in said if line.strip()], [name for group in content.get("skills") or [] for name in group.get("keywords") or []]


def names_in(line):
    """What stands in a sentence like a name: capitals that are not the sentence's first word, digits or signs inside a word."""
    found = []
    for sentence in re.split(r"(?<=[.!?:])\s+", line.replace("**", "")):
        for place, match in enumerate(TOKEN.finditer(sentence)):
            word = match[0]
            if re.search(r"[A-Z]", word[1:]) or re.search(r"[a-zA-Z].*\d|[+#]", word) or place and word[0].isupper():
                found.append(word.rstrip("."))
    return found


def unknown_names(content, source, groups=None):
    """Tools, products and skills in the resume that stand nowhere in the sources, also not under another usual name."""
    groups = groups or []
    told, skills = lines_of(content)
    known = synonyms.canonical(source, groups)
    squeezed = re.sub(r"[^a-z0-9]", "", source.lower())

    def is_known(name):
        one, tight = synonyms.canonical(name, groups), re.sub(r"[^a-z0-9]", "", name.lower())
        return any(re.search(rf"(?<!\w){re.escape(form)}(?!\w)", known) for form in (one, one.removesuffix("s"))) or len(tight) > 5 and tight in squeezed
    names = [part.strip() for name in skills for part in ([name] if is_known(name) else re.split(r"[(),/]| and | & ", name)) if len(part.strip()) > 1]
    told = [*told, content["basics"].get("label") or "", *(f"The {project.get('name') or ''}" for project in content.get("projects") or [])]  # "The": the first word of a name counts as well
    names += [word for project in content.get("projects") or [] for word in project.get("keywords") or []]
    names += [name for line in told for name in names_in(line) if name.lower() not in COMMON]
    return list(dict.fromkeys(name for name in names if not is_known(name) and not all(is_known(part) for part in re.split(r"[-/]", name) if part)))


def unknown_titles(content, source):
    """Job titles, and the parts of the line under the name, that the sources don't have: a title is the first thing checked with a former employer."""
    flat = " ".join(words(source))
    titles = [job.get("position") or "" for job in content.get("work") or []] + re.split(r"\s+[|\u00b7\u2022]\s+|,\s+", content["basics"].get("label") or "")
    return list(dict.fromkeys(title.strip() for title in titles if title.strip() and not re.search(rf"(?<!\S){re.escape(' '.join(words(title)))}(?!\S)", flat)))


def new_lines(content, approved, master):
    """[{"line", "nearest", "shared"}] for every line that isn't word for word in something the person approved before. `nearest` None: no source line comes close."""
    sources = [line.strip(" -*|\t") for line in master.splitlines() if len(words(line)) > 4]
    known = set()
    for one in approved:
        lines = lines_of(one)[0]
        known |= {" ".join(words(line)) for line in lines}
        sources += lines
    bags = [(line, set(words(line)) - SMALL) for line in sources]
    found = []
    for line in lines_of(content)[0]:
        if " ".join(words(line)) in known:
            continue
        own = set(words(line)) - SMALL
        nearest, bag = max(bags, key=lambda one: len(own & one[1]) / (len(own) or 1), default=("", set()))
        shared = len(own & bag) / (len(own) or 1)
        found.append({"line": line.replace("**", ""), "nearest": nearest.replace("**", "")[:400] if shared >= NEAR else None, "shared": round(shared, 2)})
    return found


SMALL = {"the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "by", "from", "at", "as", "that", "this", "it", "is", "are", "was", "be", "so", "into", "over", "per", "its", "their", "which", "who", "how", "then", "than"}


def approved_resumes(home):
    """The person's own base resumes: what they let out into the world under their name before."""
    found = []
    for path in sorted((home / "profile" / "resume").glob("*.json")):
        try:
            content = json.loads(path.read_text())
        except ValueError:
            continue
        if isinstance(content, dict) and isinstance(content.get("basics"), dict):
            found.append(content)
    return found
