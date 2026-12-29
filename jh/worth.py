"""What a job in another city must pay to leave the person where their lowest pay leaves them at home: the same savings, in the money of
home, and the same life at that city's prices, after that country's taxes. Relocation firms do it this way (ECA, Mercer): savings stay
as they are, only what is spent follows the prices."""

import json
import math
import tomllib
import urllib.request
from functools import lru_cache
from pathlib import Path

from jh import netpay
from jh.timeutil import iso, parse, utc_now

COSTS = tomllib.loads((Path(__file__).parent / "living_costs.toml").read_text(encoding="utf-8"))
CITIES, TYPICAL = COSTS["cities"], COSTS["typical"]
RATES_PATH = Path("pay") / "rates.json"
RATES_FROM = "https://open.er-api.com/v6/latest/"  # free, no key, "Rates By Exchange Rate API"
RATES_DAYS = 6


def refresh_rates(home, currency):
    """Exchange rates of this week, kept in the workspace: what one unit of each currency is in `currency`."""
    path = home / RATES_PATH
    old = json.loads(path.read_text()) if path.exists() else {}
    if old.get("currency") == currency and (utc_now() - parse(old["at"])).days < RATES_DAYS:
        return {**old, "fetched": False}
    with urllib.request.urlopen(RATES_FROM + currency, timeout=30) as answer:
        per_unit = json.load(answer)["rates"]
    rates = {name: float(f"{1 / rate:.3g}") for name, rate in per_unit.items() if rate and name != currency}  # three digits: small moves of a rate don't change the scores
    new = {"currency": currency, "at": iso(utc_now()), "source": RATES_FROM, "rates": rates}
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(new))
    return {**new, "fetched": True}


def rates(home, currency):
    path = home / RATES_PATH
    kept = json.loads(path.read_text()) if path.exists() else {}
    return kept["rates"] if kept.get("currency") == currency else {}


def spending(living):
    """(rent, everything else) a month at home: what they said, or what is typical in their city for so many people."""
    here, typical, people = CITIES[living["city"]], CITIES[TYPICAL["city"]], max(1, living["people"])
    rent = living["rent"] or TYPICAL["rents"][min(people, 2) - 1] * here["rents"] / typical["rents"]
    other = living["spend"] or TYPICAL["spend_each"] * people * here["prices"] / typical["prices"]
    return rent, other


@lru_cache(maxsize=5000)
def in_hand(country, state, gross):
    """A year's pay after tax. In India the provident fund counts: it is saved, not spent."""
    if country == "india":
        pay = netpay.take_home(None, "india", {"fixed": gross})
        return pay["in_hand_monthly"] * 12 + 2 * pay["epf"]
    return netpay.take_home(None, country, {"fixed": gross, "state": state})["net_year"]


def gross_for(country, state, needed):
    """The least pay a year that leaves `needed` in hand, to three digits."""
    low = high = needed
    while in_hand(country, state, high) < needed:
        high *= 1.3
    while high - low > needed / 2000:
        middle = (low + high) / 2
        low, high = (low, middle) if in_hand(country, state, middle) >= needed else (middle, high)
    step = 10 ** (math.floor(math.log10(high)) - 2)
    return math.ceil(high / step) * step


def everywhere(search, living, fx):
    """One row for each city; [] when it can't be worked out: no lowest pay, or home isn't in India or not a city of the table."""
    floor = search["comp_floor"]
    if not floor or search["comp_currency"] != "INR" or living["city"] not in CITIES or CITIES[living["city"]]["country"] != "IN":
        return []
    here, (rent, other) = CITIES[living["city"]], spending(living)
    saved = in_hand("india", None, floor) - 12 * (rent + other)
    rows = []
    for name, there in CITIES.items():
        rate = fx.get(there["currency"]) if "currency" in there else 1
        if name == living["city"] or not rate:
            continue
        costs = 12 * (rent * there["rents"] / here["rents"] + other * there["prices"] / here["prices"])
        pay = gross_for(there.get("taxes", "india"), there.get("state"), (saved + costs) / rate)
        rows.append({"city": name, "country": there["country"], "currency": there.get("currency", "INR"), "pay": pay, "at_home": round(pay * rate, -4), "costs_month": round(costs / 12 / rate), "saved_year": round(saved)})
    return rows


def abroad(rows):
    """{city or country in small letters: the lowest pay there, in the money of home}. A country counts as its cheapest city: a posting
    that names no city is not turned down for it."""
    found = {}
    for row in rows:
        if row["currency"] != "INR":
            found[row["city"].lower()] = row["at_home"]
            found[row["country"]] = min(row["at_home"], found.get(row["country"], math.inf))
    return found


def floor_in(search, country, location):
    """(the lowest pay for a job there, the place it was worked out for), or None where home's lowest pay counts."""
    floors = search.get("floors") or {}
    place = next((name for name in floors if len(name) > 2 and name in (location or "").lower()), country)
    return (floors[place], place.title() if len(place) > 2 else place) if place in floors else None
