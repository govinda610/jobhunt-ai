"""What `jh sweep` searches: every role the person wants, in every place they'd work, on every board that serves the place,
and the whole career site of each target company. Pure: preferences and company names in, a list of searches out."""

import os
import re
from collections import namedtuple
from pathlib import Path

from jh import places, synonyms

Search = namedtuple("Search", "name lane args pages every days company floor", defaults=(1, 24, 14, None, 4))
Board = namedtuple("Board", "source every pages floor", defaults=(1, 4))  # floor: the smallest freshness window its runs may use

COUNTRY_NAMES = {"IN": "India", "US": "United States", "GB": "United Kingdom", "IE": "Ireland", "NL": "Netherlands", "DE": "Germany", "FR": "France",
                 "SE": "Sweden", "DK": "Denmark", "FI": "Finland", "ES": "Spain", "PT": "Portugal", "PL": "Poland", "CH": "Switzerland",
                 "AE": "United Arab Emirates", "SG": "Singapore", "JP": "Japan", "CA": "Canada", "AU": "Australia"}
LINKEDIN = "linkedin_guest"  # signed out: never the person's account
CITY_BOARDS = {"IN": [Board(LINKEDIN, 6, 3), Board("indeed", 6, 4), Board("foundit", 8), Board("instahyre", 12), Board("hirist", 12), Board("naukri", 12, 4)]}  # one search a city: Naukri answers a list of cities with a few jobs only
COUNTRY_BOARDS = {"IN": [Board("iimjobs", 24), Board("shine", 24), Board("freehire", 12)], "AE": [Board("bayt", 24)],
                  "CH": [Board("jobup", 24)], "US": [Board("dice", 24)], "SG": [Board("jobstreet", 24)], "GB": [Board("reed", 24)], "AU": [Board("seek", 24)],
                  "FR": [Board("hellowork", 24)]}
# Weekly or slower posters: their runs keep a wide window, or a fresh run sees only the last few days of a week's posts
REMOTE_BOARDS = [Board(name, 12, 1, 10) for name in ("weworkremotely", "workingnomads", "jobicy", "himalayas")] \
    + [Board("remoteok", 12), Board("wellfound", 24), Board("workatastartup", 24)]
COMPANY_EVERY, OTHERS_EVERY = 12, 24
COMPANY_LANES = 3        # career sites are different hosts, so three at a time
MOST = "50"

# Words any job title may have. A role is recognised by its other words ("ai", "robotics", "tax"), or by all of its words.
COMMON = set("""engineer engineering scientist manager management architect developer analyst specialist consultant associate executive officer lead leader head
director principal staff senior junior sr jr i ii iii iv technical technology product solutions solution software data research applied forward deployed
business project program operations systems platform quantitative quant the and of for in to a an""".split())


# In a title these say it is another kind of work, unless a wanted role says so itself.
OTHER_WORK = set("""account sales recruiter recruiting intern interns internship apprentice marketing counsel accountant technician buyer paralegal nurse
teacher tutor trainer telecaller""".split())
SPELLED = {"ai": ("artificial", "intelligence"), "aiml": ("artificial", "intelligence", "machine", "learning"), "gai": ("generative", "artificial", "intelligence")}
LAB_TITLE = "technical staff"  # what frontier labs call an engineer or researcher


def known_boards():
    path = Path(os.environ.get("JH_KNOWN_BOARDS") or Path(__file__).parent / "known_boards.txt")
    lines = path.read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def plan(search, companies, others=()):
    """Every search, from the [search] table of preferences.toml, the names of the target companies, and other employers whose
    career site is worth a look once a day."""
    roles = list(dict.fromkeys(role.strip() for role in search["roles"] if role.strip()))
    home, found = search["home_country"], []

    def add(board, place, role, **more):
        args = [role, *(["--in", place] if place else []), "--sources", board.source, "-n", MOST, *(["--sort", "relevance"] if board.source == "naukri" else [])]  # its newest-first order brings any job at all
        found.append(Search(f"{board.source}: {role}{f' in {place}' if place else ''}", board.source, args, board.pages, board.every, floor=board.floor, **more))

    country = COUNTRY_NAMES.get(home, home)
    cities = [f"{city}, {country}" for city in search["locations"]]
    for role in roles:
        for board in CITY_BOARDS.get(home, [Board(LINKEDIN, 6, 3)]):
            for city in cities:
                add(board, city if board.source == LINKEDIN else city.split(",")[0], role)
        for board in COUNTRY_BOARDS.get(home, []):
            add(board, country, role)
        if search["remote_ok"]:
            add(Board(LINKEDIN, 8, 2), country, f"{role} remote")
            for board in REMOTE_BOARDS:
                add(board, "", role)
        for code in dict.fromkeys(places.country_of(country) or country for country in search["countries"]):
            if code != home:
                add(Board(LINKEDIN, 12, 2), COUNTRY_NAMES.get(code, code), role)
                for board in COUNTRY_BOARDS.get(code, []):
                    add(board, COUNTRY_NAMES.get(code, code), role)
    if roles:
        terms = ", ".join(roles)
        taken = {name.lower() for name in companies}
        sites = [*((name, COMPANY_EVERY) for name in companies), *((name, OTHERS_EVERY) for name in dict.fromkeys(others) if name.lower() not in taken)]
        found += [Search(f"company: {name}", f"company-{number % COMPANY_LANES}", [terms, "--company", name, "-n", "1000"], 1, every, 0, name) for number, (name, every) in enumerate(sites)]
    return found


def beside_board(company, roles):
    """For a company whose own board can't be read: LinkedIn's copies of its jobs. The rows are kept by company name."""
    first = " ".join(roles[0].split()) if roles else ""
    return [f"{company} {first}".strip(), "--sources", LINKEDIN, "-n", MOST]


def word_list(text, groups):
    """The words in canonical form; the AI in "generative AI" counts as the AI in "AI engineer"."""
    words = re.findall(r"[a-z0-9+#.]+", synonyms.canonical(text or "", groups))
    return [part for word in words for part in SPELLED.get(word, (word,))]


def fits_a_role(title, search, groups=synonyms.DEFAULT_GROUPS):
    """Whether a title belongs to a kind of job the person wants. Boards and career sites return everything that shares a
    word; a title counts when it has the telling words of a role ("AI", "robotics") or a skill, or all the words of a role."""
    listed = word_list(title, groups)
    words = set(listed)
    if words & (OTHER_WORK - {word for role in search["roles"] for word in role.lower().split()}):
        return False
    for role in search["roles"]:
        parts = word_list(role, groups)
        telling = [part for part in parts if part not in COMMON]
        if set(parts) <= words or (telling and set(telling) <= words):
            return True
    text = f" {' '.join(listed)} "
    skills = (" ".join(word_list(skill, groups)) for skill in search["skills"])
    return any(len(skill) > 3 and f" {skill} " in text for skill in skills)
