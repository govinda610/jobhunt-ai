"""Pure scoring: how well a job fits the user's search (fit), and how likely a posting is a ghost or a scam (ghost).

Missing data never excludes a job: an unknown value scores a neutral half. Exclusions only on stated contradictions."""

import re

from jh import synonyms
from jh.synonyms import DEFAULT_GROUPS
from jh.timeutil import parse

ROLE_WEIGHT = 30
SKILLS_WEIGHT = 25
EXPERIENCE_WEIGHT = 10
LOCATION_WEIGHT = 10
PAY_WEIGHT = 10
COMPANY_WEIGHT = 10
RECENCY_WEIGHT = 5
NEUTRAL = 0.5

CONSULTANCY_TYPES = ("consultancy", "staffing")
ASKS_FOR_MONEY = ("registration fee", "security deposit", "pay fees", "training fee", "refundable")
TITLE_SIGNALS = ("walk-in", "urgent hiring", "multiple openings", "work from home", "earn")
SHORT_DESCRIPTION = 200
SEARCH_TERM_FIELDS = ("roles", "skills", "locations", "dealbreakers")
JOB_TEXT_FIELDS = ("title", "description", "location")


def fit(job, search, now, groups=DEFAULT_GROUPS):
    """(score 0-100, reasons). A stated contradiction gives 0 and a reason starting `excluded:`.
    Text is compared in canonical form, so abbreviations and spellings in the groups match."""
    job = canonical_job(job, groups)
    search = canonical_search(search, groups)
    excluded = exclusion(job, search)
    if excluded:
        return 0, [f"excluded: {excluded}"]
    parts = [
        role_part(job, search),
        skills_part(job, search),
        experience_part(job, search),
        location_part(job, search),
        pay_part(job, search),
        company_part(job, search),
        recency_part(job, now),
    ]
    return sum(points for points, _ in parts), [reason for _, reason in parts]


def ghost(job, now):
    """(score 0-100, reasons) for how likely the posting is dead, a ghost or a scam."""
    signals = [
        age_signal(job, now),
        freshness_signal(job),
        short_description_signal(job),
        title_signal(job),
        employer_signal(job),
        scam_signal(job),
        no_pay_no_description_signal(job),
    ]
    found = [signal for signal in signals if signal is not None]
    return min(100, sum(points for points, _ in found)), [reason for _, reason in found]


def canonical_job(job, groups):
    return {**job, **{field: synonyms.canonical(job.get(field) or "", groups) for field in JOB_TEXT_FIELDS}}


def canonical_search(search, groups):
    return {**search, **{field: [synonyms.canonical(term, groups) for term in search[field]] for field in SEARCH_TERM_FIELDS}}


def exclusion(job, search):
    """The first stated contradiction, as a short sentence; None when the job is not excluded."""
    text = f"{job.get('title') or ''} {job.get('description') or ''}"
    for word in search["dealbreakers"]:
        if mentions(text, word):
            return f'dealbreaker "{word}"'
    if job.get("company_tier") == "avoid":
        return "company is on the avoid list"
    if country_outside(job, search):
        return f"{job['country']} is not in your countries and the job is not remote"
    if pay_stated(job, search) and job["comp_max"] < search["comp_floor"]:
        return f"pay maximum is below your floor of {search['comp_floor']}"
    span = exp_span(job.get("exp_text"))
    if span is not None and span[0] > search["max_years"]:
        return f"needs {span[0]:g} years, above your maximum of {search['max_years']}"
    return None


def country_outside(job, search):
    stated = job.get("country")
    if not stated or stated.lower() in {country.lower() for country in search["countries"]}:
        return False
    return not job.get("remote") and not search["remote_ok"]


def pay_stated(job, search):
    """Pay counts only when it is in the currency the user's floor is set in."""
    return job.get("comp_max") is not None and job.get("comp_currency") == search["comp_currency"]


def role_part(job, search):
    roles = search["roles"]
    if not roles:
        return scaled(ROLE_WEIGHT, NEUTRAL), f"role {scaled(ROLE_WEIGHT, NEUTRAL)}/{ROLE_WEIGHT}: no target roles set"
    title_words = set(words(job.get("title")))
    best_role, best = max(((role, role_match(role, title_words)) for role in roles), key=lambda pair: pair[1])
    points = scaled(ROLE_WEIGHT, best)
    if best == 1:
        return points, f'role {points}/{ROLE_WEIGHT}: matches "{best_role}"'
    if best == 0:
        return points, f"role 0/{ROLE_WEIGHT}: no target role words in the title"
    return points, f'role {points}/{ROLE_WEIGHT}: some words of "{best_role}" are in the title'


def role_match(role, title_words):
    role_words = words(role)
    if not role_words:
        return 0.0
    return sum(1 for word in role_words if word in title_words) / len(role_words)


def skills_part(job, search):
    skills = search["skills"]
    if not skills:
        return scaled(SKILLS_WEIGHT, NEUTRAL), f"skills {scaled(SKILLS_WEIGHT, NEUTRAL)}/{SKILLS_WEIGHT}: no skills set"
    text = f"{job.get('title') or ''} {job.get('description') or ''}"
    found = sum(1 for skill in skills if mentions(text, skill))
    points = scaled(SKILLS_WEIGHT, found / len(skills))
    return points, f"skills {points}/{SKILLS_WEIGHT}: {found} of {len(skills)} of your skills appear"


def experience_part(job, search):
    span = exp_span(job.get("exp_text"))
    if span is None:
        return scaled(EXPERIENCE_WEIGHT, NEUTRAL), f"experience {scaled(EXPERIENCE_WEIGHT, NEUTRAL)}/{EXPERIENCE_WEIGHT}: not stated"
    fraction = experience_fraction(span, search)
    points = scaled(EXPERIENCE_WEIGHT, fraction)
    return points, f"experience {points}/{EXPERIENCE_WEIGHT}: asks {span[0]:g}-{span[1]:g} years"


def experience_fraction(span, search):
    low, high = span
    if low <= search["max_years"] and high >= search["min_years"]:
        return 1.0
    gap = search["min_years"] - high if high < search["min_years"] else low - search["max_years"]
    return NEUTRAL if gap <= 2 else 0.0


def location_part(job, search):
    location = job.get("location") or ""
    city = next((city for city in search["locations"] if city.lower() in location.lower()), None)
    if city:
        return scaled(LOCATION_WEIGHT, 1), f"location {scaled(LOCATION_WEIGHT, 1)}/{LOCATION_WEIGHT}: in {city}"
    if job.get("remote") and search["remote_ok"]:
        return scaled(LOCATION_WEIGHT, 1), f"location {scaled(LOCATION_WEIGHT, 1)}/{LOCATION_WEIGHT}: remote is fine"
    if not location and not job.get("remote"):
        return scaled(LOCATION_WEIGHT, NEUTRAL), f"location {scaled(LOCATION_WEIGHT, NEUTRAL)}/{LOCATION_WEIGHT}: not stated"
    return scaled(LOCATION_WEIGHT, 0.2), f"location {scaled(LOCATION_WEIGHT, 0.2)}/{LOCATION_WEIGHT}: not a preferred place"


def pay_part(job, search):
    if pay_stated(job, search) and job["comp_max"] >= search["comp_floor"]:
        return PAY_WEIGHT, f"pay {PAY_WEIGHT}/{PAY_WEIGHT}: stated and above your floor"
    return scaled(PAY_WEIGHT, NEUTRAL), f"pay {scaled(PAY_WEIGHT, NEUTRAL)}/{PAY_WEIGHT}: not stated"


def company_part(job, search):
    listed = (job.get("company") or "").lower() in {name.lower() for name in search["companies"]}
    if listed or job.get("company_tier") == "target":
        return COMPANY_WEIGHT, f"company {COMPANY_WEIGHT}/{COMPANY_WEIGHT}: a target company"
    return scaled(COMPANY_WEIGHT, NEUTRAL), f"company {scaled(COMPANY_WEIGHT, NEUTRAL)}/{COMPANY_WEIGHT}: not on your list"


def recency_part(job, now):
    age = age_days(job.get("posted_at"), now)
    if age is None:
        return scaled(RECENCY_WEIGHT, NEUTRAL), f"recency {scaled(RECENCY_WEIGHT, NEUTRAL)}/{RECENCY_WEIGHT}: posting date unknown"
    fraction = recency_fraction(age)
    points = scaled(RECENCY_WEIGHT, fraction)
    return points, f"recency {points}/{RECENCY_WEIGHT}: posted {age} days ago"


def recency_fraction(age):
    if age <= 2:
        return 1.0
    if age <= 7:
        return 0.7
    if age <= 30:
        return 0.4
    return 0.2


def age_signal(job, now):
    age = age_days(job.get("posted_at") or job.get("first_seen"), now)
    if age is None or age <= 45:
        return None
    if age > 60:
        return 30, f"listed {age} days ago +30"
    return 20, f"listed {age} days ago +20"


def freshness_signal(job):
    if job.get("freshness") == "closed":
        return 40, "marked closed +40"
    if job.get("freshness") == "likely_closed":
        return 30, "marked likely closed +30"
    return None


def short_description_signal(job):
    if len(job.get("description") or "") < SHORT_DESCRIPTION:
        return 10, "description under 200 characters +10"
    return None


def title_signal(job):
    title = (job.get("title") or "").lower()
    for signal in TITLE_SIGNALS:
        if signal in title:
            return 15, f'title says "{signal}" +15'
    return None


def employer_signal(job):
    employer = (job.get("employer_type") or "").lower()
    if employer in CONSULTANCY_TYPES:
        return 15, f"employer is a {employer} +15"
    return None


def scam_signal(job):
    text = f"{job.get('title') or ''} {job.get('description') or ''}".lower()
    for phrase in ASKS_FOR_MONEY:
        if phrase in text:
            return 50, f'scam signal: "{phrase}" +50'
    return None


def no_pay_no_description_signal(job):
    if job.get("comp_max") is None and not job.get("comp_text") and not job.get("description"):
        return 10, "no pay and no description +10"
    return None


def scaled(weight, fraction):
    """weight x fraction, rounded half up so that a half point never rounds down."""
    return int(weight * fraction + 0.5)


def words(text):
    return re.findall(r"\w+", (text or "").lower())


def mentions(text, phrase):
    """Whether the phrase appears as whole words, case-insensitively (so `java` is not in `javascript`)."""
    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text, re.IGNORECASE) is not None


def exp_span(text):
    """(low, high) years from text like `5-10 Yrs`, `8+ years` or `3 Years`; None when no number is stated."""
    numbers = [float(number) for number in re.findall(r"\d+(?:\.\d+)?", text or "")]
    if not numbers:
        return None
    return (numbers[0], numbers[-1])


def age_days(stamp, now):
    """Whole days between an ISO UTC stamp and now; None when there is no stamp."""
    if not stamp:
        return None
    return (now - parse(stamp)).days
