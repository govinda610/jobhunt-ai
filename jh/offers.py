"""An offer in terms that can be compared: what is paid in the first year and after it, what reaches the bank each month, the stock
at a careful value, and the days that matter. The terms are JSON in applications.offer; what the person earns now is written the same
way in pay/present.json. The bot fills them in from the mail or the letter; what the person corrects, the bot can't change back
unless a newer mail says so."""

import json
import re

from jh import applications, netpay
from jh import jobs_store as store
from jh.shared import UsageError
from jh.timeutil import iso, utc_now

NUMBERS = ("fixed", "variable", "payout", "joining_bonus", "stock", "stock_years", "stock_discount", "basic_pct", "notice_days", "buyout")
WORDS = ("currency", "country", "state", "status", "epf", "start", "equity_note")
USUAL = {"payout": 0.8, "stock_years": 4, "stock_discount": 0.5}  # said beside the figures, so nobody takes them for the company's words
CURRENCY_OF = {"india": "INR", "usa": "USD", "uk": "GBP", "singapore": "SGD", "malaysia": "MYR", "uae": "AED", "switzerland": "CHF", "germany": "EUR", "japan": "JPY"}
PRESENT = "pay/present.json"
LARGEST = 1e12


def checked(changes):
    """The changes with numbers as numbers; an empty value takes a term away."""
    found = {}
    for key, value in changes.items():
        text = str(value if value is not None else "").strip()
        if key not in (*NUMBERS, *WORDS):
            raise UsageError(f"{key} is not a term of an offer: {', '.join((*NUMBERS, *WORDS))}")
        if text and key in NUMBERS:
            try:
                number = float(text.replace(",", ""))
            except ValueError:
                raise UsageError(f"{key} is a number, in full: 2400000, not 24 lakh") from None
            low, high = {"payout": (0, 2), "stock_discount": (0, 1), "basic_pct": (0, 1), "stock_years": (1, 20)}.get(key, (0, LARGEST))
            if not low <= number <= high:
                raise UsageError(f"{key} is between {low:g} and {high:g}")
            found[key] = number
        elif text and key == "start":
            found[key] = store.parse_stamp(text)[:10]
        else:
            found[key] = text[:200] or None
    if found.get("country"):
        found["country"] = found["country"].lower()
    if found.get("currency"):
        found["currency"] = found["currency"].upper()
    return found


def merged(old, changes, source, newer=False):
    """The terms with the changes laid over them. `newer`: a mail that came later may change what the person wrote."""
    theirs = set(old.get("by_person", []))
    held = sorted(key for key in changes if source != "person" and not newer and key in theirs and changes[key] != old.get(key))
    if held:
        raise UsageError(f"the person set {', '.join(held)}: ask them, or name the newer mail with --mail ID")
    terms = {**old, **changes}
    by_person = theirs | set(changes) if source == "person" else theirs - set(changes)
    return {**{key: value for key, value in terms.items() if value is not None}, "by_person": sorted(by_person), "from": source, "at": iso(utc_now())}


def change(conn, app_id, changes, source="agent", until=None, newer=False):
    """Terms of the offer behind an application. `until`: the day it ends."""
    app = store.get_row(conn, "applications", app_id, "application")
    terms = merged(json.loads(app["offer"] or "{}"), checked(changes), source, newer)
    store.update_row(conn, "applications", app_id, {"offer": json.dumps(terms), "updated_at": iso(utc_now()), **({"offer_expires": until} if until else {})})
    return terms


def present(home):
    """What the person earns now, in the same terms; {} when nobody wrote it down."""
    path = home / PRESENT
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def change_present(home, changes, source="agent"):
    terms = merged(present(home), checked(changes), source)
    path = home / PRESENT
    path.parent.mkdir(exist_ok=True)
    draft = path.with_name(".present.json.new")
    draft.write_text(json.dumps(terms, indent=1), encoding="utf-8")
    draft.replace(path)
    return terms


def told_figures(note):
    """The figures in "24 LPA fixed, 2 LPA variable", for an offer nobody has written out yet."""
    unit = {"lpa": 1e5, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "crore": 1e7, "cr": 1e7}
    found = {}
    for number, word, what in re.findall(r"(\d+(?:\.\d+)?)\s*(lpa|lakhs?|lac|crore|cr)\b[^,;.\d]*?\b(fixed|variable|joining)", note or "", re.IGNORECASE):
        found[{"joining": "joining_bonus"}.get(what.lower(), what.lower())] = float(number) * unit[word.lower()]
    return {**found, "currency": "INR"} if found else {}


def laid_out(home, terms):
    """The same figures for every offer. `why_not` says why there is no monthly figure."""
    terms = {**USUAL, **{key: value for key, value in terms.items() if value is not None}}
    country = terms.get("country") or next((name for name, currency in CURRENCY_OF.items() if currency == terms.get("currency") and currency != "EUR"), None)
    currency = terms.get("currency") or CURRENCY_OF.get(country, "INR")
    if not terms.get("fixed"):
        return {"country": country, "currency": currency, "why_not": "I don't know the fixed pay yet"}
    expected = terms.get("variable", 0) * terms["payout"]
    steady = terms["fixed"] + expected
    figures = {"country": country, "currency": currency, "expected_variable": expected, "steady_year": steady, "first_year": steady + terms.get("joining_bonus", 0),
               "stock_year": terms.get("stock", 0) * terms["stock_discount"] / terms["stock_years"]}
    try:
        return {**figures, "net": netpay.take_home(home, country or "", {**terms, "currency": currency})}
    except UsageError as error:
        return {**figures, "why_not": str(error)}


def overview(conn, home):
    """Every offer that is still open or was accepted, the one that ends first on top, and the present pay beside them."""
    rows = conn.execute("""SELECT a.id, a.stage, a.offer, a.offer_expires, j.title, j.country, c.name AS company, c.id AS company_id FROM applications a JOIN jobs j ON j.id = a.job_id
                           LEFT JOIN companies c ON c.id = j.company_id WHERE a.stage IN ('offer', 'accepted') ORDER BY a.stage = 'accepted', a.offer_expires IS NULL, a.offer_expires""").fetchall()
    offers = []
    for row in rows:
        terms = json.loads(row["offer"] or "{}")
        note = next((item["note"] for item in applications.history(conn, row["id"]) if item["stage"] == "offer" and item["note"]), None)
        if not terms:
            terms = {**told_figures(note), "from": "note"} if told_figures(note) else {}
        offers.append({"id": row["id"], "title": row["title"], "company": row["company"], "companyId": row["company_id"], "stage": row["stage"], "until": row["offer_expires"], "note": note, "terms": terms, **laid_out(home, terms)})
    now = present(home)
    return {"offers": offers, "present": {"terms": now, **laid_out(home, now)} if now else None}
