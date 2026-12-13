"""Step 2: score how well each job offer matches your profile.

The final score (0-100) combines four sub-scores:
- meaning    (30%): how close the offer text is to your CV, using embeddings
- title      (25%): is the job title a data analyst job?
- stack      (25%): do you have the tools asked, and how many of yours are used?
- experience (20%): does the years of experience asked fit yours?
Two penalties are then applied:
- title is another job (data engineer, data scientist, intern...): score x 0.5
- offer asks for a local language you do not speak, or is not written in
  English or French: score x 0.7

Edit the PROFILE section below, then run:  python match_jobs.py
"""
import re
import sqlite3
from pathlib import Path


# ---------------- PROFILE: built from the CV, edit if needed ----------------
# Data Analyst, 2 years at Danone (sales & commercial data, Power BI, data quality).
MY_YEARS = 2          # years of experience as a data analyst
MY_LANGUAGES = ["english", "french"]   # languages you work in (fluent)
MIN_SCORE = 70       # offers at or above this score go to your shortlist
WEIGHTS = {"meaning": 0.30, "title": 0.25, "stack": 0.25, "experience": 0.20}

# Tools and topics to look for, in the CV and in the offers.
# Each name has a regex that also catches spelling variants and French wording.
SKILLS = {
    "SQL": r"sql", "Python": r"python", "R": r"r", "Power BI": r"power ?bi",
    "DAX": r"dax", "Excel": r"excel", "Tableau": r"tableau(?! de bord)",
    "Looker": r"looker", "Qlik": r"qlik\w*", "SAS": r"sas", "VBA": r"vba",
    "Databricks": r"databricks", "Snowflake": r"snowflake", "BigQuery": r"bigquery",
    "Spark": r"spark", "dbt": r"dbt", "Airflow": r"airflow", "Git": r"git(?:hub|lab)?",
    "Azure": r"azure", "AWS": r"aws", "GCP": r"gcp|google cloud",
    "Unity Catalog": r"unity catalog", "Google Analytics": r"google analytics|ga4",
    "Machine Learning": r"machine learning",
    "Data Quality": r"data quality|qualité des données",
    "Data Governance": r"(?:data )?governance|gouvernance(?: des données)?",
    "Data Modeling": r"data model(?:l)?ing|modélisation(?: des données)?",
    "KPI": r"kpis?|indicateurs?",
}

# Offers whose TITLE names another job are pushed down (score x 0.5):
# the CV is a data analyst profile, not engineer / scientist / developer.
# Titles of the jobs you want (title score 100). Any other "analyst" title gets 60,
# and a title with no analyst word at all gets 20.
TARGET_TITLES = (r"data analyst|data-analyst|analyste (?:de )?données|analyste data|bi analyst"
                 r"|analyste bi|business intelligence analyst|reporting analyst|analytics analyst"
                 r"|sales analyst|analyste commercial|commercial analyst|insights? analyst"
                 r"|power bi analyst|datenanalyst|analista de datos|analista bi|analityk danych"
                 r"|analityk bi")
ANALYST_WORDS = r"analyst|analyste|analista|analityk|analytics"
CORE_TOOLS = 4   # matching this many of your tools in one offer = full "depth" points

OTHER_ROLES = (r"consultant|chef de projet|project manager|product owner|freelance|mission"
               r"|analytics engineer|desarrollador|entwickler|programista|data engineer|ingénieur(?:e)? (?:data|de données|big data)|data scientist"
               r"|machine learning|ml engineer|mlops|développeu|developer|devops|architecte"
               r"|intern\b|internship|trainee|working student|werkstudent|praktik"
               r"|stage|stagiair|alternan|apprenti|prácticas|becari|staż|praktyk")

# Languages an offer can ask for: name -> how it is written (English or local word).
LANGUAGES = {
    "german": r"german|deutsch\w*|allemand",
    "dutch": r"dutch|nederlands\w*|néerlandais",
    "polish": r"polish|polski\w*|język\w* polski\w*|polonais",
    "spanish": r"spanish|español|castellano|espagnol",
    "french": r"french|français|francés|französisch|frans|francuski",
    "english": r"english|englisch|inglés|engels|angielski",
}
# Words that turn a language mention into a requirement (EN, DE, NL, PL, ES, FR).
REQUIRED_WORDS = (r"fluent|native|required|must|mandatory|essential|proficien|business level"
                  r"|fließend|verhandlungssicher|sehr gute|vloeiend|uitstekend|biegł|wymagan"
                  r"|nativo|imprescindible|requisito|exigé|obligatoire|courant|indispensable|requis|\b[BC][12]\b")
FRENCH_WORDS = {"le", "la", "les", "des", "du", "de", "et", "pour", "vous", "nous", "avec",
                "un", "une", "en", "au", "aux", "ans", "sur", "dans", "votre", "notre"}
ENGLISH_WORDS = {"the", "and", "you", "with", "our", "for", "will", "are", "your", "of", "to", "we"}
# -----------------------------------------------------------------------------

DATA = Path(__file__).parent / "data"
DB_PATH = DATA / "jobs.db"
MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"
TOP_CHUNKS = 3

SENIOR_WORDS = r"\b(senior|lead|principal|head of|manager|expert|confirmé|confirmée|erfahren\w*)\b"
JUNIOR_WORDS = r"\b(junior|débutant|débutante|jeune diplômé|jeune diplômée|graduate|entry level)\b"
YEARS_PATTERN = r"(\d{1,2})\s*\+?\s*(?:ans?|années?|years?|yrs|jahre\w*|jaar|años|lat)\b"


def read_cv():
    pdf, txt = DATA / "cv.pdf", DATA / "cv.txt"
    if pdf.exists():
        from pypdf import PdfReader
        return "\n".join(page.extract_text() or "" for page in PdfReader(pdf).pages)
    if txt.exists():
        return txt.read_text(encoding="utf-8")
    raise SystemExit("No CV found: put your CV in data/cv.pdf (or data/cv.txt).")


def split_cv(text):
    """Cut the CV into chunks of about 300 characters (one bullet or a few lines).
    The model only reads ~128 words at a time, so one big block would be cut off."""
    parts = re.split(r"\n\s*\n|•", text)
    chunks, current = [], ""
    for part in (p.strip().replace("\n", " ") for p in parts):
        if not part:
            continue
        if len(current) + len(part) < 300:
            current = f"{current} {part}".strip()
        else:
            if current:
                chunks.append(current)
            current = part
    if current:
        chunks.append(current)
    return [c for c in chunks if len(c) > 40]


def find_skills(text):
    found = set()
    for skill, pattern in SKILLS.items():
        # the lookarounds stop "R" from matching inside "Power" or "R&D"
        if re.search(rf"(?<![\w-])(?:{pattern})(?![\w&-])", text, re.IGNORECASE):
            found.add(skill)
    return found


def required_years(text):
    """Guess the years of experience an offer asks for. None = not stated."""
    years = [int(y) for y in re.findall(YEARS_PATTERN, text, re.IGNORECASE) if 0 < int(y) <= 15]
    if years:
        return min(years)
    if re.search(SENIOR_WORDS, text, re.IGNORECASE):
        return 5
    if re.search(JUNIOR_WORDS, text, re.IGNORECASE):
        return 0
    return None


def language_check(text):
    """Return (ok, reason). Not ok if the offer is not in English/French,
    or names a language you do not speak (German, Dutch, Polish, Spanish)."""
    words = re.findall(r"[a-zà-ÿ]+", text.lower())
    english_share = sum(w in ENGLISH_WORDS for w in words) / max(len(words), 1)
    french_share = sum(w in FRENCH_WORDS for w in words) / max(len(words), 1)
    if english_share < 0.04 and french_share < 0.04:
        return False, "offer not in English or French"
    note = ""
    for language, pattern in LANGUAGES.items():
        if language in MY_LANGUAGES:
            continue
        for m in re.finditer(rf"\b(?:{pattern})\b", text, re.IGNORECASE):
            # look 40 characters around the language name for a "required" word
            window = text[max(0, m.start() - 40): m.end() + 40]
            if re.search(REQUIRED_WORDS, window, re.IGNORECASE):
                return False, f"{language} required"
            note = f"{language} mentioned"       # e.g. "Dutch is a plus": no penalty
    return True, note


def title_score(title):
    if re.search(SENIOR_WORDS, title, re.IGNORECASE):
        return 40.0                      # "Senior Data Analyst": right job, too senior for now
    if re.search(TARGET_TITLES, title, re.IGNORECASE):
        return 100.0
    if re.search(ANALYST_WORDS, title, re.IGNORECASE):
        return 60.0
    return 20.0


def experience_score(needed):
    if needed is None:
        return 70.0                       # unknown: neutral, slightly positive
    gap = needed - MY_YEARS
    return 100.0 if gap <= 0 else max(0.0, 100.0 - 25.0 * gap)  # -25 points per missing year


def print_top(con, heading, where, limit, params=()):
    print(f"\n{heading}  (score = meaning / title / stack / experience):")
    query = f"""SELECT s.score, s.meaning_score, s.title_score, s.stack_score,
                       s.experience_score, s.years_required, j.title, j.company, j.country,
                       s.language_issue, s.skills_missing
                FROM scores s JOIN jobs j ON j.id = s.job_id
                {where} ORDER BY s.score DESC LIMIT {limit}"""
    for score, m, ti, st, ex, yrs, title, company, country, lang, missing in con.execute(query, params):
        notes = [f"{yrs} yrs asked" if yrs is not None else "yrs not stated"]
        if lang:
            notes.append(lang)
        if missing:
            notes.append(f"missing: {missing}")
        print(f" {score:5.1f}  ({m:.0f}/{ti:.0f}/{st:.0f}/{ex:.0f})  [{country}] {title}"
              f" | {company or '?'}  ({'; '.join(notes)})")


def main():
    cv_text = read_cv()
    chunks = split_cv(cv_text)
    cv_skills = find_skills(cv_text)
    print(f"CV: {len(chunks)} chunks, {MY_YEARS} years, skills: {', '.join(sorted(cv_skills))}")

    con = sqlite3.connect(DB_PATH)
    con.execute("DROP TABLE IF EXISTS scores")   # scores are recomputed from scratch each run
    con.execute("""
        CREATE TABLE scores (
            job_id           TEXT PRIMARY KEY REFERENCES jobs(id),
            score            REAL,     -- final weighted score, 0 to 100
            meaning_score    REAL,
            title_score      REAL,
            stack_score      REAL,
            experience_score REAL,
            years_required   INTEGER,  -- NULL when the offer does not say
            other_role       INTEGER,  -- 1 when the title is not a data analyst job
            language_issue   TEXT,     -- "german required" (penalised) or "dutch mentioned" (note)
            skills_matched   TEXT,     -- in the offer AND in the CV
            skills_missing   TEXT,     -- in the offer but NOT in the CV
            scored_at        TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
    jobs = con.execute("SELECT id, title, description FROM jobs").fetchall()
    if not jobs:
        raise SystemExit("No offers in the database: run collect_jobs.py first.")

    from sentence_transformers import SentenceTransformer   # imported here: it is slow to load
    print(f"Loading the model {MODEL_NAME} (downloaded once, ~500 MB)...")
    model = SentenceTransformer(MODEL_NAME)
    cv_vectors = model.encode(chunks, normalize_embeddings=True)
    job_texts = [f"{title}. {description or ''}" for _, title, description in jobs]
    job_vectors = model.encode(job_texts, normalize_embeddings=True, show_progress_bar=True)

    # Vectors are normalised, so a dot product = cosine similarity.
    similarities = job_vectors @ cv_vectors.T   # one row per offer, one column per CV chunk
    for (job_id, title, _), row, text in zip(jobs, similarities, job_texts):
        best = sorted(row, reverse=True)[:TOP_CHUNKS]
        # cosine is usually between 0.1 and 0.8: stretch that range to 0-100
        meaning = min(100.0, max(0.0, (float(sum(best) / len(best)) - 0.1) / 0.7 * 100))

        job_skills = find_skills(text)
        matched, missing = job_skills & cv_skills, job_skills - cv_skills
        if job_skills:
            coverage = len(matched) / len(job_skills)       # do you have what they ask?
            depth = min(1.0, len(matched) / CORE_TOOLS)     # do they use several of your tools?
            stack = 100 * (0.5 * coverage + 0.5 * depth)
        else:
            stack = 20.0                                    # no tool named: probably not a data job
        title_fit = title_score(title or "")

        needed = required_years(text)
        experience = experience_score(needed)

        final = (WEIGHTS["meaning"] * meaning + WEIGHTS["title"] * title_fit
                 + WEIGHTS["stack"] * stack + WEIGHTS["experience"] * experience)
        other_role = bool(re.search(OTHER_ROLES, title or "", re.IGNORECASE))
        if other_role:
            final *= 0.5
        language_ok, language_issue = language_check(text)
        if not language_ok:
            final *= 0.7                 # language_issue keeps the reason, or a note
        con.execute(
            "INSERT INTO scores (job_id, score, meaning_score, title_score, stack_score,"
            " experience_score, years_required, other_role, language_issue, skills_matched,"
            " skills_missing) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (job_id, round(final, 1), round(meaning, 1), title_fit, round(stack, 1), experience,
             needed, int(other_role), language_issue, ", ".join(sorted(matched)), ", ".join(sorted(missing))),
        )
    # Shortlist: each good offer is added once to the applications table,
    # which will track what you do with it (to_review -> applied -> interview...).
    con.execute("""
        CREATE TABLE IF NOT EXISTS applications (
            job_id     TEXT PRIMARY KEY REFERENCES jobs(id),
            status     TEXT DEFAULT 'to_review',  -- to_review, applied, skipped, interview, offer, rejected
            score      REAL,                      -- score when shortlisted (kept to measure it later)
            added_at   TEXT DEFAULT CURRENT_TIMESTAMP,
            applied_at TEXT,
            notes      TEXT,
            emailed_at TEXT                       -- when the offer was sent in the morning e-mail
        )""")
    if "emailed_at" not in [row[1] for row in con.execute("PRAGMA table_info(applications)")]:
        con.execute("ALTER TABLE applications ADD COLUMN emailed_at TEXT")
    # Offers not e-mailed yet that are now below the threshold leave the shortlist,
    # so raising MIN_SCORE also cleans up the old shortlist.
    removed = con.execute("""
        DELETE FROM applications
        WHERE status = 'to_review' AND score < ? AND emailed_at IS NULL""",
        (MIN_SCORE,)).rowcount
    new = con.execute("""
        INSERT OR IGNORE INTO applications (job_id, score)
        SELECT job_id, score FROM scores WHERE score >= ?""", (MIN_SCORE,)).rowcount
    con.commit()
    waiting = con.execute("SELECT COUNT(*) FROM applications WHERE status = 'to_review'").fetchone()[0]
    print("\nScore distribution (to choose MIN_SCORE):")
    for bucket, n in con.execute("""
            SELECT CAST(score / 10 AS INT) * 10 AS bucket, COUNT(*) FROM scores
            WHERE score >= 40 GROUP BY bucket ORDER BY bucket DESC"""):
        print(f"  {bucket}-{bucket + 9}: {n} offers")
    print(f"\nShortlist: {new} new offers at {MIN_SCORE}+, {removed} removed below it; "
          f"{waiting} waiting for your review.")

    print_top(con, "Top 10 offers, all countries", "", 10)
    for (country,) in con.execute("SELECT DISTINCT country FROM jobs ORDER BY country").fetchall():
        print_top(con, f"Top 3 in {country}", "WHERE j.country = ?", 3, (country,))
    con.close()


if __name__ == "__main__":
    main()
