"""`jh worth`: what a job in another city must pay to leave the person the same savings and the same life."""

from jh import prefs, worth
from jh.shared import UsageError, require_workspace


def show(args):
    home = require_workspace(args)
    settings = prefs.load(home)
    if args.rates:
        kept = worth.refresh_rates(home, settings["search"]["comp_currency"])
        return {"currency": kept["currency"], "at": kept["at"], "fetched": kept["fetched"], "rates": len(kept["rates"])}
    rows = worth.everywhere(settings["search"], settings["living"], settings["fx"])
    if not rows:
        raise UsageError("this needs search.comp_floor in INR and living.city, one of: " + ", ".join(name for name, city in worth.CITIES.items() if city["country"] == "IN"))
    if args.city:
        rows = [row for row in rows if args.city.lower() in row["city"].lower() or args.city.upper() == row["country"]]
        if not rows:
            raise UsageError(f"I have no figures for {args.city}; there are: {', '.join(worth.CITIES)}")
    rent, other = worth.spending(settings["living"])
    said = settings["living"]["rent"] and settings["living"]["spend"]
    return {"lowest_pay_at_home": settings["search"]["comp_floor"], "home": settings["living"]["city"], "rent_month": round(rent), "other_month": round(other),
            "spending_is": "what they said" if said else "typical for their city: ask them (jh prefs set living.rent N, living.spend N)", "cities": rows,
            "assumes": ["taxed as a single person; a husband or wife without an income there makes it a little less in some countries", "prices from " + worth.COSTS["source"] + ", " + worth.COSTS["checked"]]}


def register(commands, common):
    parser = commands.add_parser("worth", parents=[common], help="what a job in another city must pay for the same savings and the same life")
    parser.add_argument("city", nargs="?", help="a city, or a country's two letters")
    parser.add_argument("--rates", action="store_true", help="fetch this week's exchange rates")
    parser.set_defaults(handler=show)
