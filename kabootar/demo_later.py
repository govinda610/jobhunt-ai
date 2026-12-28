"""The demo's later half of the search: a company the bot read up on, an interview with its brief, offers, a weekly review, a tailored
resume. All made up. And what the stand-in bot does when a button of these pages asks it for something."""

import json
import re
import time
from datetime import datetime, timedelta, timezone

from jh import applications, db, offers

NOW = datetime.now(timezone.utc)
CARD = """# {name}

Card date: {day} (refresh before any interview)
Employer type: {type}

## Verdict (one line)
{verdict}

## What they do
- {does}

## Reviews
- Rating: 4.3 on AmbitionBox
{reviews}

## Interview process
{interviews}

## News, layoffs, funding
{news}

## Red flags
{flags}

## Sources
- AmbitionBox and Glassdoor reviews, 12 months
- r/developersIndia, two threads
"""
CARDS = {
    "Lotus Logistics": {
        "type": "product", "verdict": "Worth applying: steady firm, analysts are listened to, but expect month-end evenings.",
        "does": "Moves parcels and pallets for 900 online shops from 14 warehouses, with its own tracking software. About 2,100 people, main office in Pune.",
        "reviews": "- Warehouse shifts are tight in the festive season (Operations, Hyderabad, Nov {year}, Glassdoor)\n- Managers read the numbers before they decide; month-end means two or three late evenings (Data Analyst, Pune, Oct {year}, AmbitionBox)\n"
                   "- Hybrid in practice: three days in the office, nobody counts (Business Analyst, Pune, Aug {year}, AmbitionBox)\n- Raises came late in one year out of three (6 of 31 recent reviews, AmbitionBox)",
        "interviews": "- Rounds: a call with the manager, a SQL task at home, an hour with the team, a short talk with HR\n- Asked: write a query for late parcels by route (reported by 3, newest Sep {year}, Glassdoor)\n- Asked: explain a dashboard to a warehouse manager (reported by 2, AmbitionBox)\n- They answer within two weeks (4 reports)",
        "news": "- {month}: opens a warehouse in Nagpur, 200 jobs (Mint)\n- No layoffs reported in the last 12 months", "flags": "- Notice period is 90 days, and they hold you to it (5 reviews)"},
    "Marigold Foods": {
        "type": "product", "verdict": "Good people, a team that is still being built. Ask who decides on prices today.",
        "does": "Makes pickles, papad and ready meals sold in 40,000 shops. Family-owned, about 1,300 people, office in Pune.",
        "reviews": "- Friendly and slow: decisions wait for the family (Analyst, Pune, Sep {year}, AmbitionBox)\n- Lunch is worth the job (three reviews)",
        "interviews": "- Rounds: a call with HR, an hour with the pricing team, a case with the CFO\n- Asked: what would you do if a price rise lost us a big shop? (reported by 2, AmbitionBox)\n- Asked: work out the margin of a jar from this table (reported by 1, Glassdoor)",
        "news": "- {month}: sells its frozen food line to a rival (Business Standard)", "flags": "- None found"},
}
BRIEF = """# Prep brief: round {n}, {company}, {title}

## 1. The round
- Date and time: as in their email
- Format and length: video call, 45 min, link in the invitation
- Interviewers: Ritu Sethi (Head of Pricing), and one analyst from Ritu's team
- Who decides next: Ritu, then a case with the CFO

## 2. What the company does
Pickles, papad and ready meals in 40,000 shops. Family-owned, about 1,300 people.
Sold its frozen food line in November, so margins on what is left matter more.

## 3. What the role needs, and our evidence
| Must-have | Our evidence (master CV) | Gap to name |
|---|---|---|
| SQL on sales data | Daily stock report for 14 warehouses, four years | none |
| Pricing work | Measured what a late parcel costs, by route | No price tests yet: say so, and how you would run one |
| Talking to sales people | Monthly review with six warehouse managers | none |

## 4. Likely questions (reported, not certain)
1. What would you do if a price rise lost us a big shop? (reported AmbitionBox, Aug). Story: The route nobody wanted to drop
2. Work out the margin of a jar from this table (reported Glassdoor, May). Story: The two-minute stock report

## 5. Stories to use
- The two-minute stock report: managers waited till noon for numbers. Result: ready at 8 every morning.
- The route nobody wanted to drop: showed what it really cost. Result: 11% less spent on late parcels.

## 6. Three things to say about you
1. You make numbers that people outside the data team use.
2. You have worked with thin margins for four years.
3. You say what you don't know, and find out.

## 7. Three questions to ask them
1. Who decides on a price today, and with which numbers?
2. What should be different in 90 days if I'm good at this?
3. When do you want to decide?

## 8. Checklist
- [ ] Try the video link ten minutes before
- [ ] Your notice period is 60 days: say it if they ask
"""
PAY = [("Lotus Logistics", "Data Analyst", "Pune", 1400000, 2100000, "AmbitionBox", 40), ("Lotus Logistics", "Senior Data Analyst", "Pune", 1900000, 2600000, "levels.fyi", 70), ("Lotus Logistics", "Operations Manager", "Hyderabad", 1100000, 1500000, "AmbitionBox", 40),
       ("Marigold Foods", "Senior Analyst", "Pune", 1600000, 2200000, "Glassdoor", 12)]


def day(**ago):
    return (NOW - timedelta(**ago)).strftime("%Y-%m-%d")


def write_card(workspace, name, days=0):
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    known = CARDS.get(name) or {**CARDS["Lotus Logistics"], "verdict": "Fine on paper, little said about it. Ask the team directly.", "does": f"{name} sells to other companies; about 400 people.", "flags": "- None found"}
    text = CARD.format(name=name, day=day(days=days), **known).replace("{year}", str(NOW.year)).replace("{month}", (NOW - timedelta(days=40)).strftime("%b %Y"))
    path = workspace / "companies" / f"{slug}.md"
    path.parent.mkdir(exist_ok=True)
    path.write_text(text)
    with db.connect(workspace / "jh.db") as conn:
        conn.execute("UPDATE companies SET card_path = ?, employer_type = ?, careers_url = 'https://careers.example.com/' WHERE name = ?", (f"companies/{slug}.md", known["type"], name))


def write_brief(workspace, app_id, number=1):
    with db.connect(workspace / "jh.db") as conn:
        title, company = conn.execute("SELECT j.title, c.name FROM applications a JOIN jobs j ON j.id = a.job_id JOIN companies c ON c.id = j.company_id WHERE a.id = ?", (app_id,)).fetchone()
    path = workspace / "out" / f"app-{app_id}" / f"prep-round-{number}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(BRIEF.format(n=number, company=company, title=title))


def app_at(workspace, company):
    with db.connect(workspace / "jh.db") as conn:
        return conn.execute("SELECT a.id FROM applications a JOIN jobs j ON j.id = a.job_id JOIN companies c ON c.id = j.company_id WHERE c.name = ? ORDER BY a.interview_at IS NULL", (company,)).fetchone()[0]


def two_offers(workspace):
    ends = (NOW + timedelta(days=11)).strftime("%Y-%m-%dT00:00:00Z")
    with db.connect(workspace / "jh.db") as conn:
        far = applications.add(conn, "Orchid Freight", "Senior Data Analyst", "agent", at=day(days=30) + "T09:00:00Z", by="agent")["id"]
        applications.record(conn, far, "offer", "agent", at=day(days=1) + "T09:00:00Z", when=ends, note="SGD 7,000 a month", mail={"id": "demo21", "thread": "demo21", "subject": "Offer: Senior Data Analyst, Singapore", "from": "people@orchidfreight.example"})
        offers.change(conn, far, {"country": "singapore", "currency": "SGD", "fixed": 84000, "variable": 8400, "stock": 0, "start": (NOW + timedelta(days=45)).strftime("%Y-%m-%d"), "notice_days": 60})
        near = app_at(workspace, "Teak Insurance")
        offers.change(conn, near, {"country": "india", "currency": "INR", "fixed": 2400000, "variable": 200000, "joining_bonus": 150000, "stock": 600000, "start": (NOW + timedelta(days=75)).strftime("%Y-%m-%d"), "notice_days": 90, "buyout": 100000})
    offers.change_present(workspace, {"country": "india", "currency": "INR", "fixed": 1650000, "variable": 150000, "notice_days": 60}, "person")


REVIEW = """# Weekly review

## 8. Proposed changes (one or two, each a question the person can answer with yes or no)
1. Shall I look for jobs in Hyderabad too? Why: 11 of the 30 best new jobs this week were there, and you said you'd move for the right one.
2. Shall I stop applying where they ask for more than 8 years? Why: 4 of those went out in 90 days and none got an answer.

## 9. Approvals and freelance
- Waiting for a tap: 5.
"""


def tailored(content):
    """The resume as the bot fits it to a logistics job: other words, one line left out, and one figure nobody ever gave it, to be caught."""
    content = json.loads(json.dumps(content))
    if len(content.get("work", [])) < 3:
        return content
    content["basics"]["summary"] = "Machine learning engineer with 7 years building **forecasting and reporting systems** for logistics, retail and payments, from data pipelines to monitored services."
    newest, middle, first = (job["highlights"] for job in content["work"][:3])
    newest[3] = "Led a team of **six engineers** that moved 12 models to a shared feature store."
    middle.pop(2)
    first.insert(0, first.pop(1))
    content["skills"][2]["keywords"].append("Tableau")
    return content


def settle(workspace):
    (workspace / "out" / "weekly").mkdir(parents=True, exist_ok=True)
    (workspace / "out" / "weekly" / f"review-{day(days=1)}.md").write_text(REVIEW)
    two_offers(workspace)
    write_brief(workspace, app_at(workspace, "Marigold Foods"))
    for name in CARDS:
        write_card(workspace, name, days=9)
    with (workspace / "pay" / "observations.jsonl").open("a") as file:
        for company, role, city, low, high, source, days in PAY:
            for figure in (low, high):
                file.write(json.dumps({"date": day(days=days), "role_family": role, "company": company, "city": city, "figure": figure, "currency": "INR", "basis": "ctc", "source": source}) + "\n")
    with db.connect(workspace / "jh.db") as conn:
        breakdown = json.dumps({"role": [["Data Analyst", 4.4, 31], ["Warehouse Lead", 3.9, 120]], "location": [["Pune", 4.2, 210], ["Hyderabad", 4.0, 90]], "recent": [4.1, 60]})
        conn.execute("UPDATE company_ratings SET breakdown = ? WHERE source = 'ambitionbox' AND company_id = (SELECT id FROM companies WHERE name = 'Lotus Logistics')", (breakdown,))


def woken(workspace, wake, propose):
    """What the bot does for a button of these pages. Returns whether it was one of them."""
    company = re.search(r"about the company (.+?) \(jh company", wake)
    if company:
        time.sleep(6)
        write_card(workspace, company[1])
        return True
    brief = re.search(r"next round: application (\d+),", wake)
    if brief:
        time.sleep(6)
        write_brief(workspace, int(brief[1]))
        return True
    app = re.search(r"application (\d+)", wake)
    if app and any(words in wake for words in ("to ask", "wants more time", "wants the answer of")):
        time.sleep(5)
        write_to_them(workspace, int(app[1]), wake, propose)
        return True
    return "how their interview went" in wake or "figures of their offer" in wake


def write_to_them(workspace, app_id, wake, propose):
    with db.connect(workspace / "jh.db") as conn:
        title, company = conn.execute("SELECT j.title, c.name FROM applications a JOIN jobs j ON j.id = a.job_id JOIN companies c ON c.id = j.company_id WHERE a.id = ?", (app_id,)).fetchone()
    card = {"to": f"people@{re.sub(r'[^a-z]', '', company.lower())}.example", "who": "Kavya Menon", "title": "Talent Partner", "company": company, "subject": f"{title}: my offer"}
    if "wants the answer of" in wake:
        propose("email_send", f"app:{app_id}", f"Ask {company} when they decide", f"Hi Kavya,\n\nI enjoyed talking to your team about the {title} role. I have an offer elsewhere that I need to answer soon, and I'd rather decide with yours on the table. Could you tell me when you expect to decide?\n\nThank you,\nAsha",
                "Your first offer runs out soon, and you like this role.", {**card, "subject": f"{title}: when do you decide?"})
    elif "wants more time" in wake:
        propose("negotiate", f"app:{app_id}", f"Ask {company} for a week more", "Hi Kavya,\n\nThank you for the offer. I'm keen, and I want to give you a yes I'm sure of. Could I answer a week later than the letter says?\n\nRegards,\nAsha", "Two other companies answer next week.", card)
    else:
        propose("negotiate", f"app:{app_id}", f"Ask {company} for a higher fixed", "Hi Kavya,\n\nThank you for the offer, I'd like to make this work. For this role in Pune I see 24 to 29 lakh fixed. With four years of the same work behind me, I'd ask for 27 lakh fixed. The rest of the offer is good as it is.\n\nRegards,\nAsha",
                "Four people in this role in Pune told levels.fyi they earn 24 to 29 lakh fixed. 27 is inside that.", card)
