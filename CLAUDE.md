# My GTM

A free, Clay-style table for how ONE person goes to market by networking with their ICP:
job seekers, freelancers, service providers, writers, developers. Who to target lives in an
ICP profile (`profiles/*.yaml`, one active); **nothing about any one person's ICP is
hard-coded** (no company types, regions, titles or keywords in the code). The shipped example
is the owner's (job seeker): GTM/outbound/Clay/B2B marketing agencies of 5-30 people in the
US, UK, Ireland, Netherlands, Nordics, Canada or UAE, plus US
SaaS founders under 50 people, funded or bootstrapped. Discovery is company-first, outreach is
person-first: new people join a permanent list (never removed, only marked Skip). Every
enriched fact keeps its source URL and a code-set confidence label.

## Hard rules
- **Never scrape or fetch linkedin.com**, not even the owner's profile. No LinkedIn APIs,
  cookies, browser automation, or third-party LinkedIn scrapers. LinkedIn URLs are only
  stored when the owner pastes them; otherwise show a Google search link (gtm/linkedin.py).
  Reading the *snippet text a search engine returns* (e.g. Tavily results that point to
  LinkedIn) is allowed; the linkedin.com page itself is never opened or fetched.
- **Free only.** No paid APIs or SaaS. Free public sources: Greenhouse/Lever/Ashby public job
  board JSON, RSS feeds, company websites, press releases. Free-tier API keys are allowed only
  where a step names them (Tavily, UK Companies House): kept in a `.env` file that git ignores,
  never committed, and if a key is missing that source is skipped with a clear message.
- All LinkedIn actions (follow, comment, connect, message) are done by the owner by hand.
  The tool only researches, suggests, and reminds.
- **Colours live in two places only:** `gtm/ui.py` and `.streamlit/config.toml`. Page files
  (`views/`, `gtm/panels.py`) never contain a colour code; they use `ui.text(..., "muted")`,
  the badge helpers and the `gtm-*` CSS classes, so a rebrand is one file.
- **Tests never touch `data/pipeline.db`**: use a temp database or a copy.

## Layout
- `gtm/db.py` SQLite schema (companies, people, signals, facts, history) and helpers (data/pipeline.db, not committed)
- `gtm/importer.py` CSV/old-data import; `gtm/migrate.py` one-time upgrade from the job-hunt layout
- `gtm/clean.py` plain-code rules (headcount ranges, country, signal date check)
- `gtm/sources/ats.py` job board fetchers; `gtm/sources/funding.py` funding RSS parser; `gtm/sources/pages.py` source publish dates
- `gtm/queries.py` the lists and numbers pages show (tested without Streamlit)
- `gtm/profiles.py` ICP profiles: goal presets, load/save/validate, the active profile;
  `profiles/*.yaml` the saved profiles, `profiles/active.txt` which one is in use
- `gtm/panels.py` detail-panel pieces shared by People and Companies (facts, sources, signals)
- `gtm/cli.py` commands (`python -m gtm --help`)
- `app.py` Streamlit entry point (sidebar menu); `views/` one file per page; `gtm/ui.py` shared look
- `HOW_IT_WORKS.md` plain-language guide, updated with every page
- `.streamlit/config.toml` theme colours; `config.yaml` source settings only (job board slugs, feed URLs)

## Engine rules (Step 4 must follow these)
- **Everything comes from the active ICP profile** (`profiles.active()`): company types with
  their keywords, regions, headcount_min/max and funding; decision-maker titles and areas; hiring
  keywords; exclusions; which signals count with `fresh_days` and `points`; which sources are
  on. Company and person types are the profile's type keys; labels come from the profile.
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

## Ice breaker rules (Step 5 must follow these)
- Runs **only** when the owner presses ▶ on one person (never automatically, never in bulk),
  through `claude -p` with the `/icebreaker` command on the owner's PC and subscription. If the
  usage limit is reached, say "try again later" instead of failing.
- **Gathers public data automatically**; the owner does not have to paste anything:
  - Tavily web search for recent news, interviews and podcasts about the person and company
  - LinkedIn **search-result snippets only** (the text a search returns); never open a
    linkedin.com page
  - the company's About, Team and Blog pages
  - the person's personal site, Substack and public X profile
  - the signals and enrichment already saved in the database
- The pasted LinkedIn text and notes are **optional extra context**, never required.
- Writes 3-5 natural ice breakers. **Each one cites its source** (a link or "saved signal").
  Ice breakers only: no connection notes or messages.

## Commands
- Install: `python -m pip install -r requirements.txt`
- Tests: `python -m pytest -q`
- Dashboard: `streamlit run app.py`

## Style
Keep it simple and readable; the owner is learning. Explain changes in plain language.
