# My GTM

A free, Clay-style table for growing the owner's LinkedIn network with the right people.
Two target types only: (1) owners/founders of GTM, outbound, Clay and B2B marketing agencies,
any country; (2) US SaaS founders, under 50 people, funded or bootstrapped. Discovery is
company-first, outreach is person-first: 20 new people join a permanent list each day
(never removed, only marked Skip). Every enriched fact keeps its source URL and a
code-set confidence label.

## Hard rules
- **Never scrape or fetch linkedin.com**, not even the owner's profile. No LinkedIn APIs,
  cookies, browser automation, or third-party LinkedIn scrapers. LinkedIn URLs are only
  stored when the owner pastes them; otherwise show a Google search link (gtm/linkedin.py).
- **Free only.** No paid APIs or SaaS. Free public sources: Greenhouse/Lever/Ashby public job
  board JSON, RSS feeds, company websites, press releases. Do not add API keys.
- All LinkedIn actions (follow, comment, connect, message) are done by the owner by hand.
  The tool only researches, suggests, and reminds.

## Layout
- `gtm/db.py` SQLite schema (companies, people, signals, facts, history) and helpers (data/pipeline.db, not committed)
- `gtm/importer.py` CSV/old-data import; `gtm/migrate.py` one-time upgrade from the job-hunt layout
- `gtm/clean.py` plain-code rules (headcount ranges, country, signal date check)
- `gtm/sources/ats.py` job board fetchers; `gtm/sources/funding.py` funding RSS parser; `gtm/sources/pages.py` source publish dates
- `gtm/queries.py` the lists and numbers pages show (tested without Streamlit)
- `gtm/cli.py` commands (`python -m gtm --help`)
- `app.py` Streamlit entry point (sidebar menu); `views/` one file per page; `gtm/ui.py` shared look
- `HOW_IT_WORKS.md` plain-language guide, updated with every page
- `.streamlit/config.toml` theme colours; `config.yaml` keywords, regions, job board slugs, feeds

## Engine rules (Step 4 must follow these)
- **Headcount** is always a number ("12") or a range (1-10, 11-50, 51-200, 201-500, 501-1000,
  1001+), via `clean.normalize_headcount`. Guesses get low confidence; the original wording is
  kept as a `headcount_as_found` fact.
- **Signal date check:** every new signal is checked with `pages.source_date` +
  `clean.check_signal_date`. If the source is unreachable, has no date, or its date is more than
  one month from the date the signal claims, the signal is **low** confidence and the reason is
  saved in `signals.date_check`. (`python -m gtm check-dates` re-checks all signals.)
- **Confidence** (facts): 2+ different sources agree = high, one source = medium, our own
  inference = low. Set by code only, never AI.
- **date_added** is the one date for a person: the day they joined the Today list.
- **Daily run, no approval step:** new people go straight to Today. Each run adds **up to 20**
  new people, ranked by score, stamped with today's date. Extra people found that day are kept
  with an empty date_added and can fill a later day. A slot freed during the day (someone marked
  "Not a fit") is **never refilled**.
- **Skipped people:** "Not a fit" sets status Skip plus an optional `skip_reason` (Wrong size,
  Wrong region, Not GTM, Inactive, Other). The engine must **never suggest a skipped person
  again**: `add_person` refuses duplicates, and the daily run must never put a Skip person on
  Today. Skipped people stay in the database; the People page can restore them.

## Commands
- Install: `python -m pip install -r requirements.txt`
- Tests: `python -m pytest -q`
- Dashboard: `streamlit run app.py`

## Style
Keep it simple and readable; the owner is learning. Explain changes in plain language.
