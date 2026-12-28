"""What a button in the app asks the bot to do, in the words it reads. The person taps; the bot does the work and writes the file or
the request the app then shows. Nothing here sends anything to anyone."""

from jh import jobs_store as store
from jh.shared import UsageError, open_db

ASKS = {
    "company": "The person wants to know more about the company {name} (jh company {id}). Load the company-intel skill and make its card now, or bring it up to date, for the roles they want. "
               "They read it on its page in the app: say nothing in the chat.",
    "brief": "The person asks for the brief for their next round: application {id}, {title} at {company}. Load the interview-offer skill and do its section A now; `jh app show {id} --json` says which "
             "round it is and in which folder its file goes. They read it on its page in the app: say nothing in the chat.",
    "debrief": "The person just said in the app how their interview went: application {id}, {title} at {company}. `jh app show {id} --json` has it, with the file of their words. Load the interview-offer "
               "skill and do steps 9 and 10. Don't write another debrief, and don't ask how it went.",
}
ABOUT_A_COMPANY = ("company",)


def note(home, what, number):
    if what not in ASKS:
        raise UsageError("I can't ask for that")
    with open_db(home) as conn:
        if what in ABOUT_A_COMPANY:
            facts = {"name": store.get_row(conn, "companies", number, "company")["name"]}
        else:
            facts = dict(conn.execute("""SELECT j.id AS job, j.title, c.name AS company FROM applications a JOIN jobs j ON j.id = a.job_id LEFT JOIN companies c ON c.id = j.company_id
                                         WHERE a.id = ?""", (number,)).fetchone() or {})
    if not facts:
        raise LookupError("no such application")
    return f"[Kabootar app] {ASKS[what].format(id=number, **facts)}"
