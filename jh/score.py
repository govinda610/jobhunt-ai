"""Pure scoring: how well a job fits the person (fit), how likely a posting is a ghost or a scam (ghost), and what a job
still lacks before it may be suggested (missing).

Missing data never excludes a job: an unknown value scores a neutral half. Only a gone posting, a job the agent
judged irrelevant and a company the person never wants to see are excluded; everything else (rating, pay, place,
experience, the avoid list, dealbreakers) only moves a job down the order.
The weights, the value of each place and the exchange rates come from preferences.toml ([weights], [places], [fx]);
the fit is scaled to 100 whatever the weights add up to."""

import re
from datetime import timedelta

from jh import places, ratings, synonyms, worth
from jh.prefs import DEFAULTS, floor_for
from jh.synonyms import DEFAULT_GROUPS
from jh.timeutil import parse

WEIGHTS = DEFAULTS["weights"]
NEUTRAL = 0.5
SKILLS_ENOUGH = 5         # this many of your skills in a posting is a full skills match
WORK_ENOUGH = 3           # this many of your wanted kinds of work in a posting is a full work match (before judgment)
RATING_LOW = 2.0          # a combined employee rating at or below this earns none of the rating's share
RATING_GOOD = 4.3         # at or above this, the rating's full share
PENALTY = 0.5             # the company is on the avoid list, or the posting names a dealbreaker: the fit counts this much
GONE = ("closed", "likely_closed")
AGENCY_FACTOR = 0.6       # an agency hides the employer: its company part counts this much
REMOTE_UNSTATED = 0.8     # a remote job that does not say where it can be done from
POST_DESCRIPTION = 120    # ...except a LinkedIn post, which is short and whole
READY_DESCRIPTION = 400   # a description shorter than this was not really read
READY_HOURS = 72          # an open check older than this is stale

HYBRID = re.compile(r"hybrid|in[- ]office|on-?site", re.IGNORECASE)  # "remote" some days: still a job to live near
CONSULTANCY_TYPES = ("consultancy", "staffing")
ASKS_FOR_MONEY = ("registration fee", "security deposit", "pay fees", "training fee", "refundable")
TITLE_SIGNALS = ("walk-in", "urgent hiring", "multiple openings", "work from home", "earn")
SHORT_DESCRIPTION = 200
SEARCH_TERM_FIELDS = ("roles", "skills", "work", "locations", "dealbreakers")
JOB_TEXT_FIELDS = ("title", "description", "location")


def fit(job, search, now, groups=DEFAULT_GROUPS):
    """(score 0-100, reasons). A gone posting or a job judged irrelevant gives 0 and a reason starting `excluded:`;
    a penalty multiplies the score and adds a reason starting `penalty:`.
    Text is compared in canonical form, so abbreviations and spellings in the groups match."""
    job = canonical_job(job, groups)
    search = canonical_search(search, groups)
    excluded = exclusion(job)
    if excluded:
        return 0, [f"excluded: {excluded}"]
    weights = {**WEIGHTS, **search.get("weights", {})}
    parts = [
        role_part(job, search, weights["role"]),
        skills_part(job, search, weights["skills"]),
        work_part(job, search, weights["work"]),
        goals_part(job, weights["goals"]),
        company_part(job, search, weights["company"]),
        target_part(job, search, weights["target"]),
        location_part(job, search, weights["location"]),
        pay_part(job, search, weights["pay"]),
        experience_part(job, search, weights["experience"]),
        recency_part(job, now, weights["recency"]),
    ]
    total = sum(weights.values()) or 1
    found = penalties(job, search)
    value = 100 * sum(points for points, _ in parts) / total * PENALTY ** len(found)
    return int(value + 0.5), [reason for _, reason in parts] + [f"penalty: {name} (x{PENALTY:g})" for name in found]


def missing(job, now):
    """What a job still lacks before it may be suggested to the person; [] when it is ready. `job` carries its
    company's rated_at, culture and outlook as company_rated_at, company_culture, company_outlook."""
    gaps = []
    enough = POST_DESCRIPTION if job.get("verified_where") == "post" else READY_DESCRIPTION
    length = job["words"] if "words" in job else len(job.get("description") or "")  # a list has the length alone (vetting.BRIEF)
    if not job.get("vetted_at") or length < enough:
        gaps.append("the full posting read (jh vet)")
    checked = job.get("verified_at")
    if job.get("freshness") != "verified_open" or not checked or now - parse(checked) > timedelta(hours=READY_HOURS):
        gaps.append(f"an open check in the last {READY_HOURS} hours (jh vet)")
    if not job.get("company_rated_at"):
        gaps.append("the company's rating looked up (jh vet)")
    if (job.get("company_culture") is None or job.get("company_outlook") is None) and not job.get("company_intel_at"):
        gaps.append("the company judged: culture and outlook (jh company set)")
    if job.get("work_fit") is None or job.get("goal_fit") is None:
        gaps.append("the job judged: work and goals (jh judge)")
    return gaps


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


def exclusion(job):
    """Why the job is out of the running, as a short sentence; None when it is not."""
    if job.get("freshness") in GONE:
        return "the posting is closed or gone"
    if job.get("work_fit") == 0:
        return "judged irrelevant (work 0/5)"
    if job.get("company_never"):
        return "on the list of companies never to show"
    return None


def penalties(job, search):
    """What halves the fit: each dealbreaker the posting names, and the avoid list."""
    text = f"{job.get('title') or ''} {job.get('description') or ''}"
    found = [f'dealbreaker "{word}"' for word in search["dealbreakers"] if mentions(text, word)]
    if job.get("company_tier") == "avoid":
        found.append("company on the avoid list")
    return found


def pay_in_floor_currency(job, search):
    """The stated pay maximum in the floor's currency; None when no pay is stated or its currency has no [fx] rate."""
    if job.get("comp_max") is None:
        return None
    currency = job.get("comp_currency")
    if currency == search["comp_currency"]:
        return job["comp_max"]
    rate = search.get("fx", {}).get(currency or "")
    return job["comp_max"] * rate if rate else None


def role_part(job, search, weight):
    roles = search["roles"]
    if not roles:
        return scaled(weight, NEUTRAL), f"role {scaled(weight, NEUTRAL)}/{weight}: no target roles set"
    title_words = set(words(job.get("title")))
    best_role, best = max(((role, role_match(role, title_words)) for role in roles), key=lambda pair: pair[1])
    points = scaled(weight, best)
    if best == 1:
        return points, f'role {points}/{weight}: matches "{best_role}"'
    if best == 0:
        return points, f"role 0/{weight}: no target role words in the title"
    return points, f'role {points}/{weight}: some words of "{best_role}" are in the title'


def role_match(role, title_words):
    role_words = words(role)
    if not role_words:
        return 0.0
    return sum(1 for word in role_words if word in title_words) / len(role_words)


def skills_part(job, search, weight):
    skills = search["skills"]
    if not skills:
        return scaled(weight, NEUTRAL), f"skills {scaled(weight, NEUTRAL)}/{weight}: no skills set"
    found = terms_found(job, skills)
    points = scaled(weight, min(1.0, len(found) / min(len(skills), SKILLS_ENOUGH)))
    return points, f"skills {points}/{weight}: {len(found)} of your skills appear{listed(found)}"


def work_part(job, search, weight):
    """The agent's judgment of the work (0-5) once made; before that, your wanted kinds of work found in the posting."""
    if job.get("work_fit") is not None:
        points = scaled(weight, job["work_fit"] / 5)
        return points, f"work {points}/{weight}: judged {job['work_fit']}/5"
    if not search["work"]:
        return scaled(weight, NEUTRAL), f"work {scaled(weight, NEUTRAL)}/{weight}: not judged yet, no kinds of work set"
    found = terms_found(job, search["work"])
    points = scaled(weight, min(1.0, len(found) / min(len(search["work"]), WORK_ENOUGH)))
    return points, f"work {points}/{weight}: not judged yet; {len(found)} of your kinds of work appear{listed(found)}"


def goals_part(job, weight):
    if job.get("goal_fit") is None:
        return scaled(weight, NEUTRAL), f"goals {scaled(weight, NEUTRAL)}/{weight}: not judged yet"
    points = scaled(weight, job["goal_fit"] / 5)
    return points, f"goals {points}/{weight}: judged {job['goal_fit']}/5"


def company_part(job, search, weight):
    """Employee rating (every source combined, jh/ratings.py), culture and outlook, a third each (unknown ones
    neutral); an agency counts less."""
    combined = ratings.composite(job.get("company_ratings") or [], job, search["rating_prior"], search["rating_strength"])
    if combined:
        shares = [clamp((combined[0] - RATING_LOW) / (RATING_GOOD - RATING_LOW))]
        notes = [f"rated {combined[0]:.1f} ({combined[1]})"]
    else:
        shares, notes = [NEUTRAL], ["unrated"]
    for name in ("culture", "outlook"):
        value = job.get(f"company_{name}")
        shares.append(NEUTRAL if value is None else value / 5)
        notes.append(f"{name} not judged" if value is None else f"{name} {value}/5")
    fraction = sum(shares) / len(shares)
    if (job.get("employer_type") or "").lower() in CONSULTANCY_TYPES:
        fraction *= AGENCY_FACTOR
        notes.append(f"an agency (x{AGENCY_FACTOR:g})")
    points = scaled(weight, fraction)
    return points, f"company {points}/{weight}: {', '.join(notes)}"


def target_part(job, search, weight):
    listed_company = (job.get("company") or "").lower() in {name.lower() for name in search["companies"]}
    if listed_company or job.get("company_tier") == "target":
        return weight, f"target {weight}/{weight}: a target company"
    return 0, f"target 0/{weight}: not a target company"


def location_part(job, search, weight):
    """Your cities and remote work open to your home country count 1; elsewhere the country's [places] value."""
    location = job.get("location") or ""
    city = next((city for city in search["locations"] if city.lower() in location.lower()), None)
    if city:
        return weight, f"location {weight}/{weight}: in {city}"
    home = search["home_country"]
    if job.get("remote") and search["remote_ok"]:
        scope = job.get("remote_scope") or places.remote_scope_of(location)
        if scope in ("anywhere", home):
            return weight, f"location {weight}/{weight}: remote, open to {home}"
        if scope is None:
            points = scaled(weight, REMOTE_UNSTATED)
            return points, f"location {points}/{weight}: remote, but where from is not stated"
        return place_points(scope, search, weight, f"remote only from {scope}")
    country = job.get("country") or places.country_of(location)
    if country is None:
        reason = "not stated" if not location else f"{location}: country unknown"
        return scaled(weight, NEUTRAL), f"location {scaled(weight, NEUTRAL)}/{weight}: {reason}"
    return place_points(country, search, weight, f"in {country}" + (f" ({location})" if location else ""))


def place_points(country, search, weight, what):
    known = search["places"]
    value = known.get(country, known.get("other", NEUTRAL))
    points = scaled(weight, value)
    return points, f"location {points}/{weight}: {what}, worth {value:g}"


def move_floor(job, search):
    """(lowest pay, place) of a job that means living abroad; None for one at home, or remote work that can be done from home."""
    location, home = job.get("location") or "", search["home_country"]
    country = job.get("country") or places.country_of(location)
    if job.get("remote") and not HYBRID.search(location):
        country = job.get("remote_scope") or places.remote_scope_of(location)
        location = ""  # remote inside a country: they can live in its cheapest city
    return worth.floor_in(search, country, location) if country not in (None, home, "anywhere") else None


def pay_part(job, search, weight):
    pay = pay_in_floor_currency(job, search)
    at_home = job.get("remote") and not HYBRID.search(job.get("location") or "")
    floor, whose = floor_for(search, at_home), " for remote work" if at_home and search["comp_floor_remote"] else ""
    there = move_floor(job, search)
    if there:
        floor, whose = there[0], f" for {there[1]}, where the same life costs more"
    if pay is not None and pay >= floor:
        return weight, f"pay {weight}/{weight}: stated and above your floor{whose}"
    if pay is not None:
        return 0, f"pay 0/{weight}: stated and below your floor{whose}"
    return scaled(weight, NEUTRAL), f"pay {scaled(weight, NEUTRAL)}/{weight}: not stated"


def experience_part(job, search, weight):
    span = exp_span(job.get("exp_text"))
    if span is None:
        return scaled(weight, NEUTRAL), f"experience {scaled(weight, NEUTRAL)}/{weight}: not stated"
    points = scaled(weight, experience_fraction(span, search))
    return points, f"experience {points}/{weight}: asks {years_asked(span)} years"


def years_asked(span):
    """"3-5", or "10+" for a posting that names one number."""
    return f"{span[0]:g}+" if span[0] == span[1] else f"{span[0]:g}-{span[1]:g}"


def experience_fraction(span, search):
    low, high = span
    if low <= search["max_years"] and high >= search["min_years"]:
        return 1.0
    gap = search["min_years"] - high if high < search["min_years"] else low - search["max_years"]
    return NEUTRAL if gap <= 2 else 0.0


def recency_part(job, now, weight):
    age = age_days(job.get("posted_at"), now)
    if age is None:
        return scaled(weight, NEUTRAL), f"recency {scaled(weight, NEUTRAL)}/{weight}: posting date unknown"
    points = scaled(weight, recency_fraction(age))
    return points, f"recency {points}/{weight}: posted {age} days ago"


def recency_fraction(age):
    if age <= 2:
        return 1.0
    if age <= 7:
        return 0.7
    if age <= 30:
        return 0.4
    return 0.2


def terms_found(job, terms):
    text = f"{job.get('title') or ''} {job.get('description') or ''}"
    return [term for term in terms if mentions(text, term)]


def listed(found):
    return f" ({', '.join(found[:6])})" if found else ""


def clamp(value):
    return max(0.0, min(1.0, value))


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
