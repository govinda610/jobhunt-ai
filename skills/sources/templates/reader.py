"""Reader for one job source that ws cannot read. Prints the ws line format on stdout.

Copy to sources/NAME.py in the workspace; set SOURCE_NAME, URL and parse_jobs(). Stdlib only.
Rules: read-only; a few seconds between page requests; no bursts; never put credentials in this file.
Test with: jh source test NAME --json
"""

import json
import time
import urllib.request

SOURCE_NAME = "NAME"
URL = "https://example.com/api/jobs?q=ROLE&page={page}"  # the endpoint found by research
MAX_PAGES = 3
PAUSE_SECONDS = 4


def fetch_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": "jobhunt-reader/1.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def parse_jobs(data):
    """Return a list of dicts with title, company, location, salary, posted, url. Adjust to the endpoint's shape."""
    return data.get("jobs", [])


def job_line(job):
    parts = [job["title"], job.get("company"), job.get("location"), job.get("salary"), job.get("posted"), job["url"]]
    return " · ".join(part for part in parts if part)


def main():
    print(f"== {SOURCE_NAME} ==")
    for page in range(1, MAX_PAGES + 1):
        jobs = parse_jobs(fetch_json(URL.format(page=page)))
        if not jobs:
            break
        for job in jobs:
            if job.get("url", "").startswith("https://"):
                print(job_line(job))
        time.sleep(PAUSE_SECONDS)


if __name__ == "__main__":
    try:
        main()
    except OSError as error:
        print(f"ws: reader {SOURCE_NAME} failed: {error}")
        raise SystemExit(1)
