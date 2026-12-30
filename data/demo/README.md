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
| `profiles.yaml` | the two demo profiles (agency owners, SaaS founders): copies of the example profile with one company type each; every company goes to the profile of its type |
| `people.csv` | decision makers; `added_days_ago` empty = waiting for "Find new people"; `request_sent_hours_ago` = a request sent that many hours ago (for the 24-hour counter) |
| `signals.csv` | dated reasons to reach out (funding, hiring, news...) |
| `research.csv` | public facts saved for ice breakers (made up) |
| `icebreakers.csv` | ice breakers already written for two people |
