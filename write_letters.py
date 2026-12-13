"""Step 3: draft a tailored cover letter for each shortlisted offer, with Gemini.

- Takes exactly the offers of the next e-mail (same selection as send_digest.py:
  best 15 shortlisted offers, published in the last 7 days, not e-mailed yet)
  and writes a letter for those that have none.
- Sends Gemini your CV (without email, phone and address) and the offer.
- Saves each letter in the database (table letters) and as a text file in
  data/letters/ so you can read, edit and copy it.
The letters are drafts: always read and adjust them before applying.

Usage:  python write_letters.py   (or --max 10 if you send --top 10)
"""
import argparse
import os
import re
import sqlite3
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

from match_jobs import DB_PATH, FRENCH_WORDS, read_cv
from send_digest import new_offers

LETTERS_DIR = DB_PATH.parent / "letters"
MY_NAME = "Meriam Besrour"
PAUSE = 7  # seconds between calls: the free tier allows only a few calls a minute

INSTRUCTIONS = """You write cover letters for a junior data analyst.
Rules:
- Write in {language}. 180 to 250 words. Plain text, no markdown, no subject line.
- Use ONLY facts from the CV. Never invent experience, tools, numbers or diplomas.
- Pick the 2 or 3 CV achievements that best match this offer and link each one
  to a need of the offer. Be concrete: name the tools and the results.
- If the offer asks for a tool the candidate lacks, do not claim it; you may
  mention a close tool she already uses.
- Show motivation for this company and role using details from the offer.
- Avoid clichés ("I am writing to apply", "dynamic", "passionate").
- Start with "Dear Hiring Team," (or "Madame, Monsieur," in French).
- End with the candidate's name: {name}. No placeholders like [Company]."""


def remove_contact_details(cv):
    """Keep personal contact data out of the prompt: Gemini does not need it."""
    cv = re.sub(r"\S+@\S+", "", cv)                                   # emails
    cv = re.sub(r"\+?\d[\d .-]{7,}\d", "", cv)                         # phone numbers
    cv = re.sub(r"^.*\b(rue|street|avenue|bd)\b.*$", "", cv, flags=re.I | re.M)  # address line
    return cv


def letter_language(text):
    words = re.findall(r"[a-zà-ÿ]+", text.lower())
    french_share = sum(w in FRENCH_WORDS for w in words) / max(len(words), 1)
    return "French" if french_share >= 0.04 else "English"


class QuotaReached(Exception):
    """The free daily (or per-minute) quota of this model is used up."""


def ask_gemini(client, model, system, prompt, retries=3):
    for attempt in range(1, retries + 1):
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(system_instruction=system, temperature=0.6),
            )
            return (response.text or "").strip()   # empty if Gemini returned no text
        except errors.APIError as e:
            if e.code == 404:
                # Show Google's real message: a listed model can still be refused,
                # e.g. "no longer available to new users" for older models.
                names = [m.name.removeprefix("models/") for m in client.models.list()
                         if "flash" in m.name and "image" not in m.name]
                raise SystemExit(f"Gemini cannot use '{model}' (HTTP 404): {e.message}\n"
                                 f"Try another model in GEMINI_MODEL in .env: {', '.join(names)}")
            if e.code in (401, 403) or (e.code == 400 and "API key" in str(e.message)):
                raise SystemExit(f"Gemini refused the request (HTTP {e.code}): {e.message}\n"
                                 "Check GEMINI_API_KEY in .env.")
            if e.code == 429 and attempt == retries:
                raise QuotaReached(str(e.message))
            if e.code in (429, 500, 503) and attempt < retries:
                wait = 30 * attempt
                print(f"    Gemini busy (HTTP {e.code}), retrying in {wait} s...")
                time.sleep(wait)
                continue
            raise SystemExit(f"Gemini error HTTP {e.code}: {e.message}")


def safe_filename(*parts):
    name = "_".join(re.sub(r"[^\w-]+", "-", p or "").strip("-")[:40] for p in parts)
    return f"{name}.txt"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--max", type=int, default=15,
                   help="size of the next e-mail: same number as send_digest.py --top")
    args = p.parse_args()

    load_dotenv()
    key = os.getenv("GEMINI_API_KEY")
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash").strip().removeprefix("models/")
    # second model used when the first one's free quota is used up
    fallback = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite").strip().removeprefix("models/")
    if not key:
        raise SystemExit("Missing GEMINI_API_KEY in .env (see .env.example).")
    client = genai.Client(api_key=key)

    cv = remove_contact_details(read_cv())
    con = sqlite3.connect(DB_PATH)
    con.execute("""
        CREATE TABLE IF NOT EXISTS letters (
            job_id     TEXT PRIMARY KEY REFERENCES jobs(id),
            language   TEXT,
            letter     TEXT,
            model      TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
    # Same selection as the e-mail (send_digest.new_offers): the top offers of the
    # next digest. Only those without a letter yet are written.
    next_digest = [o[0] for o in new_offers(con, args.max) if o[-1] is None]
    todo = [con.execute("""
        SELECT j.id, j.title, j.company, j.location, j.description, a.score,
               s.skills_matched, s.skills_missing
        FROM applications a
        JOIN jobs j   ON j.id = a.job_id
        JOIN scores s ON s.job_id = a.job_id
        WHERE a.job_id = ?""", (job_id,)).fetchone() for job_id in next_digest]
    if not todo:
        print("Every offer of the next e-mail already has a letter.")
        return

    LETTERS_DIR.mkdir(exist_ok=True)
    print(f"Writing {len(todo)} letters with {model}...")
    for i, (job_id, title, company, location, description, score, matched, missing) in enumerate(todo):
        if i:
            time.sleep(PAUSE)
        language = letter_language(f"{title} {description}")
        system = INSTRUCTIONS.format(language=language, name=MY_NAME)
        prompt = (f"CANDIDATE CV:\n{cv}\n\n"
                  f"JOB OFFER (the description may be cut short):\n"
                  f"Title: {title}\nCompany: {company or 'unknown'}\nLocation: {location}\n"
                  f"Description: {description}\n\n"
                  f"Tools in common: {matched or 'none detected'}\n"
                  f"Tools asked that the CV lacks: {missing or 'none'}")
        try:
            letter = ask_gemini(client, model, system, prompt)
        except QuotaReached as e:
            if fallback and fallback != model:
                print(f"    Free quota of {model} used up, switching to {fallback}.")
                model = fallback
                try:
                    letter = ask_gemini(client, model, system, prompt)
                except QuotaReached as e2:
                    e = e2
                    letter = None
            else:
                letter = None
            if letter is None:
                left = len(todo) - i
                print(f"\nFree Gemini quota reached ({e}).\n{left} letters not written: "
                      "run write_letters.py again tomorrow, they will be done first.")
                break
        if not letter:
            print(f"  {score:5.1f}  {title}: Gemini returned no text, skipped (will retry next run).")
            continue
        con.execute("INSERT OR REPLACE INTO letters (job_id, language, letter, model) VALUES (?,?,?,?)",
                    (job_id, language, letter, model))
        con.commit()
        file = LETTERS_DIR / safe_filename(f"{score:.0f}", company, title, job_id)
        file.write_text(f"{title} | {company} | {location}\nScore: {score}\n\n{letter}\n", encoding="utf-8")
        print(f"  {score:5.1f}  {title} | {company or '?'}  -> {file.name}")
    con.close()
    print(f"\nDone. Read and edit the letters in {LETTERS_DIR}")


if __name__ == "__main__":
    main()
