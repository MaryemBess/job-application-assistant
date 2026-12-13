"""Step 6b: export the data as CSV files for the Power BI dashboard.

Writes 4 files in data/powerbi/ (Power BI reads them, then you click Refresh):
- jobs.csv          one row per collected offer, with its scores
- applications.csv  one row per shortlisted offer, with what you did (from the Excel tracker)
                    (0/1 columns are named is_... so they never clash with Power BI measure names)
- skills.csv        one row per (offer, tool asked), with "in my CV" yes/no
- funnel.csv        the funnel: collected -> shortlisted -> e-mailed -> applied -> interview -> offer

Usage:  python export_powerbi.py
"""
import csv
import sqlite3

from match_jobs import DB_PATH, find_skills, read_cv

OUT = DB_PATH.parent / "powerbi"
ANSWERED = ("interview", "offer", "rejected")   # statuses that mean "the company answered"


def score_bucket(score):
    if score is None:
        return None
    if score >= 80:
        return "80+"
    return f"{int(score // 5 * 5)}-{int(score // 5 * 5) + 4}"


def write(name, header, rows):
    with open(OUT / name, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"  {name}: {len(rows)} rows")


def main():
    OUT.mkdir(exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    cv_skills = find_skills(read_cv())

    jobs = con.execute("""
        SELECT j.id, j.title, j.company, j.country, j.location, date(j.created),
               j.contract_type, j.salary_min, j.salary_max,
               s.score, s.meaning_score, s.title_score, s.stack_score, s.experience_score,
               s.years_required, s.other_role, s.language_issue, j.description
        FROM jobs j LEFT JOIN scores s ON s.job_id = j.id""").fetchall()
    write("jobs.csv",
          ["job_id", "title", "company", "country", "location", "published_on", "contract_type",
           "salary_min", "salary_max", "score", "meaning_score", "title_score", "stack_score",
           "experience_score", "years_required", "other_role", "language_issue", "score_bucket"],
          [(*row[:17], score_bucket(row[9])) for row in jobs])

    skills = []
    for row in jobs:
        for skill in sorted(find_skills(f"{row[1]} {row[17] or ''}")):
            skills.append((row[0], skill, "yes" if skill in cv_skills else "no"))
    write("skills.csv", ["job_id", "skill", "in_my_cv"], skills)

    apps = con.execute("""
        SELECT job_id, status, score, date(added_at), date(emailed_at), applied_at
        FROM applications""").fetchall()
    write("applications.csv",
          ["job_id", "status", "score_at_shortlist", "score_bucket", "shortlisted_on",
           "emailed_on", "applied_on", "is_applied", "is_answered", "is_interview"],
          [(job_id, status, score, score_bucket(score), added, emailed, applied_on,
            int(applied_on is not None and status != "skipped"),
            int(status in ANSWERED),
            int(status in ("interview", "offer")))
           for job_id, status, score, added, emailed, applied_on in apps])

    count = lambda sql: con.execute(sql).fetchone()[0]
    funnel = [
        (1, "Collected", count("SELECT COUNT(*) FROM jobs")),
        (2, "Shortlisted", count("SELECT COUNT(*) FROM applications")),
        (3, "E-mailed", count("SELECT COUNT(*) FROM applications WHERE emailed_at IS NOT NULL")),
        (4, "Applied", count("SELECT COUNT(*) FROM applications WHERE applied_at IS NOT NULL AND status != 'skipped'")),
        (5, "Interview", count("SELECT COUNT(*) FROM applications WHERE status IN ('interview', 'offer')")),
        (6, "Offer", count("SELECT COUNT(*) FROM applications WHERE status = 'offer'")),
    ]
    write("funnel.csv", ["step_order", "step", "offer_count"], funnel)
    con.close()
    print(f"Done: open the Power BI file and click Refresh. Files in {OUT}")


if __name__ == "__main__":
    main()
