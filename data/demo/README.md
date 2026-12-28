# Demo dataset (made up)

Everything in this folder is invented for demo mode: the companies, people, signals and
ice breakers do not exist. Domains end in `example.com` (reserved for examples), nobody has
an email address or a LinkedIn link, and every name is obviously fake.

Build a fresh demo database and open the dashboard with:

    python -m gtm demo

It writes to `data/demo/run/` (ignored by git) and never touches your real `data/pipeline.db`.
Dates are stored as "days ago", so the demo always looks fresh.

| File | What it holds |
|---|---|
| `companies.csv` | 25 companies: GTM agencies and small US SaaS companies |
| `people.csv` | decision makers; `added_days_ago` empty = waiting for "Find new people" |
| `signals.csv` | dated reasons to reach out (funding, hiring, news...) |
| `research.csv` | public facts saved for ice breakers (made up) |
| `icebreakers.csv` | ice breakers already written for two people |
