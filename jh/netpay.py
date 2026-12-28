"""What a salary leaves in hand in a year and a month, after income tax and what an employee must pay in. Pay is given for a year:
{fixed, variable, payout, ...}; the variable counts at the share that is expected. A bonus paid once is left out: it isn't every month."""

import tomllib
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
    tax, contributions, more = {"uk": uk, "usa": usa, "singapore": singapore, "uae": uae}[country](gross, rules, status, (terms.get("state") or "").strip().lower())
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
    own = rules["states"][state]
    tax = slab_tax(max(0, gross - rules["standard_deduction"][status]), rules["slabs"][status])
    paid_in = min(gross, rules["social_security_ceiling"]) * rules["social_security_rate"] + gross * rules["medicare_rate"] + max(0, gross - rules["medicare_extra_from"][status]) * rules["medicare_extra_rate"]
    paid_in += sum(min(gross, part.get("ceiling", gross)) * part["rate"] * part.get("share", 1) for part in own.get("contributions", []))
    together = ["one income, taxed together with your husband or wife"] if status == "married" else []
    return tax, paid_in, {"source": own["source"], "assumes": together}


def singapore(gross, rules, status, state):
    return slab_tax(max(0, gross - min(gross, rules["earned_income_relief"])), rules["slabs"]), 0, {}


def uae(gross, rules, status, state):
    return 0, 0, {}
