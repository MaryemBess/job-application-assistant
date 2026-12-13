"""Step 6: keep an Excel tracker of your applications in sync with the database.

data/application_tracker.xlsx has one row per offer sent in the morning e-mail.
You fill in the yellow columns (Status, Applied on, Notes); the script:
1. reads what you typed and saves it in the applications table of jobs.db,
2. adds a row for each offer e-mailed since the last run, at the bottom.
It never overwrites what you typed. Close the file in Excel before running.

Usage:  python sync_tracker.py
"""
import sqlite3
from datetime import date, datetime

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from match_jobs import DB_PATH

TRACKER = DB_PATH.parent / "application_tracker.xlsx"
COLUMNS = ["Job ID", "E-mailed on", "Score", "Country", "Title", "Company", "Location",
           "Link", "Status", "Applied on", "Notes"]
WIDTHS = [12, 12, 7, 8, 45, 25, 20, 10, 13, 12, 40]
# what you see in Excel -> what is stored in the database
STATUSES = {"To review": "to_review", "Applied": "applied", "Interview": "interview",
            "Offer": "offer", "Rejected": "rejected", "Skipped": "skipped"}
YELLOW = PatternFill("solid", fgColor="FFF2CC")
COL = {name: i + 1 for i, name in enumerate(COLUMNS)}   # column numbers, starting at 1


def new_tracker():
    wb = Workbook()
    ws = wb.active
    ws.title = "Applications"
    ws.append(COLUMNS)
    for i, width in enumerate(WIDTHS, start=1):
        ws.cell(1, i).font = Font(bold=True)
        ws.column_dimensions[ws.cell(1, i).column_letter].width = width
    ws.freeze_panes = "A2"
    # drop-down list on the Status column
    dv = DataValidation(type="list", formula1='"' + ",".join(STATUSES) + '"', allow_blank=True)
    dv.add(f"I2:I5000")
    ws.add_data_validation(dv)
    return wb


def as_date(value):
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d")
    return str(value).strip() if value else None


def main():
    con = sqlite3.connect(DB_PATH)
    wb = load_workbook(TRACKER) if TRACKER.exists() else new_tracker()
    ws = wb["Applications"]

    # 1. Excel -> database: read what you typed
    in_file, updated = set(), 0
    for row in ws.iter_rows(min_row=2):
        job_id = row[COL["Job ID"] - 1].value
        if not job_id:
            continue
        job_id = str(job_id)
        in_file.add(job_id)
        status_cell = row[COL["Status"] - 1]
        status = STATUSES.get(str(status_cell.value or "To review").strip(), "to_review")
        applied_cell = row[COL["Applied on"] - 1]
        applied_on = as_date(applied_cell.value)
        if status != "to_review" and status != "skipped" and not applied_on:
            applied_on = date.today().isoformat()        # status set but no date: use today
            applied_cell.value = date.today()
            applied_cell.number_format = "yyyy-mm-dd"
        notes = row[COL["Notes"] - 1].value
        updated += con.execute(
            """UPDATE applications SET status = ?, applied_at = ?, notes = ?
               WHERE job_id = ? AND (status IS NOT ? OR applied_at IS NOT ? OR notes IS NOT ?)""",
            (status, applied_on, notes, job_id, status, applied_on, notes)).rowcount

    # 2. database -> Excel: add offers e-mailed since last time
    rows = con.execute("""
        SELECT a.job_id, date(a.emailed_at), a.score, j.country, j.title, j.company,
               j.location, j.url
        FROM applications a JOIN jobs j ON j.id = a.job_id
        WHERE a.emailed_at IS NOT NULL
        ORDER BY a.emailed_at, a.score DESC""").fetchall()
    added = 0
    for job_id, emailed, score, country, title, company, location, url in rows:
        if job_id in in_file:
            continue
        ws.append([job_id, emailed, round(score), country, title, company, location,
                   "Open", "To review", None, None])
        r = ws.max_row
        if url:
            ws.cell(r, COL["Link"]).hyperlink = url
            ws.cell(r, COL["Link"]).font = Font(color="0563C1", underline="single")
        for name in ("Status", "Applied on", "Notes"):
            ws.cell(r, COL[name]).fill = YELLOW          # yellow = columns you fill in
        added += 1

    con.commit()
    try:
        wb.save(TRACKER)
    except PermissionError:
        raise SystemExit(f"Cannot write {TRACKER.name}: close it in Excel and run again. "
                         "(Your statuses were already saved in the database.)")
    print(f"Tracker: {updated} statuses saved from Excel, {added} new offers added -> {TRACKER}")


if __name__ == "__main__":
    main()
