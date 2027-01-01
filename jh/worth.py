"""What a job in another city must pay to leave the person where the better of their two lowest pays leaves them in India: the same savings, in
the money of home, and the same life at that city's prices, after that country's taxes. Relocation firms do it this way (ECA, Mercer): savings
stay as they are, only what is spent follows the prices. What they give their family counts as savings: it stays the same in rupees.

The figures keep themselves up to date (`refresh`): exchange rates every week, prices and rents of cities every month, India's inflation too."""

import json
import math
import re
import tomllib
import urllib.request
from datetime import date
from functools import lru_cache
from pathlib import Path

from jh import netpay
from jh.timeutil import iso, parse, utc_now

COSTS = tomllib.loads((Path(__file__).parent / "living_costs.toml").read_text(encoding="utf-8"))
CITIES, TYPICAL = COSTS["cities"], COSTS["typical"]
RATES_PATH, COSTS_PATH = Path("pay") / "rates.json", Path("pay") / "costs.json"
RATES_FROM = "https://open.er-api.com/v6/latest/"  # free, no key, "Rates By Exchange Rate API"
INFLATION_FROM = "https://www.imf.org/external/datamapper/api/v1/PCPIPCH/IND"  # a year's rise of prices in percent, the running and the next year forecast
RATES_DAYS, COSTS_DAYS = 6, 30
COUNTRY = {"IN": "India", "AE": "United Arab Emirates", "SG": "Singapore", "MY": "Malaysia", "JP": "Japan", "CH": "Switzerland", "GB": "United Kingdom", "DE": "Germany", "US": "United States"}
JUMP = 0.35  # a city whose prices moved more than this since these files were written was misread, or needs a look
BROWSER = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
STEP = 50000  # a lowest pay goes up in steps, so jobs aren't ranked again over a few rupees


# ------------------------------------------------------------ kept up to date

def kept(home, path):
    return json.loads((home / path).read_text()) if (home / path).exists() else {}


def fetch(url, agent="curl/8"):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": agent}), timeout=30) as answer:
        return answer.read().decode()


def refresh(home, currency):
    """What is too old is fetched again. Returns what happened to each; one source that is down doesn't stop the other."""
    (home / RATES_PATH).parent.mkdir(exist_ok=True)
    said = {}
    for name, path, days, make in (("rates", RATES_PATH, RATES_DAYS, lambda: new_rates(currency)), ("costs", COSTS_PATH, COSTS_DAYS, new_costs)):
        old = kept(home, path)
        if old and old.get("currency", currency) == currency and (utc_now() - parse(old["at"])).days < days:
            said[name] = {"at": old["at"], "fetched": False}
            continue
        try:
            new = {"at": iso(utc_now()), **make()}
            (home / path).write_text(json.dumps(new))
            said[name] = {"at": new["at"], "fetched": True}
        except (OSError, ValueError, KeyError) as error:
            said[name] = {"at": old.get("at"), "fetched": False, "error": f"{type(error).__name__}: {error}"[:200]}
    return said


def new_rates(currency):
    """What one unit of each currency is in `currency`, and by how many percent India's prices rise in each year."""
    per_unit = json.loads(fetch(RATES_FROM + currency))["rates"]
    rates = {name: float(f"{1 / rate:.3g}") for name, rate in per_unit.items() if rate and name != currency}  # three digits: small moves of a rate don't change the scores
    prices = json.loads(fetch(INFLATION_FROM))["values"]["PCPIPCH"]["IND"]
    return {"currency": currency, "rates": rates, "inflation": {year: rise for year, rise in prices.items() if int(year) >= 2025}}


def new_costs():
    """{city: [prices, rents]} from Numbeo's page. A page that no longer reads as one is an error, not a new set of prices."""
    found = {(name, country): [float(prices), float(rents)] for name, country, prices, rents in re.findall(
        r'class="discreet_link">([^<,]+)(?:, [^<,]+)*, ([^<,]+)</a></td>\s*<td[^>]*>([\d.]+)</td>\s*<td[^>]*>([\d.]+)</td>', fetch(COSTS["source"], BROWSER))}
    cities, odd = {}, []
    for name, city in CITIES.items():
        now = found.get((city.get("like") or city.get("page") or name, COUNTRY[city["country"]]))  # there is a London in Canada
        if now and all(abs(new / old - 1) <= JUMP for new, old in zip(now, (city["prices"], city["rents"]), strict=True)):
            cities[name] = now
        else:
            odd.append(name)
    if len(odd) > len(CITIES) / 4:
        raise ValueError(f"{COSTS['source']} gives no believable figures for {', '.join(odd[:5])}")
    return {"cities": cities, "odd": odd}


def rates(home, currency):
    found = kept(home, RATES_PATH)
    return found["rates"] if found.get("currency") == currency else {}


def cities(home):
    """The cities with their newest prices and rents."""
    newer = kept(home, COSTS_PATH).get("cities", {})
    return {name: {**city, **(dict(zip(("prices", "rents"), newer[name], strict=True)) if name in newer else {})} for name, city in CITIES.items()}


def grown(amount, said_on, inflation, today=None):
    """An amount of the day they said it, raised with India's prices since: worth the same now. It never goes down."""
    if not amount or not said_on or not inflation:
        return amount
    start, today = date.fromisoformat(said_on[:10]), today or utc_now().date()
    factor = 1.0
    for year in range(start.year, today.year + 1):
        days = (min(today, date(year, 12, 31)) - max(start, date(year, 1, 1))).days + (year < today.year)
        rise = inflation.get(str(year), inflation[max(inflation)])
        factor *= (1 + rise / 100) ** (max(0, days) / 365)
    step = STEP if amount >= 20 * STEP else 100
    return max(amount, round(amount * factor / step) * step) if amount * factor - amount >= step / 2 else amount


# ------------------------------------------------------------ the sum

def spending(living, cities=CITIES, city=None):
    """(rent, everything else) a month for the ones who live on it, in rupees at that city's prices. At home it is what they said, or what is typical
    for so many people there; a home of their own costs no rent, but in another city they would pay one."""
    city = city or living["city"]
    there, here, typical = cities[city], cities[living["city"]], cities[TYPICAL["city"]]
    people = max(1, living["people"])
    if living["owns"]:
        rent = 0 if city == living["city"] else TYPICAL["rents"][min(people, 2) - 1] * there["rents"] / typical["rents"]
    elif living["rent"]:
        rent = living["rent"] * there["rents"] / here["rents"]
    else:
        rent = TYPICAL["rents"][min(people, 2) - 1] * there["rents"] / typical["rents"]
    other = living["spend"] * there["prices"] / here["prices"] if living["spend"] else TYPICAL["spend_each"] * people * there["prices"] / typical["prices"]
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


def office_city(search, living, cities=CITIES):
    """Where a job with an office would be: home when that is one of their places, else the first place they named that is in the table."""
    named = [place for place in search["locations"] if place in cities and cities[place]["country"] == "IN"]
    return living["city"] if living["city"] in named or not named else named[0]


def left_over(search, living, cities=CITIES):
    """[(what a year leaves after tax and life, the pay, where)] of their two lowest pays, the better one first."""
    office = office_city(search, living, cities)
    pays = [(search["comp_floor"], office), (search["comp_floor_remote"], living["city"])]
    return sorted(((in_hand("india", None, pay) - 12 * sum(spending(living, cities, city)), pay, city) for pay, city in pays if pay), reverse=True)


def everywhere(search, living, fx, cities=CITIES):
    """One row for each city; [] when it can't be worked out: no lowest pay, or home isn't in India or not a city of the table."""
    if not search["comp_floor"] or search["comp_currency"] != "INR" or living["city"] not in cities or cities[living["city"]]["country"] != "IN":
        return []
    saved, people = left_over(search, living, cities)[0][0], max(1, living["people"])
    rows = []
    for name, there in cities.items():
        rate = fx.get(there["currency"]) if "currency" in there else 1
        if name == living["city"] or "like" in there or not rate:
            continue
        rent, other = spending(living, cities, name)
        flight, flown_in = there.get("flight", (0, "INR"))
        extra = there.get("insurance", (0, 0))[min(people, 2) - 1] * rate + people * flight * (fx.get(flown_in, 0) if flown_in != "INR" else 1)
        pay = gross_for(there.get("taxes", "india"), there.get("state"), (saved + 12 * (rent + other) + extra) / rate)
        rows.append({"city": name, "country": there["country"], "currency": there.get("currency", "INR"), "pay": pay, "at_home": round(pay * rate, -4), "costs_month": round((rent + other) / rate),
                     "extra_year": round(extra / rate), "saved_year": round(saved), "market": there.get("market")})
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
