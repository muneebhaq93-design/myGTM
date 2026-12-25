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

## Install

1. **Install Python 3.11 or newer** from [python.org](https://www.python.org/downloads/)
   (on Windows, tick "Add Python to PATH").
2. **Get the code**:
   ```powershell
   git clone https://github.com/muneebhaq93-design/myGTM.git my-gtm
   cd my-gtm
   ```
3. **Install what it needs**:
   ```powershell
   python -m pip install -r requirements.txt
   ```
4. **Start it**:
   ```powershell
   streamlit run app.py
   ```
5. The **Setup** page opens and does the rest: it checks Claude Code, saves your free keys to
   `.env` (Tavily recommended; SEC email and Companies House optional) and tests them. Then
   **Define ICP** helps you say who you want to meet.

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
python -m gtm discover --no-search   # the same, spending no Tavily credits
python -m gtm remove-funds           # remove SEC Form D funds and property companies (asks first)
python -m gtm tidy-people            # people who aren't decision makers or over 2 per company (asks first)
python -m gtm add-daily              # up to 20 new people join Today (the "Find new people" button)
python -m gtm icebreaker "Jane Doe" # ice breakers for one person (--no-search, --refresh)
python -m gtm check-keys             # test each free key in .env with one cheap call
python -m gtm rescore                # score every company again with the active profile
python -m gtm recheck-hiring         # remove job-ad signals whose job page is gone
python -m gtm profiles               # saved ICP profiles (* = active)
python -m gtm show-profile           # what the active profile says, and any problems
python -m gtm use-profile my-file.yaml
python -m gtm new-profile "SEO for dentists" --goal service_provider
python -m pytest -q                  # run tests
```

Free keys (optional) go in `.env`: the Setup page saves them for you, or copy `.env.example`
and fill in Tavily, your SEC contact email and (only for UK targets) Companies House. A
missing key just skips that source. Anything that may spend Tavily credits says so before it
runs.

## Credits

Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available
under the Open Database License (ODbL). My GTM reads it through the free Overpass API.

## Privacy (GDPR)

My GTM keeps only what outreach needs: a person's name, role, company, a LinkedIn link,
the public signals and facts behind them (with sources), and your own notes. It does not
collect emails or phone numbers and never guesses them. All data stays in one file on your
computer (`data/pipeline.db`), which is never committed to git. If someone asks to be
removed, delete them with the "Delete this person" button or
`python -m gtm delete-person <id>`; this removes their notes, facts and history too.
