"""profile/preferences.toml: the template written by `jh init`, and the loader."""

import tomllib
from pathlib import Path

PREFERENCES_RELATIVE_PATH = Path("profile") / "preferences.toml"

TEMPLATE = """\
timezone = "Asia/Kolkata"
approvers = []            # e.g. ["telegram:123456789"]; only these may approve
never_auto = ["referral_ask", "first_message_known", "public_post", "offer_decision", "negotiate", "paid_action"]
approval_ttl_hours = 48

[modes]                   # "ask" (default) or "auto"
apply = "ask"
email_send = "ask"
message = "ask"
connect = "ask"
proposal = "ask"
follow_up = "ask"
profile_edit = "ask"
negotiate = "ask"

[caps]                    # max approved-or-done per kind per UTC day
apply = 5
message = 15
connect = 15
email_send = 20
follow_up = 20
proposal = 5
"""


DEFAULTS = tomllib.loads(TEMPLATE)


def load(home):
    """The user's preferences over the template's. A key the user deleted falls back to the template value, so a
    missing `never_auto` can never mean "nothing is protected"."""
    with (home / PREFERENCES_RELATIVE_PATH).open("rb") as file:
        user = tomllib.load(file)
    merged = {**DEFAULTS, **user}
    for table in ("modes", "caps"):
        merged[table] = {**DEFAULTS[table], **user.get(table, {})}
    return merged
