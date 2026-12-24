# My GTM

A free, Clay-style table for going to market as one person: growing your LinkedIn network
with your ICP. It works for job seekers, freelancers, service providers, writers and
developers. Discovery is company-first; outreach is person-first.

1. **Describe your ICP** in a profile (`profiles/*.yaml`): which companies, regions, sizes,
   decision-maker titles and signals count. Several profiles can be saved, one is active.
   The shipped example is a job seeker's: GTM / outbound / Clay / B2B marketing agencies
   (any country) and US SaaS companies under 50 people.
2. **Enrich** them from free public sources. Every fact keeps its source link and a
   confidence label (high / medium / low, set by simple rules, not AI).
3. **Find people** (founders, CEOs, owners) and **signals** (funding, hiring, news...).
4. Every day, **20 new people** join a permanent, growing list. You send connection
   requests by hand, and for the few you want to talk to you can generate ice breakers.

It never scrapes or fetches LinkedIn. You do every LinkedIn action yourself.

## Quick start (Windows PowerShell)

```powershell
python -m pip install -r requirements.txt
python -m gtm import-csv data/seed_companies.csv
streamlit run app.py
```

## Commands

```powershell
python -m gtm fetch-funding          # read funding news feeds in config.yaml
python -m gtm fetch-jobs             # check job boards listed in config.yaml
python -m gtm check-dates            # check each signal's date against its source page
python -m gtm add-company "Acme" --type agency --country UK --headcount 12
python -m gtm add-person "Acme" "Jane Doe" --role Founder
python -m gtm list                   # companies
python -m gtm people                 # people, newest first (shows each person's id)
python -m gtm delete-person 12       # delete a person and everything about them
python -m gtm export-csv             # people, for Google Sheets
python -m gtm discover               # the engine: find companies, people and fresh signals
python -m gtm rescore                # score every company again with the active profile
python -m gtm recheck-hiring         # remove job-ad signals whose job page is gone
python -m gtm profiles               # saved ICP profiles (* = active)
python -m gtm show-profile           # what the active profile says, and any problems
python -m gtm use-profile my-file.yaml
python -m gtm new-profile "SEO for dentists" --goal service_provider
python -m pytest -q                  # run tests
```

Free keys (optional) go in `.env`: copy `.env.example` and fill in Tavily, Companies House
and your SEC contact email. A missing key just skips that source.

## Privacy (GDPR)

My GTM keeps only what outreach needs: a person's name, role, company, a LinkedIn link,
the public signals and facts behind them (with sources), and your own notes. It does not
collect emails or phone numbers and never guesses them. All data stays in one file on your
computer (`data/pipeline.db`), which is never committed to git. If someone asks to be
removed, delete them with the "Delete this person" button or
`python -m gtm delete-person <id>`; this removes their notes, facts and history too.
