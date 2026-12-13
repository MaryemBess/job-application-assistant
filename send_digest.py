"""Step 4: send yourself a morning e-mail with the new shortlisted offers.

Each offer appears once: score, country, link, tools in common / missing,
and the draft letter from write_letters.py. You then apply yourself.

Only the best offers are sent (--top, 15 by default), and only offers
published in the last 7 days: an e-mail you can read in 10 minutes.

Usage:
  python send_digest.py --preview   # writes data/digest.html, sends nothing
  python send_digest.py --top 15    # sends the e-mail
"""
import argparse
import os
import smtplib
import sqlite3
from datetime import date
from email.message import EmailMessage
from html import escape

from dotenv import load_dotenv

from match_jobs import DB_PATH

FLAGS = {"fr": "🇫🇷", "de": "🇩🇪", "es": "🇪🇸", "nl": "🇳🇱", "pl": "🇵🇱"}


def new_offers(con, top, max_age_days=7):
    # remember which offers were already e-mailed (column added on first run)
    columns = [row[1] for row in con.execute("PRAGMA table_info(applications)")]
    if "emailed_at" not in columns:
        con.execute("ALTER TABLE applications ADD COLUMN emailed_at TEXT")
    has_letters = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='letters'").fetchone()
    letter_sql = "l.letter" if has_letters else "NULL"
    letter_join = "LEFT JOIN letters l ON l.job_id = a.job_id" if has_letters else ""
    return con.execute(f"""
        SELECT a.job_id, a.score, j.title, j.company, j.location, j.country, j.url,
               s.skills_matched, s.skills_missing, s.years_required, s.language_issue,
               {letter_sql}
        FROM applications a
        JOIN jobs j   ON j.id = a.job_id
        JOIN scores s ON s.job_id = a.job_id
        {letter_join}
        WHERE a.status = 'to_review' AND a.emailed_at IS NULL
          AND date(j.created) >= date('now', ?)
        ORDER BY a.score DESC
        LIMIT ?""", (f"-{max_age_days} days", top)).fetchall()


def build_html(offers):
    blocks = []
    for (_, score, title, company, location, country, url, matched, missing,
         years, language, letter) in offers:
        details = [f"Tools in common: {escape(matched or '-')}"]
        if missing:
            details.append(f"Missing: {escape(missing)}")
        details.append(f"{years} years asked" if years is not None else "Years not stated")
        if language:
            details.append(escape(language))
        letter_html = (f"<details><summary>Draft letter</summary>"
                       f"<pre style='white-space:pre-wrap;font-family:inherit'>{escape(letter)}</pre></details>"
                       if letter else "<p><i>No letter yet: this offer will come back in the next e-mail with its letter.</i></p>")
        blocks.append(f"""
        <div style="border:1px solid #ddd;border-radius:8px;padding:12px;margin:12px 0">
          <div style="font-size:18px"><b>{score:.0f}/100</b> {FLAGS.get(country, country)}
            <a href="{escape(url or '#')}">{escape(title or '')}</a></div>
          <div>{escape(company or '?')} · {escape(location or '')}</div>
          <div style="color:#555;font-size:13px">{' · '.join(details)}</div>
          {letter_html}
        </div>""")
    return f"""<html><body style="font-family:Arial,sans-serif;max-width:700px">
      <h2>Your top {len(offers)} new offers · {date.today():%d %b %Y}</h2>
      <p>Read each letter, adjust it, then apply on the company's page.</p>
      {''.join(blocks)}
      <p style="color:#888;font-size:12px">Sent by job-application-assistant</p>
    </body></html>"""


def send(html, subject):
    sender = os.getenv("GMAIL_ADDRESS")
    password = os.getenv("GMAIL_APP_PASSWORD")
    to = os.getenv("DIGEST_TO") or sender
    if not sender or not password:
        raise SystemExit("Missing GMAIL_ADDRESS or GMAIL_APP_PASSWORD in .env (see .env.example).")
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, sender, to
    msg.set_content("Your e-mail app does not show HTML: open data/digest.html instead.")
    msg.add_alternative(html, subtype="html")
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
            smtp.login(sender, password.replace(" ", ""))
            smtp.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise SystemExit("Gmail refused the login: check GMAIL_ADDRESS and use an APP password.")
    return to


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--preview", action="store_true", help="only write data/digest.html")
    p.add_argument("--top", type=int, default=15, help="maximum offers in one e-mail")
    args = p.parse_args()
    load_dotenv()

    con = sqlite3.connect(DB_PATH)
    offers = new_offers(con, args.top)
    if not offers:
        print("No new shortlisted offer since the last e-mail.")
        return
    html = build_html(offers)
    preview = DB_PATH.parent / "digest.html"
    preview.write_text(html, encoding="utf-8")

    if args.preview:
        print(f"Preview of {len(offers)} offers written to {preview} (nothing sent).")
        return
    to = send(html, f"Job digest: {len(offers)} new offers ({date.today():%d/%m})")
    # mark them as e-mailed so tomorrow's e-mail only has new ones.
    # Offers without a letter are not marked: they come back next time, with a letter.
    done = [(o[0],) for o in offers if o[-1]]
    con.executemany("UPDATE applications SET emailed_at = CURRENT_TIMESTAMP WHERE job_id = ?", done)
    con.commit()
    print(f"E-mail with {len(offers)} offers sent to {to}."
          + (f" {len(offers) - len(done)} without letter will be sent again." if len(done) < len(offers) else ""))


if __name__ == "__main__":
    main()
