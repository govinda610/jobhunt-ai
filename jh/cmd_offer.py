"""`jh offer`: the terms of each offer and of the present job, side by side (jh/offers.py)."""

from jh import applications, offers
from jh.cmd_app import moment
from jh.cmd_jobs import parse_pairs
from jh.shared import open_db, require_workspace

TERMS = (*offers.NUMBERS, *offers.WORDS)


def offer_set(args):
    home = require_workspace(args)
    with open_db(home) as conn:
        terms = offers.change(conn, args.id, parse_pairs(args.pairs, TERMS), args.source, moment(args.until) if args.until else None, newer=bool(args.mail))
    return {"id": args.id, "terms": terms, **offers.laid_out(home, terms)}


def offer_present(args):
    home = require_workspace(args)
    terms = offers.change_present(home, parse_pairs(args.pairs, TERMS), args.source)
    return {"terms": terms, **offers.laid_out(home, terms)}


def offer_list(args):
    home = require_workspace(args)
    with open_db(home) as conn:
        return offers.overview(conn, home)


def register(commands, common):
    offer = commands.add_parser("offer", help="the terms of each offer and of the present job, side by side").add_subparsers(dest="action", required=True)
    setter = offer.add_parser("set", parents=[common], help=f"write down an offer's terms: {', '.join(TERMS)}")
    setter.add_argument("id", type=int, help="the application")
    setter.add_argument("pairs", nargs="*", metavar="KEY=VALUE")
    setter.add_argument("--until", metavar="DAY", help="the day the offer ends")
    setter.add_argument("--mail", metavar="ID", help="the newer mail that changes what the person wrote")
    setter.set_defaults(handler=offer_set)
    now = offer.add_parser("present", parents=[common], help="what the person earns now, in the same terms")
    now.add_argument("pairs", nargs="+", metavar="KEY=VALUE")
    now.set_defaults(handler=offer_present)
    for parser in (setter, now):
        parser.add_argument("--from", dest="source", choices=applications.SOURCES, default="agent")
    offer.add_parser("list", parents=[common], help="all of them, in the same terms").set_defaults(handler=offer_list)
