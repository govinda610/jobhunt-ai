"""Term groups that make abbreviations and spellings match: `ML` is `machine learning`, `Bangalore` is `Bengaluru`.

Each group lists its terms; the first term is the canonical form. Defaults ship here; the person's own groups live in
profile/synonyms.toml and are merged in by load_groups."""

import copy
import re
import tomllib
from functools import lru_cache
from pathlib import Path

SYNONYMS_RELATIVE_PATH = Path("profile") / "synonyms.toml"

DEFAULT_GROUPS = [
    ["machine learning", "ml"],
    ["artificial intelligence", "ai"],
    ["generative ai", "genai", "gen ai", "gen-ai"],
    ["large language model", "llm", "llms"],
    ["natural language processing", "nlp"],
    ["deep learning", "dl"],
    ["computer vision"],
    ["reinforcement learning", "rl"],
    ["machine learning operations", "mlops", "ml ops"],
    ["data science", "ds"],
    ["senior", "sr", "sr.", "snr"],
    ["junior", "jr", "jr."],
    ["engineer", "engg", "eng"],
    ["developer", "dev"],
    ["manager", "mgr"],
    ["associate", "assoc"],
    ["principal", "princ"],
    ["vice president", "vp"],
    ["software development engineer", "sde"],
    ["software engineer", "swe"],
    ["machine learning engineer", "mle"],
    ["retrieval augmented generation", "rag"],
    ["python", "py"],
    ["kubernetes", "k8s"],
    ["javascript", "js"],
    ["typescript", "ts"],
    ["postgresql", "postgres"],
    ["bengaluru", "bangalore", "blr"],
    ["gurugram", "gurgaon", "ggn"],
    ["mumbai", "bombay"],
    ["noida"],
    ["delhi ncr", "ncr"],
    ["hyderabad", "hyd"],
    ["chennai", "madras"],
    ["pune"],
]


def load_groups(home):
    """The default groups, with the person's groups from profile/synonyms.toml merged in. Missing file: defaults."""
    path = home / SYNONYMS_RELATIVE_PATH
    if not path.exists():
        return copy.deepcopy(DEFAULT_GROUPS)
    with path.open("rb") as file:
        user_groups = tomllib.load(file).get("groups", [])
    return merge_groups(DEFAULT_GROUPS, user_groups)


def merge_groups(defaults, user_groups):
    """A user group that shares a term with a default joins that default; any other user group is added as it is."""
    merged = copy.deepcopy(defaults)
    for user_group in user_groups:
        terms = [term.lower() for term in user_group]
        group = next((group for group in merged if set(group) & set(terms)), None)
        if group is None:
            merged.append(terms)
            continue
        for term in terms:
            if term not in group:
                group.append(term)
    return merged


def canonical(text, groups):
    """The lowercased text with every term replaced by its group's canonical form. Whole words only; the longest
    term wins; a replacement is never replaced again."""
    mapping, pattern = prepared(tuple(map(tuple, groups)))
    return pattern.sub(lambda found: mapping[found.group(0)], text.lower())


@lru_cache(maxsize=8)
def prepared(groups):
    """({term: its canonical form}, the pattern that finds any term): the same for thousands of jobs in a row."""
    mapping = {term.lower(): group[0] for group in groups for term in group}
    alternatives = sorted(mapping, key=len, reverse=True)
    return mapping, re.compile(r"(?<!\w)(?:" + "|".join(re.escape(term) for term in alternatives) + r")(?!\w)")
