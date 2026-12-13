# Job Application Assistant

**An automated, explainable job-search pipeline built by a data analyst, for her own job search.**

Every morning it collects fresh data-analyst offers in 5 European countries, scores each one against my CV, drafts a tailored cover letter with an LLM, e-mails me a short list of the best matches, and feeds a Power BI dashboard that measures whether my matching score actually predicts recruiter answers.

> I stay in the loop: the tool ranks and prepares, **I read, adjust and apply myself**. Nothing is sent to employers automatically.

![Dashboard](docs/dashboard_funnel.png)

---

## Why this project

Applying abroad as a junior means reading hundreds of offers in several languages. I wanted to spend my time on the 15 offers that fit me best each day, and to **measure** my search like a data analyst would: a funnel, conversion rates, and a check of my own model against real outcomes.

## What it does

| Step | Script | What happens |
|---|---|---|
| 1. Collect | `collect_jobs.py` | Calls the Adzuna API for France, Germany, Spain, Poland and the Netherlands. Only offers published in the last 48 h. Retries with exponential backoff, never logs the API key. |
| 2. Score | `match_jobs.py` | Scores each offer from 0 to 100 (see below) and shortlists those at 70+. |
| 3. Draft | `write_letters.py` | Gemini writes a cover letter per shortlisted offer, using only facts from my CV. Contact details are removed before the call. Falls back to a lighter model when the free quota runs out. |
| 4. Notify | `send_digest.py` | Morning e-mail with the top 15 offers: score, missing tools, link and draft letter. |
| 5. Track | `sync_tracker.py` | Excel tracker where I set the status of each application (Applied, Interview, Rejected...). Two-way sync with the database, never overwrites my input. |
| 6. Measure | `export_powerbi.py` + `dashboard/` | CSV export and a Power BI project (TMDL + PBIR): funnel, response rate by score band, market view. |
| Orchestrate | `run_daily.py` | Runs everything in order, isolates failures, writes a daily log. Scheduled with Windows Task Scheduler. |

```mermaid
flowchart LR
    A[Adzuna API<br/>5 countries] --> B[(SQLite<br/>jobs.db)]
    B --> C[Scoring<br/>embeddings + rules]
    C --> D[Shortlist 70+]
    D --> E[Gemini<br/>draft letters]
    E --> F[Morning e-mail<br/>top 15]
    F --> G[Excel tracker<br/>my statuses]
    G --> B
    B --> H[Power BI<br/>dashboard]
```

## How the score works

A single embedding similarity ranked badly (data scientist jobs looked "close" to my CV), so the score is **hybrid and explainable**. Each sub-score is stored separately.

| Sub-score | Weight | Method |
|---|---|---|
| Meaning | 30% | Multilingual sentence embeddings (`paraphrase-multilingual-MiniLM-L12-v2`): cosine similarity between the offer and the 3 closest chunks of my CV. Works across English, French, German, Spanish. |
| Title | 25% | Rules: data/BI/sales analyst titles = 100, other analyst titles = 60, senior/lead = 40, others = 20. |
| Stack | 25% | Tools found in the offer (regex with FR/EN variants): half "do I have what they ask", half "how many of my tools they use". |
| Experience | 20% | Years asked, parsed in 5 languages, compared with my experience. |

Penalties: other jobs (engineer, scientist, consultant, internship...) ×0.5; a required local language I don't speak (e.g. "fließend Deutsch", "fluent Dutch", "C1") ×0.7. A language that is only "a plus" is not penalised.

The threshold (70) was chosen from the **score distribution**, to keep about 15 offers a day.

## Results so far

- **2,742 offers** collected across 5 countries
- **112 shortlisted** (about 4%)
- Most requested tools in the market: Power BI, SQL, Azure, Python — and the tools I lack, ranked: my learning priorities

The key page of the dashboard, *Does my score work?*, compares response and interview rates by score band (70-74, 75-79, 80+). It fills in as I apply.

## Tech stack

Python 3.14 · SQLite · Adzuna API · sentence-transformers · Google Gemini API · Gmail SMTP · openpyxl · Power BI (PBIP: TMDL + PBIR) · Windows Task Scheduler

## Run it yourself

```powershell
git clone https://github.com/MaryemBess/job-application-assistant.git
cd job-application-assistant
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env      # then fill in your own keys
# put your CV in data\cv.pdf and edit the PROFILE section of match_jobs.py
python run_daily.py
```

Keys needed (all free): Adzuna (developer.adzuna.com), Gemini (aistudio.google.com/apikey), a Gmail app password. They live in `.env`, which is git-ignored, as is everything in `data/` (CV, database, letters).

## Design choices

- **Human in the loop.** Automatic mass applications break job boards' terms, and generic applications don't work. The tool saves the search and drafting time; the decision stays mine.
- **Freshness instead of applicant counts.** Applicant counts are only on LinkedIn, which forbids scraping. Offers under 48 h old are the best available proxy.
- **One source of truth.** The SQLite database holds everything; Excel is only an input interface; the e-mail and the letters use the same selection function.
- **Fail soft.** API rate limits, quota limits and a locked Excel file never stop the daily run: each step logs and the next one continues.
- **Privacy.** Contact details are stripped before calling the LLM; secrets and personal data never reach Git.

## Limitations and next steps

- Adzuna only returns the start of each description, so skills mentioned later are missed.
- Rules for titles and languages are hand-written; an LLM classifier could replace them.
- Runs on my laptop; moving it to GitHub Actions would make it fully cloud-based.

---

*Built by Meriam Besrour, Data Analyst — [LinkedIn](https://www.linkedin.com/in/Meriam-Besrour)*
