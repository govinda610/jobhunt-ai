"""One employee rating for a company, as seen from one job: every review source counted 1:1.

Each source's rating is pulled toward a prior by how few reviews it has (a Bayesian average: 4.0 on one review is
about 3.55, 3.0 on 3,100 stays 3.0), then narrowed step by step to the reviewers most like the job: the rest of the
job's country, its city, its kind of role, the last months. Each step is pulled toward the step before it, so a
small group moves the rating a little and a large one decides it. Ratings only order jobs; they never exclude one.
Pure: rows come from the company_ratings table, `breakdown` is JSON {"location": [[name, rating, count]...],
"role": [...], "recent": [rating, count]}."""

import json
import re

from jh import places

CITY_SPELLINGS = {"bangalore": "bengaluru", "gurgaon": "gurugram", "bombay": "mumbai", "madras": "chennai",
                  "calcutta": "kolkata", "new delhi": "delhi", "delhi ncr": "delhi", "mysore": "mysuru"}
TITLE_NOISE = {"senior", "sr", "junior", "jr", "lead", "principal", "staff", "associate", "head", "chief", "i", "ii",
               "iii", "iv", "and", "of", "the", "to", "for", "in", "at", "intern", "trainee"}


def shrink(rating, reviews, prior, strength):
    """The Bayesian average: `reviews` reviews averaging `rating`, plus `strength` imaginary reviews at `prior`."""
    if rating is None or not reviews:
        return prior
    return (reviews * rating + strength * prior) / (reviews + strength)


def composite(rows, job, prior, strength):
    """(rating, notes) from every usable source, or None when no source has a rating."""
    usable = [row for row in rows if row["rating"] is not None and row["reviews"] and not row.get("wrong")]
    if not usable:
        return None
    scored = [source_rating(row, job, prior, strength) for row in usable]
    return sum(value for value, _ in scored) / len(scored), "; ".join(note for _, note in scored)


def source_rating(row, job, prior, strength):
    value = shrink(row["rating"], row["reviews"], prior, strength)
    notes = [f"{row['source']} {row['rating']:g} ({row['reviews']})"]
    breakdown = json.loads(row.get("breakdown") or "{}")
    locations = breakdown.get("location") or []
    country = job.get("country") or places.country_of(job.get("location") or "")
    in_city = [item for item in locations if same_city(item[0], job.get("location") or "")]
    rest_of_country = [item for item in locations if item not in in_city and country
                       and places.country_of(item[0]) == country]
    roles = [item for item in breakdown.get("role") or [] if same_kind_of_role(item[0], job.get("title") or "")]
    recent = breakdown.get("recent")
    steps = [(f"in {country}", pool(rest_of_country)),
             ("in " + "/".join(item[0] for item in in_city), pool(in_city)),
             ("as " + "/".join(item[0] for item in roles), pool(roles)),
             ("recent", (recent[0], recent[1]) if recent and recent[1] else None)]
    for label, pooled in steps:
        if pooled:
            value = shrink(*pooled, value, strength)
            notes.append(f"{label} {pooled[0]:.2g} ({pooled[1]})")
    return value, ", ".join(notes)


def pool(items):
    """(mean rating, total count) of [name, rating, count] items, or None."""
    total = sum(item[2] for item in items)
    if not total:
        return None
    return sum(item[1] * item[2] for item in items) / total, total


def city_key(name):
    name = name.strip().lower()
    return CITY_SPELLINGS.get(name, name)


def same_city(name, location):
    """The breakdown's place is one of the cities in the job's location ("Bangalore/Kolkata/Delhi NCR")."""
    wanted = city_key(name)
    return any(city_key(part) == wanted for part in re.split(r"[/,;|()]| or ", location) if part.strip())


def title_words(title):
    return {word for word in re.split(r"[^a-z0-9]+", title.lower()) if word and word not in TITLE_NOISE}


def same_kind_of_role(name, title):
    return bool(title_words(name) & title_words(title))
