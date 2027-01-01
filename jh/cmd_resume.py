"""`jh resume templates | render | check`: the template gallery, rendering content into a template, ATS checks.
`jh print`: any self-contained HTML file to PDF with the same Chrome (invoices, letters)."""

from pathlib import Path

from jh import cdp, db, ground, prefs, resume, synonyms
from jh.cmd_tools import print_and_exit
from jh.shared import UsageError, home_from


def workspace_or_none(args):
    """The workspace when there is one; templates and checks also work without it."""
    try:
        home = home_from(args)
    except UsageError:
        return None
    return home if (home / db.DB_FILENAME).exists() else None


def cmd_templates(args):
    home = workspace_or_none(args)
    return {"templates": [resume.describe(where, folder) for where, folder in resume.template_folders(home)]}


def cmd_render(args):
    home = workspace_or_none(args)
    content = resume.load_content(args.content or resume.SAMPLE_CONTENT)
    folder = resume.find_template(home, args.template or default_template(home))
    if not 0.7 <= args.scale <= 1.0:
        raise UsageError("--scale must be between 0.7 and 1.0")
    result = resume.render(content, folder, args.out, page=args.page, scale=args.scale)
    if args.png:
        result["png"] = resume.write_png(args.out, args.png)
    result["fits"] = result["pages"] == 1
    return result


def default_template(home):
    """The person's usual template ([resume].template), else their only one. Gallery templates are named
    explicitly."""
    chosen = prefs.load(home)["resume"]["template"] if home else ""
    if chosen:
        return chosen
    mine = [folder.name for where, folder in resume.template_folders(home) if where == "mine"]
    if len(mine) == 1:
        return mine[0]
    raise UsageError("name a template with --template (" + (f"yours: {', '.join(mine)}" if mine else
                     "see: jh resume templates") + "), or set [resume].template in profile/preferences.toml")


def cmd_check(args):
    home = workspace_or_none(args)
    content = resume.load_content(args.content) if args.content else None
    keywords = [word.strip() for word in args.keywords.split(",") if word.strip()] if args.keywords else None
    groups = synonyms.load_groups(home) if home else synonyms.DEFAULT_GROUPS
    master = home / "profile" / "master_cv.md" if home else None
    master_text = master.read_text() if master and master.exists() and not args.no_facts else None
    result = resume.check(args.pdf, content=content, keywords=keywords, groups=groups, like=args.like,
                          max_pages=args.max_pages, master_text=master_text, approved=ground.approved_resumes(home) if home else None)
    if not result["ok"]:
        print_and_exit(result, args.json, code=2)
    return result


def cmd_print(args):
    html = Path(args.html)
    if not html.exists():
        raise UsageError(f"file not found: {html}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(cdp.print_pdf(html.read_text(), page_size=args.page))
    return {"pdf": str(args.out), "pages": resume.page_count(args.out)}


def register(commands, common):
    group = commands.add_parser("resume", help="resume templates, rendering and ATS checks")
    actions = group.add_subparsers(dest="action", required=True)

    templates = actions.add_parser("templates", parents=[common], help="list templates: yours first, then the gallery")
    templates.set_defaults(handler=cmd_templates)

    render = actions.add_parser("render", parents=[common], help="render JSON Resume content into a template (PDF)")
    render.add_argument("content", nargs="?", help="JSON Resume file (default: the gallery's sample content)")
    render.add_argument("--template", help="template id (jh resume templates); default: [resume].template, else "
                                           "your only template")
    render.add_argument("--out", required=True, type=Path, help="the PDF to write; the filled source goes beside it")
    render.add_argument("--page", choices=sorted(resume.PAGES), help="page size (default: the template's own)")
    render.add_argument("--scale", type=float, default=1.0, help="shrink the type, 0.7-1.0")
    render.add_argument("--png", help="also write PNG previews: this file for page 1, NAME-2.png for page 2")
    render.set_defaults(handler=cmd_render)

    check = actions.add_parser("check", parents=[common], help="ATS and quality checks of a resume PDF")
    check.add_argument("pdf")
    check.add_argument("--content", help="the JSON Resume it was made from: checks every line made it into the PDF")
    check.add_argument("--keywords", help="the posting's must-have skills, comma-separated")
    check.add_argument("--like", help="a PDF of the original design to compare with")
    check.add_argument("--max-pages", type=int, default=1)
    check.add_argument("--no-facts", action="store_true", help="skip checking figures against profile/master_cv.md")
    check.set_defaults(handler=cmd_check)

    printer = commands.add_parser("print", parents=[common], help="print a self-contained HTML file to PDF with Chrome")
    printer.add_argument("html")
    printer.add_argument("--out", required=True, type=Path)
    printer.add_argument("--page", choices=sorted(resume.PAGES), help="page size (default: the page's CSS @page size)")
    printer.set_defaults(handler=cmd_print)
