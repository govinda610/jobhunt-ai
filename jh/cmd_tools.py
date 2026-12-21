"""Tools: India CTC to in-hand pay (`jh comp`), draft claim checks (`jh claims`), PDF checks (`jh pdfcheck`)."""

import re
import subprocess
import sys
import tomllib
from itertools import pairwise
from pathlib import Path

from jh.shared import UsageError, emit, home_from, require_workspace

# Rates and limits for India's new tax regime. Keep them current: they change with the Finance Act.
DEFAULT_RULES = """\
# VERIFY against the current Finance Act every April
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


def load_rules(home):
    """The default rules, with the keys of the workspace's pay/india_rules.toml laid over them when it exists."""
    if home is not None and (home / RULES_RELATIVE_PATH).exists():
        path = home / RULES_RELATIVE_PATH
        with path.open("rb") as file:
            return {**DEFAULTS, **tomllib.load(file)}, str(path)
    return DEFAULTS, "default"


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


def workspace_or_none(args):
    try:
        return home_from(args)
    except UsageError:
        return None


def write_default_rules(home):
    path = home / RULES_RELATIVE_PATH
    if path.exists():
        return {"path": str(path), "written": False}
    path.write_text(DEFAULT_RULES)
    return {"path": str(path), "written": True}


def cmd_comp(args):
    home = workspace_or_none(args)
    rules, rules_source = load_rules(home)
    if args.show_rules:
        return {"rules": rules, "rules_source": rules_source}
    if args.write_rules:
        return write_default_rules(require_workspace(args))
    if args.country != "india":
        raise UsageError(f"net pay not computed for {args.country} yet")
    if args.fixed is None:
        raise UsageError("--fixed is required (annual fixed pay in INR)")
    if args.esop_years < 1:
        raise UsageError("--esop-years must be at least 1")
    return net_pay(args, rules, rules_source)


def net_pay(args, rules, rules_source):
    basic = args.fixed * args.basic_pct
    epf = provident_fund(basic, args.epf, rules)
    gratuity = basic * rules["gratuity_rate"]
    cash_fixed = args.fixed - epf - gratuity
    variable_expected = args.variable * args.payout
    steady_cash = cash_fixed + variable_expected
    taxable = max(0, steady_cash - rules["standard_deduction"])
    tax_before_cess = 0 if taxable <= rules["rebate_limit"] else slab_tax(taxable, rules["slabs"])
    tax = tax_before_cess * (1 + rules["cess_rate"])
    in_hand_monthly = (steady_cash - epf - tax - rules["professional_tax"]) / 12
    figures = {
        "basic": basic,
        "epf": epf,
        "gratuity": gratuity,
        "cash_fixed": cash_fixed,
        "variable_expected": variable_expected,
        "year1_cash": steady_cash + args.joining_bonus + args.retention,
        "steady_cash": steady_cash,
        "esop_annual": args.esop_value * args.esop_discount / args.esop_years,
        "taxable": taxable,
        "tax_before_cess": tax_before_cess,
        "tax": tax,
        "professional_tax": rules["professional_tax"],
        "in_hand_monthly": in_hand_monthly,
    }
    return {**{name: round(value, 2) for name, value in figures.items()}, "rules_source": rules_source}


NUMBER = r"\d+(?:,\d{3})*(?:\.\d+)?"
LETTER_UNITS = r"[kKMB]"
WORD_UNITS = r"(?i:lpa|lakhs?|crores?|years?|months?|bps|x)"
CLAIM_PATTERN = re.compile(
    rf"[$₹€£]\s?{NUMBER}(?:\s?(?:{LETTER_UNITS}|{WORD_UNITS})\b)?"  # currency first: $9M, ₹18 LPA
    rf"|{NUMBER}(?:%|\s?(?:{LETTER_UNITS}|{WORD_UNITS})\b)"  # number then unit: 40%, 5 years
    r"|\b(?:199\d|20[0-3]\d)\b"  # four-digit years 1990-2039
)


def normalise(text):
    """Lowercase, no thousands commas, one space for any run of whitespace (spaces still separate numbers: removing
    them made "Gemma-4 12B" read as 412B)."""
    return re.sub(r"\s+", " ", text.lower().replace(",", ""))


def is_supported(claim, source_text):
    """The claim appears in the source as its own figure, not as the tail or head of a longer number. A space
    between a number and its unit or symbol does not matter ("40 %" supports "40%"); one between digits does."""
    chars = normalise(claim).replace(" ", "")
    body = "".join(re.escape(char) + ("" if char.isdigit() and following.isdigit() else " ?")
                   for char, following in pairwise(chars)) + re.escape(chars[-1])
    return re.search(rf"(?<![\d.]){body}(?!\d)", source_text) is not None


def find_claims(draft_text):
    """(claim, line number) for every figure with a unit or currency symbol, and every year, in the draft."""
    found = []
    for line_number, line in enumerate(draft_text.splitlines(), start=1):
        found += [(match.group(), line_number) for match in CLAIM_PATTERN.finditer(line)]
    return found


def default_sources(home):
    profile = home / "profile"
    optional = [profile / "answers.toml", profile / "stories.md"]
    return [profile / "master_cv.md", *(path for path in optional if path.exists())]


def read_existing(path):
    if not path.exists():
        raise UsageError(f"file not found: {path}")
    return path.read_text()


def print_and_exit(result, as_json, code):
    """For a result that is also a failure: cli.main prints only what a handler returns, so print here."""
    emit(result, as_json)
    sys.exit(code)


def cmd_claims(args):
    sources = [Path(path) for path in args.source] if args.source else default_sources(require_workspace(args))
    source_text = normalise("\n".join(read_existing(path) for path in sources))
    claims = find_claims(read_existing(Path(args.file)))
    unsupported = [{"claim": claim, "line": line} for claim, line in claims if not is_supported(claim, source_text)]
    result = {"checked": len(claims), "unsupported": unsupported}
    if unsupported:
        print_and_exit(result, args.json, code=2)
    return result


MIN_TEXT_CHARS = 300
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"\+?\d(?:[\s().-]?\d){9,}")  # ten or more digits, optionally spaced or punctuated


def run_pdf_tool(name, *args):
    try:
        completed = subprocess.run([name, *args], capture_output=True, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        raise UsageError(f"{name} not found on PATH (install poppler)")
    if completed.returncode != 0:
        raise UsageError(f"{name} could not read the PDF: {completed.stderr.strip()}")
    return completed.stdout


def cmd_pdfcheck(args):
    pdf = Path(args.pdf)
    if not pdf.exists():
        raise UsageError(f"file not found: {pdf}")
    info = run_pdf_tool("pdfinfo", str(pdf))
    pages = int(re.search(r"^Pages:\s+(\d+)", info, re.MULTILINE).group(1))
    text = run_pdf_tool("pdftotext", "-layout", str(pdf), "-")
    chars = len("".join(text.split()))
    replacements = text.count("�")
    checks = {
        "enough_text": chars >= MIN_TEXT_CHARS,
        "pages_within_max": pages <= args.max_pages,
        "has_email": EMAIL.search(text) is not None,
        "has_phone": PHONE.search(text) is not None,
        "readable_text": replacements / max(chars, 1) < 0.01,
    }
    result = {"pages": pages, "chars": chars, "checks": checks}
    if not all(checks.values()):
        print_and_exit(result, args.json, code=2)
    return result


def register(commands, common):
    comp = commands.add_parser("comp", parents=[common], help="India CTC to in-hand pay")
    comp.add_argument("--fixed", type=float, help="annual fixed pay in INR, including employer PF and gratuity")
    comp.add_argument("--variable", type=float, default=0, help="target variable pay in INR")
    comp.add_argument("--payout", type=float, default=0.8, help="expected payout fraction of variable, 0-1")
    comp.add_argument("--joining-bonus", type=float, default=0)
    comp.add_argument("--retention", type=float, default=0)
    comp.add_argument("--esop-value", type=float, default=0)
    comp.add_argument("--esop-years", type=int, default=4)
    comp.add_argument("--esop-discount", type=float, default=0.5)
    comp.add_argument("--basic-pct", type=float, default=0.4, help="basic as a fraction of fixed")
    comp.add_argument("--epf", choices=["capped", "full"], default="full")
    comp.add_argument("--country", default="india")
    comp.add_argument("--show-rules", action="store_true", help="print the tax rules in use")
    comp.add_argument("--write-rules", action="store_true", help="write the default rules to pay/india_rules.toml")
    comp.set_defaults(handler=cmd_comp)

    claims = commands.add_parser("claims", parents=[common], help="check a draft's figures against the master CV")
    claims.add_argument("file", help="the draft to check")
    claims.add_argument("--source", action="append", metavar="PATH", help="a source to check against (repeatable)")
    claims.set_defaults(handler=cmd_claims)

    pdfcheck = commands.add_parser("pdfcheck", parents=[common], help="check a rendered PDF resume")
    pdfcheck.add_argument("pdf")
    pdfcheck.add_argument("--max-pages", type=int, default=2)
    pdfcheck.set_defaults(handler=cmd_pdfcheck)
