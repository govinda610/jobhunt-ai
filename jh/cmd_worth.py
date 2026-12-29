"""`jh worth`: what a job in another city must pay to leave the person the same savings and the same life."""

from jh import prefs, worth
from jh.shared import UsageError, require_workspace


def show(args):
    home = require_workspace(args)
    settings = prefs.load(home)
    search, living, cities = settings["search"], settings["living"], settings["cities"]
    if args.refresh:
        said = worth.refresh(home, search["comp_currency"])
        return {"ok": not any("error" in one for one in said.values()), **said}
    rows = worth.everywhere(search, living, settings["fx"], cities)
    if not rows:
        raise UsageError("this needs search.comp_floor in INR and living.city, one of: " + ", ".join(name for name, city in cities.items() if city["country"] == "IN"))
    if args.city:
        rows = [row for row in rows if args.city.lower() in row["city"].lower() or args.city.upper() == row["country"]]
        if not rows:
            raise UsageError(f"I have no figures for {args.city}; there are: {', '.join(cities)}")
    rent, other = worth.spending(living, cities)
    said = (living["rent"] or living["owns"]) and living["spend"]
    return {"measured_against": [{"pay": pay, "in": city, "left_after_a_year": round(left)} for left, pay, city in worth.left_over(search, living, cities)],
            "home": living["city"], "rent_month": round(rent), "other_month": round(other),
            "spending_is": "what they said" if said else "typical for their city: ask them (jh prefs set living.rent N or living.owns true, living.spend N, living.people N)", "cities": rows,
            "assumes": ["the least they should take, not what to ask for: `market` is what a machine learning engineer there is paid (median, levels.fyi)",
                        "taxed as a single person", "counts health cover they pay themselves and one flight home a year for each; not the move itself: ask the employer to pay it",
                        "prices from " + worth.COSTS["source"]]}


def register(commands, common):
    parser = commands.add_parser("worth", parents=[common], help="what a job in another city must pay for the same savings and the same life")
    parser.add_argument("city", nargs="?", help="a city, or a country's two letters")
    parser.add_argument("--refresh", "--rates", action="store_true", help="fetch exchange rates, India's inflation and the prices of cities, when they are old")
    parser.set_defaults(handler=show)
