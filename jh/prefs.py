"""profile/preferences.toml: the template written by `jh init`, and the loader."""

import tomllib
from pathlib import Path

PREFERENCES_RELATIVE_PATH = Path("profile") / "preferences.toml"

TEMPLATE = """\
timezone = "Asia/Kolkata"
approvers = []            # e.g. ["telegram:123456789"]; only these may approve
never_auto = ["referral_ask", "first_message_known", "public_post", "offer_decision", "negotiate", "paid_action"]
approval_ttl_hours = 48
click_log = ""            # the bot's message log (Pots: "../bot.sqlite"); when set, approving needs a real button press there

[modes]                   # "ask" (default) or "auto"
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
locations = []            # preferred cities
countries = ["India"]
remote_ok = true
min_years = 0
max_years = 99
comp_floor = 0            # per year, in comp_currency (INR: 100000 per LPA)
comp_currency = "INR"
dealbreakers = []         # words that exclude a job when they appear in its title or description
brief_jobs = 5            # jobs in the morning brief
fit_bar = 60              # minimum fit to count as worth acting on
ghost_ceiling = 70        # above this the job is flagged as probably not real

[caps]                    # max approved-or-done per kind per UTC day
apply = 5
message = 15
connect = 15
email_send = 20
follow_up = 20
proposal = 5
profile_refresh = 2
"""


DEFAULTS = tomllib.loads(TEMPLATE)


def load(home):
    """The user's preferences over the template's. A key the user deleted falls back to the template value, so a
    missing `never_auto` can never mean "nothing is protected"."""
    with (home / PREFERENCES_RELATIVE_PATH).open("rb") as file:
        user = tomllib.load(file)
    merged = {**DEFAULTS, **user}
    for table in ("modes", "caps", "search"):
        merged[table] = {**DEFAULTS[table], **user.get(table, {})}
    if merged["click_log"]:
        merged["click_log"] = str(home / merged["click_log"])  # relative to the workspace; an absolute path stays
    return merged
