"""profile/preferences.toml: the template written by `jh init`, and the loader, and the writer of one value."""

import json
import re
import tomllib
from pathlib import Path

from jh import worth
from jh.timeutil import utc_now

PREFERENCES_RELATIVE_PATH = Path("profile") / "preferences.toml"

TEMPLATE = """\
timezone = "Asia/Kolkata"
approvers = []            # e.g. ["telegram:123456789"]; only these may approve
never_auto = ["referral_ask", "first_message_known", "public_post", "offer_decision", "negotiate", "paid_action"]
approval_ttl_hours = 48
click_log = ""            # the bot's message log (Pots: "../bot.sqlite"); when set, approving needs a real button press there

[modes]                   # only without the Kabootar app, where the person sets this: "ask" (default) or "auto"
apply = "ask"
email_send = "ask"
message = "ask"
connect = "ask"
proposal = "ask"
follow_up = "ask"
profile_edit = "ask"
negotiate = "ask"
profile_refresh = "auto"  # re-saving an unchanged profile section daily (Naukri); changes no content

[search]                  # what to look for; the scoring and the morning brief read this
roles = []                # target role titles
companies = []            # target companies
skills = []               # core skills
work = []                 # the kinds of work you want to do; matched in the posting until the agent judges the job
locations = []            # preferred cities
home_country = "IN"       # remote work open to this country counts as fully local
countries = ["India"]
remote_ok = true
min_years = 0
max_years = 99
comp_floor = 0            # the least pay worth it for a job with an office to go to, per year, in comp_currency (INR: 100000 per LPA)
comp_floor_remote = 0     # the same for a fully remote job, where nobody has to move; 0: no different
comp_floor_on = ""        # the day it was said, written by `jh prefs set`: it grows with India's prices since
comp_floor_remote_on = ""
comp_currency = "INR"
dealbreakers = []         # words that halve a job's fit when they appear in its title or description
rating_prior = 3.5        # employee ratings: a source with few reviews is pulled toward this
rating_strength = 10      # ...as if it had this many more reviews at rating_prior
brief_jobs = 5            # jobs in the morning brief
fit_bar = 60              # minimum fit to count as worth acting on
ghost_ceiling = 70        # above this the job is flagged as probably not real

[weights]                 # points per part of the fit; any total (the fit is scaled to 100)
role = 15                 # the title matches a target role
skills = 10               # your skills appear in the posting
work = 10                 # the work is what you want to do (the agent's judgment)
goals = 10                # it moves you toward your goals (the agent's judgment)
company = 15              # employee rating, culture, outlook; agencies count less
target = 5                # one of your target companies
location = 15             # see [places]
pay = 10
experience = 5
recency = 5

[places]                  # how good a job in each country is, 0-1 (ISO codes). Your [search] locations and remote work
                          # open to your home country count 1; a remote job limited to one country counts as that country.
IN = 0.8
other = 0.3               # any country not listed

[living]                  # what life costs you now; `jh worth` works out from it what a job elsewhere must pay to leave you the same
city = "Bengaluru"
people = 1                # who would live there with them, themselves included; the family that stays at home doesn't count
owns = false              # a home of their own or their family's: no rent where they live now
rent = 0                  # a month, in comp_currency; 0: what is typical for the city
spend = 0                 # a month, everything but rent, for these people; 0: what is typical
rent_on = ""              # the day it was said: it grows with India's prices since
spend_on = ""

[fx]                      # comp_currency per unit of another currency; fetched weekly (`jh worth --rates`), what you write here wins

[resume]                  # how resumes are made; the bot sets these when you state a preference
template = ""             # your usual template id (jh resume templates); empty = pick per job from your own templates
page = "template"         # "template" (its own size), "A4", "Letter", or "by-country" (A4 except US and Canada)
overflow = "ask"          # past one page: "ask" (show the options), "drop-bullets" (weakest first) or "shrink" (smaller type)

[models]                  # which model does what; the person picks them in the app (kabootar/models.py carries it out)
chat = "anthropic/claude-sonnet-5-6"   # the bot itself
write = "anthropic/claude-sonnet-5-6"  # what other people read: resumes, letters, first messages
quick = "anthropic/claude-sonnet-5-6"  # a highlighted line made shorter, a wording changed
work = "zai/glm-5.3-flash"             # its helpers: routines, checks, whatever runs in the background
sort = "zai/glm-5.3-flash"             # reading and grading found jobs and mails: hundreds of small calls a day
spare = "zai/glm-5.3-flash"            # when the money is gone or the chosen one doesn't answer
thinking = "medium"                    # low, medium, high
cap_usd = 10                           # a month, for models that are paid by use; 0: none of those

[audit]                   # approvals audit (jh act audit): outward browser actions with no approval behind them
action_log = ""           # the browser's action log (web-search-mcp state/browser-actions.jsonl); "" = off
client = "career"         # this bot's name in that log: WS_SESSION in the bot's environment
telegram_secrets = ""     # also message the approvers directly, with the token in this file (TELEGRAM_BOT_TOKEN=...)

[caps]                    # only without the app: max approved-or-done per kind per UTC day
apply = 5
message = 15
connect = 15
email_send = 20
follow_up = 20
proposal = 5
profile_refresh = 2
"""


DEFAULTS = tomllib.loads(TEMPLATE)


GROWS = (("search", "comp_floor"), ("search", "comp_floor_remote"), ("living", "rent"), ("living", "spend"))  # amounts of the day they were said


def load(home):
    """The user's preferences over the template's. A key the user deleted falls back to the template value, so a
    missing `never_auto` can never mean "nothing is protected"."""
    with (home / PREFERENCES_RELATIVE_PATH).open("rb") as file:
        user = tomllib.load(file)
    merged = {**DEFAULTS, **user}
    for table in ("modes", "caps", "search", "weights", "places", "living", "fx", "resume", "models", "audit"):
        merged[table] = {**DEFAULTS[table], **user.get(table, {})}
    merged["fx"] = {**worth.rates(home, merged["search"]["comp_currency"]), **merged["fx"]}
    merged["cities"] = worth.cities(home)
    if merged["search"]["comp_currency"] == "INR":
        inflation = worth.kept(home, worth.RATES_PATH).get("inflation")
        for table, key in GROWS:
            merged[table][key] = worth.grown(merged[table][key], merged[table][f"{key}_on"], inflation)
    if merged["click_log"]:
        merged["click_log"] = str(home / merged["click_log"])  # relative to the workspace; an absolute path stays
    return merged


def floor_for(search, remote):
    """The least pay worth it at home: going to an office can mean moving, so it has a price of its own. Abroad: worth.floor_in."""
    return (search["comp_floor_remote"] if remote else 0) or search["comp_floor"]


def scoring(prefs):
    """What the scorer reads: the [search] table with [weights], [places] and [fx] attached, and the lowest pay in each city abroad."""
    floors = worth.abroad(worth.everywhere(prefs["search"], prefs["living"], prefs["fx"], prefs.get("cities", worth.CITIES)))
    return {**prefs["search"], "weights": prefs["weights"], "places": prefs["places"], "fx": prefs["fx"], "floors": floors}


def toml_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return f"[{', '.join(toml_value(str(item)) for item in value)}]"
    return json.dumps(str(value), ensure_ascii=False)  # a JSON string is a TOML string


def put(text, table, key, value):
    """One setting changed, and for an amount of money the day it was said."""
    text = set_toml(text, table, key, value)
    return set_toml(text, table, f"{key}_on", utc_now().date().isoformat()) if (table, key) in GROWS else text


def set_toml(text, table, key, value):
    """The same file with one value changed; every other line, comments included, stays."""
    lines = text.splitlines()
    heads = [number for number, line in enumerate(lines) if re.match(r"\s*\[", line)]
    if table is None:
        start, end = 0, heads[0] if heads else len(lines)
    else:
        begin = next((number for number in heads if re.match(rf"\s*\[{re.escape(table)}\]", lines[number])), None)
        if begin is None:
            lines += ["", f"[{table}]"]
            begin = len(lines) - 1
            heads.append(begin)
        start, end = begin + 1, next((number for number in heads if number > begin), len(lines))
    new = f"{key} = {toml_value(value)}"  # `key` is written as it is: a quoted one stays quoted
    at = next((number for number in range(start, end) if re.match(rf"\s*{re.escape(key)}\s*=", lines[number])), None)
    if at is None:
        while end > start and not lines[end - 1].strip():
            end -= 1
        lines.insert(end, new)
    else:
        last = at
        while not whole_value("\n".join(lines[at:last + 1])):  # a list over several lines
            last += 1
        comment = re.search(r"\s+#[^\"\]]*$", lines[last])
        lines[at:last + 1] = [new + (comment[0] if comment else "")]
    changed = "\n".join(lines) + "\n"
    tomllib.loads(changed)
    return changed


def whole_value(text):
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return False
    return True
