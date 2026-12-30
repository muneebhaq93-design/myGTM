# My GTM

**My GTM is a free tool that finds the right people to network with on LinkedIn each day, based on
fresh signals (hiring, funding, news), built with Claude Code.**
It works like a Clay-style table for one person: describe who you want to meet, and every day it
hands you a short list of decision makers with a dated reason to reach out now.

![Today page](docs/screenshot-today.png)

## Who it's for

Anyone going to market by networking with their ICP (ideal customer profile):

- **Job seekers** who want to meet founders and hiring leaders before a role is posted
- **Freelancers and service providers** looking for clients who just raised, hired or launched
- **Writers, developers and consultants** building a network in a niche

Nothing about one person's ICP is hard-coded. Who you target lives in a profile you edit on the
**Define ICP** page; the example profile targets GTM agencies and small US SaaS companies.
Keep several profiles (say, agency owners and SaaS founders): each one is its own workspace.

## Why it's different

- **Zero spend.** It runs on your own Claude plan (through Claude Code) and free sources, plus
  Tavily's free tier (1,000 credits a month). Anything that may spend a credit says so first, and
  there's always a free way.
- **Signal-based.** Every person comes with a dated reason to reach out (raised money, hiring,
  launched something, in the news). No real date on the source means no signal, and fresher
  signals score higher.
- **No LinkedIn scraping.** It never opens or fetches linkedin.com, uses no LinkedIn APIs,
  cookies or browser automation. It shows a Google search link instead.
- **A human sends every message.** The tool researches, suggests and reminds. You connect,
  comment and message by hand.
- **Every fact has a source.** Each enriched fact keeps its link and a confidence label
  (high / medium / low) set by plain rules, never by AI.

## Features (built and working today)

| Feature | What it does |
|---|---|
| **Setup page** | Checks that Claude Code is installed and signed in, saves your free keys to `.env` and tests each one |
| **Define ICP** | Sales Navigator-style filters (size, regions, industry, funding stage, raised in the last X months, hiring now, founded year, tech stack, seniority, function). Describe your ICP in plain English and Claude fills the filters; you adjust them |
| **About me** | Six short fields (what you do, what you want, topics, topics to stay away from, proof, tone); "Fill with Claude" drafts them |
| **Signal library** | Every signal and source the tool can really fetch, with how fresh it must be and how many points it's worth. Claude suggests which to tick for your ICP |
| **Profiles = workspaces** | Each profile has its own companies, people, signals, scores, finders and Today. A switcher at the top of the sidebar changes profile on every page; **+ New profile** creates an empty workspace. A company that clearly belongs to another group (e.g. SaaS in an agency profile) is not added and goes on a "Skipped: wrong group" list. Nobody you contacted or marked Not a fit in one profile is ever added in another |
| **All profiles** | A read-only overview: numbers per profile side by side with a total (people, to connect, request sent, connected, in conversation), the shared connection counter, and every follow-up due today, tagged by profile |
| **Find new people** | One button per profile adds up to its `people_per_run` (default 10) new decision makers to Today, best score first: queued people first (free), new searches only when the queue is empty. It says beforehand whether it may spend Tavily credits, and shows "Added today · Queued · Tavily credits left" |
| **Sources page** | Per profile: paste a directory page (for Clutch, G2, HubSpot: names and websites are picked out of the text, the directory is never fetched); **Discover sources** with Claude Code and web search (readable ones become finders, the rest paste sources; never LinkedIn); **Find founders for saved agencies with nobody** (10 per press, 1 credit each, said first); and every source with the companies and people it produced |
| **Agency directories** | Clay, Smartlead (cards name the founder), Instantly and Apollo partner directories: free, read at most weekly with a pause between requests, one company per agency across directories |
| **Credits only where they pay off** | Country, size and the other filters are checked after the free steps and before any Tavily search; news is searched only once a company has a decision maker, and only real news counts. A run log shows every company's credits and why |
| **24-hour connection counter** | "Connections sent in the last 24 hours: 7 / 20 (Agencies 3 · SaaS 4)", across every profile (one LinkedIn account), on a rolling 24 hours. Amber from 15, red at 20 with "Next free slot at…", and a confirm step before marking more. The limit is in `config.yaml` |
| **Today** | The people added today, follow-ups due, and earlier people you haven't contacted yet, for the chosen profile |
| **People** | Your permanent list: status, notes, follow-up dates, history and sources for each person |
| **Companies** | Every company found, with its score, signals, facts and people |
| **Not a fit** | One click with a reason (wrong size, wrong region...). That person is never suggested again |
| **Ice breakers** | For one person at a time: gathers public facts (company pages, web search, saved signals), then Claude writes 3-5 ice breakers from your About me angle. Each one cites its source, and plain-code checks drop any line with a number or name that isn't in its fact |
| **Demo mode** | `python -m gtm demo` opens the dashboard on a made-up dataset with two profiles (agency owners and SaaS founders) and a few logged connection requests |

### Screenshots

All taken in demo mode: every company and person is made up.

| Today: new people | People | Companies |
|---|---|---|
| ![Today: new people](docs/screenshot-today-new.png) | ![People](docs/screenshot-people.png) | ![Companies](docs/screenshot-companies.png) |

| Define ICP | Define ICP: About me and company filters | Define ICP: person filters and signals |
|---|---|---|
| ![Define ICP](docs/screenshot-define-icp.png) | ![About me and company filters](docs/screenshot-define-icp-filters.png) | ![Person filters and signals](docs/screenshot-define-icp-signals.png) |

| Ice breakers | Setup |
|---|---|
| ![Ice breakers](docs/screenshot-icebreakers.png) | ![Setup](docs/screenshot-setup.png) |

## Quick start (Windows)

1. **Install Python 3.13** from [python.org](https://www.python.org/downloads/) and tick
   "Add Python to PATH". Install [Git](https://git-scm.com/download/win) too.
2. **Get the code and install what it needs** (in PowerShell):
   ```powershell
   git clone https://github.com/muneebhaqGTM/myGTM.git
   cd myGTM
   python -m pip install -r requirements.txt
   ```
3. **Try the demo**. This builds a made-up dataset and opens the dashboard in your browser:
   ```powershell
   python -m gtm demo
   ```
   Every company and person in it is invented. Nothing is searched and no key is needed.
   Press `Ctrl+C` in PowerShell to stop it.
4. **Use it for real**:
   ```powershell
   streamlit run app.py
   ```
   The **Setup** page opens first. It checks [Claude Code](https://claude.com/claude-code)
   (needed for "Fill with Claude" and ice breakers) and saves your free keys to `.env`. Tavily is
   recommended; an SEC contact email and a UK Companies House key are optional. Then go to
   **Define ICP** to say who you want to meet (**+ New profile**, from a goal preset or a copy of
   the example), and press **Find new people** on Today. Make a second profile the same way and
   switch between them with the **Profile** box at the top of the sidebar.
5. **Start it with a double-click** next time: open the `myGTM` folder and double-click
   `Start My GTM.bat`. It starts the dashboard and opens your browser (if it's already running,
   it just opens the browser). Keep its window open while you use My GTM; close it to stop.
   For a Desktop shortcut, right-click the file, choose **Show more options > Send to > Desktop
   (create shortcut)**, and rename the shortcut "My GTM".

## Free data sources and their limits

| Source | What it gives | Key | Limit |
|---|---|---|---|
| Greenhouse, Lever, Ashby job boards | Open roles with their publish date (hiring signal) | none | Public JSON; only boards that match the company are used |
| Funding news RSS (TechCrunch, tech.eu and others) | Companies that just raised, with the date | none | Only what the feeds publish |
| SEC EDGAR Form D | US companies that filed a raise, with executive officers | your contact email | SEC fair-access rules (a contact email, polite request rate) |
| Y Combinator company list | YC startups, batch, team size | none | Public list |
| Hacker News "Who is hiring" | Startups hiring this month | none | Monthly thread |
| Clay and HubSpot partner directories | Agencies by specialism | none / Tavily | HubSpot uses up to 4 Tavily credits per run |
| UK Companies House | Incorporations and director changes | free key | Only needed for UK targets |
| OpenStreetMap (Overpass) | Local businesses and new openings | none | Fair use; data © OpenStreetMap contributors |
| Company websites | About, Team, Blog and Careers pages, tools used | none | Read politely, never linkedin.com |
| Tavily web search | People, news, interviews, podcasts | free key | 1,000 credits a month; capped per run and per ice breaker (3) |
| Claude (via Claude Code) | Filling filters, About me and ice breakers | your plan | Your plan's usage limit. It says "try again later" instead of failing |

## How it works

1. **Profile.** Each ICP profile (`profiles/*.yaml`) says which companies, regions, sizes, titles,
   signals and finders count, and is its own workspace: everything saved carries its profile id.
2. **Discover.** The engine (`gtm/engine.py`) reads the free sources, keeps only companies that
   fit, and never adds the same company twice (same domain or name).
3. **Enrich and score.** Company pages, job boards and filings add facts and dated signals. Each
   company gets a 0-100 score from its fit and how fresh its signals are.
4. **People.** It keeps only decision makers by a title from a source, at most 2 per company,
   best title first. It never guesses an email.
5. **Today.** "Find new people" adds up to the profile's `people_per_run` of them, and you take it
   from there. The 24-hour counter keeps you inside your LinkedIn limit across every profile.

The plain-language guide to every page and rule is in [HOW_IT_WORKS.md](HOW_IT_WORKS.md), and the
build story is in [BUILD_LOG.md](BUILD_LOG.md). Tests: `python -m pytest -q`. They use fake
answers only and never touch the internet, your keys, Claude or your real database.

<details>
<summary>All commands</summary>

```powershell
python -m gtm demo                   # made-up data, opens the dashboard (--build-only: just build it)
python -m gtm discover               # the engine: find companies, people and fresh signals
python -m gtm discover --no-search   # the same, spending no Tavily credits
python -m gtm add-daily              # new people join the active profile's Today (the "Find new people" button)
python -m gtm icebreaker "Jane Doe"  # ice breakers for one person (--no-search, --refresh)
python -m gtm people                 # people, newest first (shows each person's id)
python -m gtm delete-person 12       # delete a person and everything about them
python -m gtm list                   # companies
python -m gtm add-company "Acme" --type agency --country UK --headcount 12
python -m gtm add-person "Acme" "Jane Doe" --role Founder
python -m gtm import-csv my.csv      # import companies and founders from a CSV
python -m gtm export-csv             # people, for Google Sheets
python -m gtm check-keys             # test each free key in .env with one cheap call
python -m gtm check-dates            # check each signal's date against its source page
python -m gtm rescore                # score every company again with the active profile
python -m gtm recheck-rejected --profile my-profile.yaml   # look again (free) at companies rejected for their country
python -m gtm recheck-news           # saved "news" that is not news (asks first)
python -m gtm recheck-people         # fix titles, missed decision makers, solo consultants (free, asks first)
python -m gtm recheck-hiring         # remove job-ad signals whose job page is gone
python -m gtm tidy-people            # people who aren't decision makers or over the limit (asks first)
python -m gtm remove-funds           # remove SEC Form D funds and property companies (asks first)
python -m gtm profiles               # saved ICP profiles (* = active), with people per profile
python -m gtm split-profile old.yaml --into agency=a.yaml --into saas=s.yaml   # split by type (--yes to do it)
python -m gtm show-profile           # what the active profile says, and any problems
python -m gtm use-profile my-file.yaml
python -m gtm new-profile "SEO for dentists" --goal service_provider
```
</details>

## Personal data and GDPR

- **Only what outreach needs**: a person's name, role, company, the public signals and facts
  behind them (each with its source), a LinkedIn link only if you paste it, and your own notes.
  It never collects or guesses emails or phone numbers.
- **It stays on your computer** in one file, `data/pipeline.db`, which git ignores. Your keys
  (`.env`) and your own profiles are ignored too.
- **Delete anyone on request**: the **Delete this person** button on the People page, or
  `python -m gtm delete-person <id>`, removes them with their notes, facts, research, ice
  breakers and history.
- **You're responsible for your own lawful basis** (for example, legitimate interest under
  GDPR) for keeping and using data about the people you contact, and for following LinkedIn's
  terms when you contact them.

## Roadmap

- Fine-tuning: better scoring, signal weights and ice breaker quality from real use
- UI polish: faster pages, clearer layouts and small quality-of-life fixes

## Credits

Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available
under the Open Database License (ODbL), read through the free Overpass API.

## About

Built by Muneeb Haq with [Claude Code](https://claude.com/claude-code):
[linkedin.com/in/muneeb-haq-gtm](https://www.linkedin.com/in/muneeb-haq-gtm/)

Licensed under the [MIT License](LICENSE).
