"""`jh company`, `jh add`, `jh list`, `jh show`, `jh mark`, `jh label` and `jh app`: companies, jobs, applications."""

from datetime import timedelta
from pathlib import Path

from jh import act, vetting, wsparse
from jh.add_link import add_link, job_link
from jh import jobs_store as store
from jh import prefs as preferences
from jh.shared import UsageError, open_db, require_workspace
from jh.timeutil import iso, utc_now

COMPANY_FLAGS = ("tier", "ats", "slug", "careers_url", "employer_type", "notes")
COMPANY_SETTABLE = ("tier", "ats", "slug", "careers_url", "employer_type", "status", "cooldown_until", "card_path",
                    "notes", "culture", "outlook", "intel_note")
JUDGED_0_TO_5 = ("culture", "outlook")
INTEL_FIELDS = ("culture", "outlook", "intel_note")
JOB_FIELDS = ("location", "country", "remote", "comp_text", "exp_text", "posted_at")
APPLICATION_SETTABLE = ("channel", "resume_variant", "archive_path", "assessment_due", "offer_expires",
                        "next_action_at")
APPLICATION_DATES = ("assessment_due", "offer_expires", "next_action_at")
LABELS = {"+1": 1, "-1": -1, "0": 0}
FOLLOW_UP_DAYS = 3


def chosen(args, names):
    """The flags the user actually passed, keyed by column name (0 counts as passed)."""
    return {name: getattr(args, name) for name in names if getattr(args, name) is not None}


def parse_pairs(pairs, settable):
    """KEY=VALUE arguments as a dict. An empty value clears the field."""
    changes = {}
    for pair in pairs:
        key, separator, value = pair.partition("=")
        if not separator:
            raise UsageError(f"expected KEY=VALUE, got {pair!r}")
        if key not in settable:
            raise UsageError(f"cannot set {key!r}; settable keys: {', '.join(settable)}")
        changes[key] = value or None
    return changes


def parse_dates(changes, columns):
    for column in columns:
        if changes.get(column):
            changes[column] = store.parse_stamp(changes[column])
    return changes


def read_description(path):
    try:
        return Path(path).read_text()
    except OSError as error:
        raise UsageError(f"cannot read description: {error}") from error


def company_add(args):
    with open_db(require_workspace(args)) as conn:
        created = store.find_company(conn, args.name) is None
        company_id = store.upsert_company(conn, args.name)
        store.update_row(conn, "companies", company_id, {**chosen(args, COMPANY_FLAGS), "updated_at": iso(utc_now())})
    return {"id": company_id, "name": args.name, "created": created}


def company_list(args):
    where, params = store.where_clause({"tier = ?": args.tier})
    with open_db(require_workspace(args)) as conn:
        rows = conn.execute(
            f"SELECT id, name, tier, ats, status, cooldown_until FROM companies WHERE {where} ORDER BY name",
            params,
        ).fetchall()
    return {"companies": [dict(row) for row in rows]}


def company_show(args):
    with open_db(require_workspace(args)) as conn:
        company = store.get_company(conn, args.name)
        company_id = company["id"]
        jobs = conn.execute("SELECT COUNT(*) FROM jobs WHERE company_id = ?", (company_id,)).fetchone()[0]
        contacts = conn.execute("SELECT COUNT(*) FROM contacts WHERE company_id = ?", (company_id,)).fetchone()[0]
        applications = conn.execute(
            "SELECT COUNT(*) FROM applications JOIN jobs ON jobs.id = applications.job_id WHERE jobs.company_id = ?",
            (company_id,),
        ).fetchone()[0]
        parent = conn.execute("SELECT name FROM companies WHERE id = ?", (company["parent_id"],)).fetchone()
        children = [row["name"] for row in conn.execute(
            "SELECT name FROM companies WHERE parent_id = ? ORDER BY name", (company_id,)).fetchall()]
    return {**dict(company), "parent": None if parent is None else parent["name"], "children": children,
            "jobs": jobs, "contacts": contacts, "applications": applications}


def company_set(args):
    changes = parse_pairs(args.pairs, COMPANY_SETTABLE)
    if "tier" in changes and changes["tier"] not in store.TIERS:
        raise UsageError(f"tier must be one of {', '.join(store.TIERS)}")
    parse_dates(changes, ("cooldown_until",))
    now = utc_now()
    stamps = {"updated_at": iso(now)}
    stamps.update(check_judgments(changes, now))
    home = require_workspace(args)
    search, groups = vetting.scoring_inputs(home)
    with open_db(home) as conn:
        company = store.get_company(conn, args.name)
        store.update_row(conn, "companies", company["id"], {**changes, **stamps})
        for row in conn.execute("SELECT id FROM jobs WHERE company_id = ?", (company["id"],)).fetchall():
            vetting.score_job(conn, row["id"], search, now, groups)  # a company's facts are part of its jobs' scores
    return {"id": company["id"], "updated": sorted(changes)}


def check_judgments(changes, now):
    """Type-check the rating and the agent's 0-5 judgments; return the time stamps they set."""
    stamps = {}
    for key in JUDGED_0_TO_5:
        if changes.get(key) is not None:
            if changes[key] not in tuple("012345"):
                raise UsageError(f"{key} is a whole number from 0 to 5, got {changes[key]!r}")
            changes[key] = int(changes[key])
    if any(key in changes for key in INTEL_FIELDS):
        stamps["intel_at"] = iso(now)
    return stamps


def company_rating(args):
    """List a company's ratings by source; or add one the agent read itself; or mark a source as describing another
    company (--wrong REASON) or not (--right). The company's jobs are rescored after any change."""
    home = require_workspace(args)
    now = utc_now()
    search, groups = vetting.scoring_inputs(home)
    with open_db(home) as conn:
        company = store.get_company(conn, args.name)
        if args.source:
            change_rating(conn, company["id"], args, now)
            vetting.refresh_company_rating(conn, company["id"], search, now)
            for row in conn.execute("SELECT id FROM jobs WHERE company_id = ?", (company["id"],)).fetchall():
                vetting.score_job(conn, row["id"], search, now, groups)
        company = store.get_company(conn, args.name)
        rows = conn.execute("SELECT source, rating, reviews, about, url, wrong, note, fetched_at FROM company_ratings "
                            "WHERE company_id = ? ORDER BY source", (company["id"],)).fetchall()
    return {"company": company["name"], "rating": company["rating"], "reviews": company["rating_reviews"],
            "sources": [dict(row) for row in rows]}


def change_rating(conn, company_id, args, now):
    exists = conn.execute("SELECT 1 FROM company_ratings WHERE company_id = ? AND source = ?",
                          (company_id, args.source)).fetchone()
    if args.rating is not None:
        if not 0 <= args.rating <= 5 or args.reviews is None or args.reviews < 1:
            raise UsageError("give --rating 0-5 and --reviews N (at least 1)")
        vetting.save_rating(conn, company_id, {"source": args.source, "rating": args.rating, "reviews": args.reviews,
                                               "about": args.about, "url": args.url}, now)
    elif not exists:
        raise LookupError(f"no {args.source} rating for this company; add one with --rating and --reviews")
    if args.wrong is not None or args.right:
        conn.execute("UPDATE company_ratings SET wrong = ?, note = ? WHERE company_id = ? AND source = ?",
                     (0 if args.right else 1, args.wrong, company_id, args.source))


def company_link(args):
    with open_db(require_workspace(args)) as conn:
        child = store.get_company(conn, args.child)
        parent_id = store.upsert_company(conn, args.parent)
        if store.makes_cycle(conn, child["id"], parent_id):
            raise UsageError(f"linking {args.child} under {args.parent} would make a cycle")
        store.update_row(conn, "companies", child["id"], {"parent_id": parent_id, "updated_at": iso(utc_now())})
        parent = store.get_row(conn, "companies", parent_id, "company")
    return {"id": child["id"], "name": child["name"], "parent": parent["name"]}


def company_unlink(args):
    with open_db(require_workspace(args)) as conn:
        child = store.get_company(conn, args.child)
        store.update_row(conn, "companies", child["id"], {"parent_id": None, "updated_at": iso(utc_now())})
    return {"id": child["id"], "name": child["name"], "parent": None}


def company_group(args):
    with open_db(require_workspace(args)) as conn:
        company = store.get_company(conn, args.name)
        root, members = store.group_of(conn, company["id"])
    return {"root": root["name"], "members": [{"id": row["id"], "name": row["name"]} for row in members]}


def company_suggest_groups(args):
    with open_db(require_workspace(args)) as conn:
        pairs = store.suggested_groups(conn)
    return {"pairs": pairs[:args.limit]}


def job_add(args):
    fields = parse_dates(chosen(args, JOB_FIELDS), ("posted_at",))
    if args.description_file:
        fields["description"] = read_description(args.description_file)
        fields.setdefault("exp_text", wsparse.years_asked(fields["description"]))
    home = require_workspace(args)
    if not args.title and job_link(args.url):  # only a link: a job that isn't here yet is read from its page
        found = add_link(home, args.url, utc_now(), source=args.source)
        if found["created"] or not (fields or args.source):
            return found
    with open_db(home) as conn:
        job_id, created = store.upsert_job(conn, args.url, title=args.title, company=args.company,
                                           source=args.source, **fields)
    return {"id": job_id, "created": created}


def job_list(args):
    if args.ready or args.todo:
        return vetted_list(args)
    where, params = store.where_clause({
        "j.status = ?": args.status,
        "j.fit >= ?": args.min_fit,
        "c.name = ?": args.company,
        "j.freshness = ?": args.freshness,
    })
    with open_db(require_workspace(args)) as conn:
        rows = conn.execute(
            f"""SELECT j.id, j.title, c.name AS company, j.location, j.fit, j.ghost, j.freshness, j.status,
                       j.canonical_url AS url
                FROM jobs j LEFT JOIN companies c ON c.id = j.company_id
                WHERE {where}
                ORDER BY j.fit IS NULL, j.fit DESC, j.first_seen DESC, j.id DESC
                LIMIT ?""",
            [*params, args.limit],
        ).fetchall()
    return {"jobs": [dict(row) for row in rows]}


def vetted_list(args):
    """--ready: jobs with nothing missing, best fit first: the only jobs to suggest. --todo: vetted jobs that wait only
    for the agent's judgment, at the fit bar (or --min-fit) or above."""
    home = require_workspace(args)
    now = utc_now()
    vetting.rescore_if_changed(home, now)
    jobs = vetting.jobs_with_gaps(home, now)
    if args.ready:
        chosen = [job for job in jobs if not job["missing"]]
        floor = args.min_fit if args.min_fit is not None else 0
    else:
        chosen = [job for job in jobs if vetting.only_judgment_missing(job)]
        floor = args.min_fit if args.min_fit is not None else preferences.load(home)["search"]["fit_bar"]
    chosen = sorted((job for job in chosen if job["fit"] >= floor), key=lambda job: (-job["fit"], job["id"]))
    return {"jobs": [vetting.summary(job) for job in chosen[:args.limit]]}


def job_show(args):
    home = require_workspace(args)
    now = utc_now()
    vetting.rescore_if_changed(home, now)
    gaps = vetting.jobs_with_gaps(home, now, job_id=args.id)
    with open_db(home) as conn:
        job = store.get_row(conn, "jobs", args.id, "job")
        company = conn.execute("SELECT name FROM companies WHERE id = ?", (job["company_id"],)).fetchone()
        application = conn.execute("SELECT * FROM applications WHERE job_id = ?", (job["id"],)).fetchone()
    return {
        **dict(job),
        "company": None if company is None else company["name"],
        "application": None if application is None else dict(application),
        "missing": gaps[0]["missing"],
        "ready": not gaps[0]["missing"],
    }


def job_mark(args):
    with open_db(require_workspace(args)) as conn:
        job = store.get_row(conn, "jobs", args.id, "job")
        store.update_row(conn, "jobs", job["id"], {"status": args.status})
        act.log_event(conn, "job_status", target=f"job:{job['id']}", summary=f"{job['status']} -> {args.status}")
    return {"id": job["id"], "status": args.status}


def job_label(args):
    label = LABELS[args.label]
    with open_db(require_workspace(args)) as conn:
        job = store.get_row(conn, "jobs", args.id, "job")
        store.update_row(conn, "jobs", job["id"], {"label": label})
        act.log_event(conn, "job_label", target=f"job:{job['id']}", summary=f"label {args.label}")
    return {"id": job["id"], "label": label}


def app_new(args):
    with open_db(require_workspace(args)) as conn:
        job = store.get_row(conn, "jobs", args.job_id, "job")
        existing = conn.execute("SELECT * FROM applications WHERE job_id = ?", (job["id"],)).fetchone()
        if existing is not None:
            return {"id": existing["id"], "job_id": job["id"], "stage": existing["stage"], "created": False}
        now = iso(utc_now())
        cursor = conn.execute(
            "INSERT INTO applications (job_id, channel, resume_variant, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (job["id"], args.channel, args.variant, now, now),
        )
        store.update_row(conn, "jobs", job["id"], {"status": "applying"})
    return {"id": cursor.lastrowid, "job_id": job["id"], "stage": "preparing", "created": True}


def app_stage(args):
    now = utc_now()
    with open_db(require_workspace(args)) as conn:
        application = store.get_row(conn, "applications", args.id, "application")
        job = store.get_row(conn, "jobs", application["job_id"], "job")
        changes = {"stage": args.stage, "updated_at": iso(now)}
        if args.stage == "applied":
            changes["next_action_at"] = iso(now + timedelta(days=FOLLOW_UP_DAYS))
            store.update_row(conn, "jobs", job["id"], {"status": "applied"})
        store.update_row(conn, "applications", application["id"], changes)
        summary = f"{application['stage']} -> {args.stage}" + (f": {args.note}" if args.note else "")
        act.log_event(conn, "app_stage", target=f"app:{application['id']}", summary=summary)
    return {"id": application["id"], "stage": args.stage}


def app_list(args):
    where, params = store.where_clause({"a.stage = ?": args.stage})
    with open_db(require_workspace(args)) as conn:
        rows = conn.execute(
            f"""SELECT a.id, a.job_id, j.title, a.stage, a.channel, a.next_action_at, a.assessment_due,
                       a.offer_expires
                FROM applications a JOIN jobs j ON j.id = a.job_id
                WHERE {where}
                ORDER BY a.updated_at DESC, a.id DESC""",
            params,
        ).fetchall()
    return {"applications": [dict(row) for row in rows]}


def app_set(args):
    changes = parse_dates(parse_pairs(args.pairs, APPLICATION_SETTABLE), APPLICATION_DATES)
    with open_db(require_workspace(args)) as conn:
        application = store.get_row(conn, "applications", args.id, "application")
        store.update_row(conn, "applications", application["id"], {**changes, "updated_at": iso(utc_now())})
    return {"id": application["id"], "updated": sorted(changes)}


def register(commands, common):
    company = commands.add_parser("company", help="companies").add_subparsers(dest="action", required=True)
    add = company.add_parser("add", parents=[common])
    add.add_argument("name")
    add.add_argument("--tier", choices=store.TIERS)
    add.add_argument("--ats")
    add.add_argument("--slug")
    add.add_argument("--careers-url")
    add.add_argument("--type", dest="employer_type")
    add.add_argument("--notes")
    add.set_defaults(handler=company_add)

    listing = company.add_parser("list", parents=[common])
    listing.add_argument("--tier", choices=store.TIERS)
    listing.set_defaults(handler=company_list)

    show = company.add_parser("show", parents=[common])
    show.add_argument("name")
    show.set_defaults(handler=company_show)

    setter = company.add_parser("set", parents=[common])
    setter.add_argument("name")
    setter.add_argument("pairs", nargs="+", metavar="KEY=VALUE")
    setter.set_defaults(handler=company_set)

    rating = company.add_parser("rating", parents=[common], help="employee ratings by source: list, add, mark wrong")
    rating.add_argument("name")
    rating.add_argument("source", nargs="?", help="ambitionbox, glassdoor, indeed, ... or where you read it")
    rating.add_argument("--rating", type=float, help="out of 5")
    rating.add_argument("--reviews", type=int)
    rating.add_argument("--url")
    rating.add_argument("--about", help="the source's company facts: industry, city, size, site")
    marks = rating.add_mutually_exclusive_group()
    marks.add_argument("--wrong", metavar="REASON", help="this source describes another company: leave it out")
    marks.add_argument("--right", action="store_true", help="undo --wrong")
    rating.set_defaults(handler=company_rating)

    link = company.add_parser("link", parents=[common], help="make CHILD part of PARENT's group")
    link.add_argument("child")
    link.add_argument("parent")
    link.set_defaults(handler=company_link)

    unlink = company.add_parser("unlink", parents=[common], help="remove CHILD's parent")
    unlink.add_argument("child")
    unlink.set_defaults(handler=company_unlink)

    group = company.add_parser("group", parents=[common], help="the group root and every company in it")
    group.add_argument("name")
    group.set_defaults(handler=company_group)

    suggest = company.add_parser("suggest-groups", parents=[common], help="likely parent links; changes nothing")
    suggest.add_argument("--limit", type=int, default=20)
    suggest.set_defaults(handler=company_suggest_groups)

    job_add_parser = commands.add_parser("add", parents=[common], help="add a job by URL; without --title its page is read and scored")
    job_add_parser.add_argument("url")
    job_add_parser.add_argument("--title")
    job_add_parser.add_argument("--company")
    job_add_parser.add_argument("--location")
    job_add_parser.add_argument("--country")
    job_add_parser.add_argument("--remote", type=int, choices=(0, 1))
    job_add_parser.add_argument("--comp-text")
    job_add_parser.add_argument("--exp-text")
    job_add_parser.add_argument("--posted-at")
    job_add_parser.add_argument("--description-file", metavar="PATH")
    job_add_parser.add_argument("--source")
    job_add_parser.set_defaults(handler=job_add)

    listing_jobs = commands.add_parser("list", parents=[common], help="jobs, best fit first")
    listing_jobs.add_argument("--status", choices=store.JOB_STATUSES)
    listing_jobs.add_argument("--min-fit", type=int)
    listing_jobs.add_argument("--company")
    listing_jobs.add_argument("--freshness", choices=store.FRESHNESS)
    listing_jobs.add_argument("--limit", type=int, default=20)
    vetted = listing_jobs.add_mutually_exclusive_group()
    vetted.add_argument("--ready", action="store_true", help="only jobs with nothing missing: the ones to suggest")
    vetted.add_argument("--todo", action="store_true", help="vetted jobs waiting only for the agent's judgment")
    listing_jobs.set_defaults(handler=job_list)

    show_job = commands.add_parser("show", parents=[common], help="one job, with its company and application")
    show_job.add_argument("id", type=int)
    show_job.set_defaults(handler=job_show)

    mark = commands.add_parser("mark", parents=[common], help="set a job's status")
    mark.add_argument("id", type=int)
    mark.add_argument("status", choices=store.JOB_STATUSES)
    mark.set_defaults(handler=job_mark)

    label = commands.add_parser("label", parents=[common], help="label a job +1, -1 or 0")
    label.add_argument("id", type=int)
    label.add_argument("label", choices=tuple(LABELS))
    label.set_defaults(handler=job_label)

    app = commands.add_parser("app", help="applications").add_subparsers(dest="action", required=True)
    new = app.add_parser("new", parents=[common])
    new.add_argument("job_id", type=int)
    new.add_argument("--channel")
    new.add_argument("--variant")
    new.set_defaults(handler=app_new)

    stage = app.add_parser("stage", parents=[common])
    stage.add_argument("id", type=int)
    stage.add_argument("stage", choices=store.STAGES)
    stage.add_argument("--note")
    stage.set_defaults(handler=app_stage)

    listing_apps = app.add_parser("list", parents=[common])
    listing_apps.add_argument("--stage", choices=store.STAGES)
    listing_apps.set_defaults(handler=app_list)

    app_setter = app.add_parser("set", parents=[common])
    app_setter.add_argument("id", type=int)
    app_setter.add_argument("pairs", nargs="+", metavar="KEY=VALUE")
    app_setter.set_defaults(handler=app_set)
