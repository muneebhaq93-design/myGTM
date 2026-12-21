# My GTM

A personal tool for a job search in GTM / RevOps. It finds small companies (20-100 people,
ideally 20-30) in the US, UK, English-speaking EU, Canada and UAE/GCC that are hiring for
GTM roles or recently raised money, helps research their founders, and tracks warm
engagement on LinkedIn in a Streamlit dashboard.

## Hard rules
- **Never scrape or fetch linkedin.com**, not even the owner's profile. No LinkedIn APIs,
  cookies, browser automation, or third-party LinkedIn scrapers. LinkedIn URLs are only
  stored when the owner pastes them; otherwise show a Google search link (gtm/linkedin.py).
- **Free only.** No paid APIs or SaaS. Free public sources: Greenhouse/Lever/Ashby public job
  board JSON, RSS feeds, company websites, press releases. Do not add API keys.
- All LinkedIn actions (follow, comment, connect, message) are done by the owner by hand.
  The tool only researches, suggests, and reminds.

## Layout
- `gtm/db.py` SQLite schema and helpers (data/pipeline.db, not committed)
- `gtm/sources/ats.py` job board fetchers; `gtm/sources/funding.py` funding RSS parser
- `gtm/scoring.py` 0-100 score; `gtm/pipeline.py` loads companies + next best actions; `gtm/cli.py` commands (`python -m gtm --help`)
- `app.py` Streamlit entry point (sidebar menu); `pages/` one file per page; `gtm/ui.py` shared look
- `.streamlit/config.toml` theme colours; `config.yaml` keywords, regions, job board slugs, feeds
- `.claude/commands/research.md` the /research command for founder engagement briefs

## Commands
- Install: `python -m pip install -r requirements.txt`
- Tests: `python -m pytest -q`
- Dashboard: `streamlit run app.py`

## Style
Keep it simple and readable; the owner is learning. Explain changes in plain language.
