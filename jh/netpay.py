"""What a salary leaves in hand in a year and a month, after income tax and what an employee must pay in. Pay is given for a year:
{fixed, variable, payout, ...}; the variable counts at the share that is expected. A bonus paid once is left out: it isn't every month."""

import math
import tomllib
from datetime import date
from pathlib import Path

from jh.shared import UsageError

# Rates and limits for India's new tax regime. Keep them current: they change with the Finance Act.
DEFAULT_RULES = """\
# VERIFY against the current Finance Act every April. Read on 2026-12-28 for tax year 2026-27: sections 202 (slabs) and 156 (rebate)
# of the Income-tax Act, 2025: https://wm.incometaxindia.gov.in/w/section-202-78 and https://wm.incometaxindia.gov.in/w/section-156-88
standard_deduction = 75000
rebate_limit = 1200000
cess_rate = 0.04
professional_tax = 2400
epf_rate = 0.12
epf_wage_ceiling = 15000
gratuity_rate = 0.0481
# [lower bound, rate] per slab of annual taxable income; the last slab has no upper bound
slabs = [[0, 0.0], [400000, 0.05], [800000, 0.10], [1200000, 0.15], [1600000, 0.20], [2000000, 0.25], [2400000, 0.30]]
"""
DEFAULTS = tomllib.loads(DEFAULT_RULES)
DEFAULT_UNTIL = date(2027, 3, 31)  # the last day of the tax year these rules are for
RULES_RELATIVE_PATH = Path("pay") / "india_rules.toml"
ABROAD = tomllib.loads((Path(__file__).parent / "net_pay_rules.toml").read_text(encoding="utf-8"))
COUNTRIES = ("india", *ABROAD)


def load_rules(home, country="india"):
    """A country's rules, with the keys of the workspace's pay/<country>_rules.toml laid over them when it exists."""
    rules = DEFAULTS if country == "india" else ABROAD.get(country)
    if rules is None:
        raise UsageError(f"I can't work out net pay for {country or 'a country nobody named'}: {', '.join(COUNTRIES)}")
    path = home and home / "pay" / f"{country}_rules.toml"
    if path and path.exists():
        with path.open("rb") as file:
            return {**rules, **tomllib.load(file)}, str(path)
    return rules, "default"


def slab_tax(taxable, slabs):
    """Tax on `taxable` under slabs given as [lower bound, rate] pairs, the last one open-ended."""
    tax = 0.0
    for index, (lower, rate) in enumerate(slabs):
        upper = slabs[index + 1][0] if index + 1 < len(slabs) else taxable
        tax += max(0, min(taxable, upper) - lower) * rate
    return tax


def step(table, value):
    """What a table of [above, amount] pairs gives for `value`."""
    return [amount for above, amount in table if value > above][-1]


def provident_fund(basic, mode, rules):
    """Yearly PF: 12% of basic, or 12% of the monthly wage ceiling when capped."""
    if mode == "full":
        return basic * rules["epf_rate"]
    monthly_wage = min(basic / 12, rules["epf_wage_ceiling"])
    return monthly_wage * rules["epf_rate"] * 12


def write_default_rules(home):
    path = home / RULES_RELATIVE_PATH
    if path.exists():
        return {"path": str(path), "written": False}
    path.write_text(DEFAULT_RULES)
    return {"path": str(path), "written": True}


def take_home(home, country, terms):
    """{in_hand_monthly, net_year, tax, contributions, steady_cash, assumes, source, year}; refuses a country whose rules nobody checked."""
    rules, rules_source = load_rules(home, country)
    if country == "india":
        return india(terms, rules, rules_source)
    gross = terms["fixed"] + terms.get("variable", 0) * terms.get("payout", 0.8)
    status = "married" if terms.get("status") == "married" else "single"
    tax, contributions, more = PAID[country](gross, rules, status, (terms.get("state") or "").strip().lower().replace(" ", "_"))
    net = gross - tax - contributions
    return {**{name: round(value, 2) for name, value in {"steady_cash": gross, "tax": tax, "contributions": contributions, "net_year": net, "in_hand_monthly": net / 12}.items()},
            "status": status, "year": rules["year"], "assumes": [*rules["assumes"], *more.get("assumes", [])], "source": [*rules["source"], *more.get("source", [])], "rules_source": rules_source}


def india(terms, rules, rules_source):
    """The new regime, from a CTC that includes the employer's PF and gratuity."""
    fixed, epf_mode = terms["fixed"], terms.get("epf") or "full"
    basic = fixed * terms.get("basic_pct", 0.4)
    epf = provident_fund(basic, epf_mode, rules)
    gratuity = basic * rules["gratuity_rate"]
    cash_fixed = fixed - epf - gratuity
    variable_expected = terms.get("variable", 0) * terms.get("payout", 0.8)
    steady_cash = cash_fixed + variable_expected
    taxable = max(0, steady_cash - rules["standard_deduction"])
    tax_before_cess = min(slab_tax(taxable, rules["slabs"]), max(0, taxable - rules["rebate_limit"]))  # just above the limit, never more tax than what is above it
    tax = tax_before_cess * (1 + rules["cess_rate"])
    in_hand_monthly = (steady_cash - epf - tax - rules["professional_tax"]) / 12
    figures = {
        "basic": basic,
        "epf": epf,
        "gratuity": gratuity,
        "cash_fixed": cash_fixed,
        "variable_expected": variable_expected,
        "steady_cash": steady_cash,
        "taxable": taxable,
        "tax_before_cess": tax_before_cess,
        "tax": tax,
        "professional_tax": rules["professional_tax"],
        "in_hand_monthly": in_hand_monthly,
    }
    return {**{name: round(value, 2) for name, value in figures.items()}, "assumes": ["the new tax regime", "PF and gratuity are inside the fixed pay"], "rules_source": rules_source}


def uk(gross, rules, status, state):
    allowance = max(0, rules["allowance"] - max(0, gross - rules["allowance_shrinks_from"]) / 2)
    return slab_tax(max(0, gross - allowance), rules["slabs"]), slab_tax(gross, rules["insurance_slabs"]), {}


def usa(gross, rules, status, state):
    if state not in rules["states"]:
        raise UsageError(f"which state? I know the taxes of {', '.join(name.replace('_', ' ').title() for name in rules['states'])}")
    places = [rules["states"][state]]
    if "inside" in places[0]:  # a city with a tax of its own, on top of its state's
        places.append(rules["states"][places[0]["inside"]])
    tax = slab_tax(max(0, gross - rules["standard_deduction"][status]), rules["slabs"][status])
    paid_in = min(gross, rules["social_security_ceiling"]) * rules["social_security_rate"] + gross * rules["medicare_rate"] + max(0, gross - rules["medicare_extra_from"][status]) * rules["medicare_extra_rate"]
    for place in places:
        if "slabs" in place:
            taxable = max(0, gross - place["deduction"][status])
            if taxable > place.get("known_up_to", taxable):
                raise UsageError(f"that is above the pay I know the taxes of {state.replace('_', ' ').title()} for")
            tax += max(0, slab_tax(taxable, place["slabs"][status]) - place.get("credit", {}).get(status, 0))
        paid_in += sum(min(gross, part.get("ceiling", gross)) * part["rate"] * part.get("share", 1) for part in place.get("contributions", []))
    assumes = [line for place in places for line in place.get("assumes", [])]
    if status == "married":
        assumes.append("one income, taxed together with your husband or wife")
    return tax, paid_in, {"source": [url for place in places for url in place["source"]], "assumes": assumes}


def singapore(gross, rules, status, state):
    return slab_tax(max(0, gross - min(gross, rules["earned_income_relief"])), rules["slabs"]), 0, {}


def malaysia(gross, rules, status, state):
    fund, insurance = gross * rules["fund_rate"], min(gross, rules["insurance_ceiling"]) * rules["insurance_rate"]
    relief = rules["self_relief"] + min(fund, rules["fund_relief"]) + min(insurance, rules["insurance_relief"])
    return slab_tax(max(0, gross - relief), rules["slabs"]), fund + insurance, {}


def uae(gross, rules, status, state):
    return 0, 0, {}


def germany(gross, rules, status, state):
    """Wage tax and solidarity surcharge as the finance ministry's programme for employers works them out, for a year's pay."""
    pension_pay, health_pay = min(gross, rules["pension_ceiling"]), min(gross, rules["health_ceiling"])
    extra_and_care = rules["health_extra_rate"] / 2 + rules["care_rate"]
    pension, unemployment = pension_pay * rules["pension_rate"], pension_pay * rules["unemployment_rate"]
    deductible_health = health_pay * (rules["health_rate_for_tax"] + extra_and_care)
    paid_in = pension + unemployment + health_pay * (rules["health_rate"] + extra_and_care)
    allowed = math.ceil(round(pension + max(deductible_health, min(unemployment + deductible_health, rules["other_insurance_most"])), 2))
    people = 2 if status == "married" else 1  # married: half the income taxed, twice
    half = math.floor(max(0, gross - rules["flat_deductions"] - allowed) / people)
    tax = german_tariff(half, rules) * people
    above_free = tax - rules["surcharge_free"] * people
    surcharge = min(tax * rules["surcharge_rate"], above_free * rules["surcharge_phase_in"]) if above_free > 0 else 0
    together = ["one income in the marriage (tax class III)"] if people == 2 else []
    return tax + surcharge, paid_in, {"assumes": together}


def german_tariff(income, rules):
    """Section 32a of the income tax law: a * y * y + b * y + c in each zone, y counted in 10,000s from where the zone starts."""
    start, a, b, c = [zone for zone in rules["zones"] if income >= zone[0]][-1]
    y = (income - start) / 10000
    return math.floor(round((a * y + b) * y + c, 4))


def switzerland(gross, rules, status, state):
    if state not in rules["cantons"]:
        raise UsageError(f"which canton? I know the taxes of {', '.join(name.title() for name in sorted(set(rules['cantons'].values())))}")
    column = 2 if status == "married" else 1
    rows = [line.split() for line in (Path(__file__).parent / rules["table"]).read_text(encoding="utf-8").splitlines() if not line.startswith("#")]
    percent = [float(row[column]) for row in rows if math.floor(gross / 12) >= int(row[0])][-1]
    paid_in = gross * (rules["old_age_rate"] + rules["pension_fund_rate"]) + min(gross, rules["insured_ceiling"]) * (rules["unemployment_rate"] + rules["accident_rate"])
    return gross * percent / 100, paid_in, {"assumes": ["your husband or wife earns nothing"] if status == "married" else []}


def japan(gross, rules, status, state):
    """Income tax with the reconstruction tax, and the resident tax. A husband or wife counts as one without an income."""
    month = gross / 12
    grade = [standard for start, standard in rules["grades"] if month >= start][-1]
    pension_grade = min(max(grade, rules["pension_grades"][0]), rules["pension_grades"][1])
    paid_in = 12 * (grade * (rules["health_rate"] + rules["child_rate"]) / 2 + pension_grade * rules["pension_rate"] / 2) + gross * rules["unemployment_rate"]
    income, married = japan_income(gross, rules), status == "married"
    relief = step(rules["basic_relief"], income) + (step(rules["spouse_relief"], income) if married else 0)
    resident_relief = step(rules["resident_basic_relief"], income) + (step(rules["resident_spouse_relief"], income) if married else 0)
    income_tax = slab_tax(max(0, income - paid_in - relief) // 1000 * 1000, rules["slabs"]) * (1 + rules["reconstruction_rate"])
    gap = rules["relief_gap"] * (2 if married and step(rules["spouse_relief"], income) else 1)
    resident_tax = japan_resident_tax(max(0, income - paid_in - resident_relief) // 1000 * 1000, gap, rules)
    return income_tax + resident_tax, paid_in, {"assumes": ["your husband or wife earns nothing"] if married else []}


def japan_income(gross, rules):
    """Pay less the deduction every employee gets. Under 6.6 million the official table goes in steps of 4,000."""
    counted = gross // 4000 * 4000 if gross < 6600000 else gross
    start, rate, amount = [row for row in rules["employment_deduction"] if counted > row[0]][-1]
    return max(0, counted - (counted * rate + amount))


def japan_resident_tax(taxable, gap, rules):
    """10% and the flat part, less a small credit for reliefs that are lower here than in the income tax (`gap` is the difference)."""
    left = min(gap, taxable) if taxable <= 2000000 else max(gap - (taxable - 2000000), rules["relief_gap"])
    return max(0, taxable * rules["resident_rate"] - left * 0.05) + rules["resident_flat"]


PAID = {"uk": uk, "usa": usa, "singapore": singapore, "malaysia": malaysia, "uae": uae, "germany": germany, "switzerland": switzerland, "japan": japan}
