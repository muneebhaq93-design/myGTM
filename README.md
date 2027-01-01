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
**Define ICP** page; the example profile targets GTM agencies and small US SaaS companies, and the
demo also has an SEO freelancer who wants to meet US dental clinic owners (see
[Use it for any niche](#use-it-for-any-niche)). Keep several profiles (say, agency owners and SaaS
founders): each one is its own workspace.

## Why it's different

- **Zero spend.** It runs on your own Claude plan (through Claude Code) and free sources, plus
  Tavily's free tier (1,000 credits a month). Anything that may spend a credit says so first, and
  there's always a free way.
- **Signal-based.** Every person comes with a dated reason to reach out (raised money, hiring,
  launched something, in the news). No real date on the source means no signal, and fresher
  signals score higher.
- **No LinkedIn scraping.** It never opens or fetches linkedin.com, uses no LinkedIn APIs,
  cookies or browser automation. It shows a Google search link instead.
- **It respects every site's rules.** Before reading a site it checks its robots.txt, whether it
  sits behind an anti-bot wall, and whether its terms forbid automated access. A site that says no
  is never read: you paste its page instead. Requests are polite (a pause between them, a site's
  own Crawl-delay kept, lists cached for a week).
- **A human sends every message.** The tool researches, suggests and reminds. You connect,
  comment and message by hand.
- **Every fact has a source.** Each enriched fact keeps its link and a confidence label
  (high / medium / low) set by plain rules, never by AI.

## Features (built and working today)

| Feature | What it does |
|---|---|
| **Getting started** | A new user sees four steps with a tick for each one done: Setup, Define ICP, Sources, Today. The box says which step is next, links to it, and disappears once all four are done |
| **Setup page** | Checks that Claude Code is installed and signed in, saves your free keys to `.env` and tests each one |
| **Define ICP** | Sales Navigator-style filters (size, regions, industry, funding stage, raised in the last X months, hiring now, founded year, tech stack, seniority, function). Describe your ICP in plain English and Claude fills the filters; you adjust them |
| **About me** | Six short fields (what you do, what you want, topics, topics to stay away from, proof, tone); "Fill with Claude" drafts them |
| **Signal library** | Every signal and source the tool can really fetch, with how fresh it must be and how many points it's worth. Claude suggests which to tick for your ICP |
| **Profiles = workspaces** | Each profile has its own companies, people, signals, scores, finders and Today. A switcher at the top of the sidebar changes profile on every page; **+ New profile** creates an empty workspace. A company that clearly belongs to another group (e.g. SaaS in an agency profile) is not added and goes on a "Skipped: wrong group" list. Nobody you contacted or marked Not a fit in one profile is ever added in another |
| **All profiles** | A read-only overview: numbers per profile side by side with a total (people, to connect, request sent, connected, in conversation), the shared connection counter, and every follow-up due today, tagged by profile |
| **Find new people** | One button per profile adds up to its `people_per_run` (default 10) new decision makers to Today, best score first: queued people first (free), new searches only when the queue is empty. It says beforehand whether it may spend Tavily credits, and shows "Added today · Queued · Tavily credits left" |
| **Sources page** | Per profile: paste a directory page (names and websites are picked out of the text; the directory is never fetched); **Discover sources** with Claude Code and web search, then **Keep** the ones you want; **Find decision makers for saved companies with nobody** (10 per press, 1 credit each, said first); funding feeds to switch on or off; and every source with the companies and people it produced |
| **Lists read by Claude** | A kept list with no built-in reader is checked first (robots.txt, anti-bot wall, terms). If it may be read, My GTM fetches its page and next pages politely and Claude (your plan) picks out the companies, websites, locations and named people. Anything not on the page is dropped. At most 3 Claude reads per run (`config.yaml`). Otherwise it stays a paste source, with the reason |
| **Directories** | Clay and Instantly partner directories are read for free, at most weekly, with a pause between requests. Smartlead and Apollo partner pages are **paste only**, because their terms forbid automated tools. One company per business across directories |
| **Credits only where they pay off** | Country, size and the other filters are checked after the free steps and before any Tavily search; news is searched only once a company has a decision maker, and only real news counts. A run log shows every company's credits and why |
| **24-hour connection counter** | "Connections sent in the last 24 hours: 7 / 20 (Agencies 3 · SaaS 4)", across every profile (one LinkedIn account), on a rolling 24 hours. Amber from 15, red at 20 with "Next free slot at…", and a confirm step before marking more. The limit is in `config.yaml` |
| **Today** | The people added today, follow-ups due, and earlier people you haven't contacted yet, for the chosen profile |
| **People** | Your permanent list: status, notes, follow-up dates, history and sources for each person |
| **Companies** | Every company found, with its score, signals, facts and people |
| **Not a fit** | One click with a reason (wrong size, wrong region...). That person is never suggested again |
| **Ice breakers** | For one person at a time: gathers public facts (company pages, web search, saved signals), then Claude writes 3-5 ice breakers from your About me angle. Each one cites its source, and plain-code checks drop any line with a number or name that isn't in its fact |
| **Demo mode** | `python -m gtm demo` opens the dashboard on a made-up dataset with three profiles (agency owners, SaaS founders, and an SEO freelancer for US dental clinics) and a few logged connection requests. It has its own made-up web pages and made-up Claude answers, so the whole flow runs with nothing going online |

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
   Every company and person in it is invented, and no key is needed. It only "searches" a few
   made-up pages on your computer and gets made-up Claude answers: nothing goes online.
   Press `Ctrl+C` in PowerShell to stop it.
4. **Use it for real**:
   ```powershell
   streamlit run app.py
   ```
   The **Setup** page opens first. It checks [Claude Code](https://claude.com/claude-code)
   (needed for "Fill with Claude" and ice breakers) and saves your free keys to `.env`. Tavily is
   recommended; an SEC contact email and a UK Companies House key are optional. A **Getting
   started** box walks you through the next steps:
   1. **Define ICP**: say who you want to meet (**+ New profile**, from a goal preset or a copy of
      the example).
   2. **Sources**: choose where to find them. A new profile starts with no finders: press
      **Discover sources**, tick the lists you want and **Keep** them, or paste a directory page.
   3. **Today**: press **Find new people**.

   Make a second profile the same way and switch between them with the **Profile** box at the top
   of the sidebar.
5. **Start it with a double-click** next time: open the `myGTM` folder and double-click
   `Start My GTM.bat`. It starts the dashboard and opens your browser (if it's already running,
   it just opens the browser). Keep its window open while you use My GTM; close it to stop.
   For a Desktop shortcut, right-click the file, choose **Show more options > Send to > Desktop
   (create shortcut)**, and rename the shortcut "My GTM".

## Use it for any niche

My GTM was built for one job seeker, but nothing in it knows about GTM agencies or SaaS. The words
on the pages ("Find decision makers for saved dental clinics with nobody"), the people it looks for
and the "Not a fit" reasons all come from your profile. Here is the made-up example in the demo:

**"SEO freelancer: US dental clinics"**, an SEO writer who wants to meet the owners of independent
family dental clinics in the US.

1. **Define ICP**: goal "Service provider", one company type "Dental clinic" (keywords dental
   clinic, dentist, dentistry; region US; 2-50 people), person "Clinic owner". The preset already
   counts **Practice Owner, Principal, Managing Partner** as decision makers. Signals: new
   location, new service and news.
2. **Sources > Discover sources**: Claude suggests public lists of dental clinics. Keep them, and
   each one is checked:
   - "US Family Dentists": its robots.txt allows it and its terms don't forbid it, so it's **read by
     Claude**.
   - "Clinic Ratings": its terms forbid bots, so it stays **paste only**.
   - "Dental Guide": its robots.txt says no, so it stays **paste only** and is never opened.
3. **Today > Find new people**: Claude reads both pages of the list; every clinic goes through the
   profile's filters, and its own website is read for its size, country, team page and dated blog
   posts. Four clinic owners land on Today. A 420-person dental group is turned away as too big
   (before anything is spent), a Toronto clinic for being outside the US, a dental software
   company for being the wrong kind of company, and a clinic Claude made up because it isn't on
   the page. A blog post "We expand to a second location" becomes a dated **new location** signal.

Try it: `python -m gtm demo`, pick **Demo: SEO freelancer, US dental clinics** in the sidebar, then
Sources > **Discover sources**, tick all three, **Keep**, and Today > **Find new people**.

For your own niche, make a profile from the goal preset closest to yours (job seeker, service
provider, writer/creator or custom), describe who you want to meet in plain English and let Claude
fill the filters, then tick the signals and sources that fit: job boards and funding for startups,
OpenStreetMap openings for local businesses, directories for partner networks.

## Free data sources and their limits

| Source | What it gives | Key | Limit |
|---|---|---|---|
| Greenhouse, Lever, Ashby job boards | Open roles with their publish date (hiring signal) | none | Public JSON; only boards that match the company are used |
| Funding news RSS (tech.eu, Wamda; TechCrunch and BetaKit off by default) | Companies that just raised, with the date | none | Only what the feeds publish. TechCrunch's and BetaKit's terms forbid automated collection without permission, so they are off unless you switch them on |
| SEC EDGAR Form D | US companies that filed a raise, with executive officers | your contact email | Read from EDGAR's daily index files, which the SEC's robots.txt allows; SEC fair-access rules (a contact email, a pause between requests) |
| Y Combinator company list (community source) | YC startups, batch, team size | none | The public yc-oss list, made by the community, not by YC. YC's own company pages are never read: its terms forbid scraping |
| Hacker News "Who is hiring" | Startups hiring this month | none | Monthly thread |
| Clay and Instantly partner directories | Partners by specialism, with website and country | none | Read at most weekly, a pause between requests |
| Smartlead and Apollo partner pages | Partners and their founders | none | **Paste only**: their terms forbid automated tools |
| HubSpot partner directory | Partners by specialism | Tavily | Found through search results, up to 4 Tavily credits per run |
| Lists read by Claude | Companies and named people from any public list you keep | your plan | Only if robots.txt, anti-bot walls and terms allow it; at most 3 Claude reads per run |
| UK Companies House | Incorporations and director changes | free key | Only needed for UK targets |
| OpenStreetMap (Overpass) | Local businesses and new openings | none | Fair use; data © OpenStreetMap contributors |
| Company websites | About, Team, Blog and Careers pages, tools used | none | Read politely, only pages the site's robots.txt allows, never linkedin.com |
| Tavily web search | People, news, interviews, podcasts | free key | 1,000 credits a month; capped per run and per ice breaker (3) |
| Claude (via Claude Code) | Filling filters, About me, Discover sources, reading lists and ice breakers | your plan | Your plan's usage limit. It says "try again later" instead of failing |

## How it works

1. **Profile.** Each ICP profile (`profiles/*.yaml`) says which companies, regions, sizes, titles,
   signals and finders count, and is its own workspace: everything saved carries its profile id.
2. **Discover.** The engine (`gtm/engine.py`) reads the profile's free sources (each one only if
   its robots.txt and terms allow it), keeps only companies that fit, and never adds the same
   company twice (same domain or name).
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
