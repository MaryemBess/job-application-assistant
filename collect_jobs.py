"""Step 1: fetch job offers from the Adzuna API, in one or several countries,
and store them in a local SQLite database (data/jobs.db).

Usage:
  python collect_jobs.py --country fr de es pl nl:Amsterdam --days 2
By default only offers from the last 2 days are fetched: fresh offers have
fewer applicants and recruiters still read them.
A country can be followed by ":city" to search only that city (nl:Amsterdam).
Adzuna country codes: de Germany, es Spain, nl Netherlands, pl Poland, fr France...
"""
import argparse
import os
import sqlite3
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

API_URL = "https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"
DB_PATH = Path(__file__).parent / "data" / "jobs.db"
PAUSE = 3  # seconds between calls: the free Adzuna plan allows about 25 calls a minute


def create_table(con):
    con.execute("""
        CREATE TABLE IF NOT EXISTS jobs (
            id            TEXT PRIMARY KEY,  -- Adzuna id: prevents duplicates
            title         TEXT,
            company       TEXT,
            location      TEXT,
            description   TEXT,
            contract_type TEXT,
            salary_min    REAL,
            salary_max    REAL,
            created       TEXT,
            url           TEXT,
            search_query  TEXT,              -- keywords that found this offer
            collected_at  TEXT DEFAULT CURRENT_TIMESTAMP,
            country       TEXT               -- Adzuna country code (de, es, nl, pl...)
        )""")
    # databases created by an older version have no country column: add it
    columns = [row[1] for row in con.execute("PRAGMA table_info(jobs)")]
    if "country" not in columns:
        con.execute("ALTER TABLE jobs ADD COLUMN country TEXT")


class AdzunaError(Exception):
    """Raised when Adzuna keeps failing. Its message never contains the key."""


def call_adzuna(country, page, what, where, days, app_id, app_key, retries=3):
    params = {
        "app_id": app_id,
        "app_key": app_key,
        "what": what,
        "results_per_page": 50,
        "content-type": "application/json",
    }
    if where:
        params["where"] = where
    if days:
        params["max_days_old"] = days   # only offers published in the last N days
    url = API_URL.format(country=country, page=page)
    for attempt in range(1, retries + 1):
        try:
            r = requests.get(url, params=params, timeout=30)
        except requests.RequestException as e:
            problem = f"network error ({type(e).__name__})"
        else:
            if r.status_code == 200:
                return r.json().get("results", [])
            if r.status_code in (401, 403):
                # wrong key: no point retrying. Only the status code is shown,
                # never r.url, which contains app_key.
                raise SystemExit(f"Adzuna refused the credentials (HTTP {r.status_code}): check .env.")
            problem = f"HTTP {r.status_code}"
            if r.status_code not in (429, 500, 502, 503, 504):
                break  # other errors will not fix themselves
        if attempt < retries:
            wait = 10 * 3 ** (attempt - 1)  # 10 s, then 30 s: exponential backoff
            print(f"    {problem}, retrying in {wait} s...")
            time.sleep(wait)
    raise AdzunaError(problem)


def save_offer(con, o, what, country):
    con.execute(
        """INSERT OR REPLACE INTO jobs
           (id, title, company, location, description, contract_type,
            salary_min, salary_max, created, url, search_query, country)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            str(o["id"]),
            o.get("title"),
            (o.get("company") or {}).get("display_name"),
            (o.get("location") or {}).get("display_name"),
            o.get("description"),
            o.get("contract_type"),
            o.get("salary_min"),
            o.get("salary_max"),
            o.get("created"),
            o.get("redirect_url"),
            what,
            country,
        ),
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--country", nargs="+", default=["fr", "de", "es", "nl", "pl"],
                   help="Adzuna country codes, optionally with a city: nl:Amsterdam")
    p.add_argument("--what", nargs="+",
                   default=["data analyst", "BI analyst", "power bi", "sales analyst"],
                   help="one or more job titles, each in quotes")
    p.add_argument("--pages", type=int, default=2, help="number of pages of 50 offers")
    p.add_argument("--days", type=int, default=2,
                   help="only offers published in the last N days (0 = no limit)")
    args = p.parse_args()

    load_dotenv()  # reads the .env file
    app_id = os.getenv("ADZUNA_APP_ID")
    app_key = os.getenv("ADZUNA_APP_KEY")
    if not app_id or not app_key:
        raise SystemExit("Missing credentials: fill in the .env file (see .env.example).")

    DB_PATH.parent.mkdir(exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    create_table(con)

    received, failed = 0, 0
    for target in args.country:
        country, _, where = target.partition(":")   # "nl:Amsterdam" -> "nl", "Amsterdam"
        country = country.lower()
        for what in args.what:
            for page in range(1, args.pages + 1):
                time.sleep(PAUSE)                     # stay under Adzuna's rate limit
                try:
                    offers = call_adzuna(country, page, what, where, args.days, app_id, app_key)
                except AdzunaError as e:
                    print(f"  {country} | {what} | page {page}: skipped ({e})")
                    failed += 1
                    break                             # move on to the next search
                if not offers:
                    break                             # no more pages for this search
                for o in offers:
                    save_offer(con, o, what, country)
                received += len(offers)
            con.commit()                              # keep what we have so far
            print(f"  {country} | {what}: done")
    con.commit()

    total = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    print(f"{received} offers received. The database now holds {total} unique offers.")
    if failed:
        print(f"{failed} search(es) skipped after errors: run the same command later to fill the gaps.")
    for country, n in con.execute("SELECT country, COUNT(*) FROM jobs GROUP BY country"):
        print(f" - {country}: {n} offers")
    con.close()


if __name__ == "__main__":
    main()
