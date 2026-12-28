"""The demo's later half of the search: a company the bot read up on, an interview with its brief, offers, a weekly review, a tailored
resume. All made up. And what the stand-in bot does when a button of these pages asks it for something."""

import json
import re
import time
from datetime import datetime, timedelta, timezone

from jh import db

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


def settle(workspace):
    for name in CARDS:
        write_card(workspace, name, days=9)
    with (workspace / "pay" / "observations.jsonl").open("a") as file:
        for company, role, city, low, high, source, days in PAY:
            for figure in (low, high):
                file.write(json.dumps({"date": day(days=days), "role_family": role, "company": company, "city": city, "figure": figure, "currency": "INR", "basis": "ctc", "source": source}) + "\n")
    with db.connect(workspace / "jh.db") as conn:
        breakdown = json.dumps({"role": [["Data Analyst", 4.4, 31], ["Warehouse Lead", 3.9, 120]], "location": [["Pune", 4.2, 210], ["Hyderabad", 4.0, 90]], "recent": [4.1, 60]})
        conn.execute("UPDATE company_ratings SET breakdown = ? WHERE source = 'ambitionbox' AND company_id = (SELECT id FROM companies WHERE name = 'Lotus Logistics')", (breakdown,))


def woken(workspace, wake):
    """What the bot does for a button of these pages. Returns whether it was one of them."""
    company = re.search(r"about the company (.+?) \(jh company", wake)
    if company:
        time.sleep(6)
        write_card(workspace, company[1])
        return True
    return False
