# My GTM

A free, Clay-style table for how ONE person goes to market by networking with their ICP:
job seekers, freelancers, service providers, writers, developers. Who to target lives in an
ICP profile (`profiles/*.yaml`, one active); **nothing about any one person's ICP is
hard-coded** (no company types, regions, titles or keywords in the code). The shipped example
(`profiles/example.yaml`, the only profile in git) is a job seeker's: GTM/outbound/Clay/B2B marketing agencies of 5-30 people in the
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
- **Tests never touch `data/pipeline.db`**: use a temp database or a copy. `tests/conftest.py`
  enforces it (db.connect refuses the real file) and swaps `profiles.PROFILES_DIR` for a temp
  folder with only `example.yaml` (active). A page or button that opens "the" database must be
  pointed at a temp one by its test.
- **Tests never read the real `.env`, keys, internet or Claude**: `tests/conftest.py` (autouse)
  swaps `env.ENV_FILE`, removes the key variables, blocks `requests.Session.send`, outside sockets
  (`socket.connect`/`getaddrinfo`, loopback allowed for Streamlit) and `subprocess.Popen`, and stubs
  `icp_ai.fill_filters` and `claude.ask`. Fake every answer (FakeHttp, fixtures). It also empties
  `access._robots` and makes `web.wait` a no-op for every test. Demo-mode tests use `offline.DemoWeb`
  and `offline.demo_answer`.

## Layout
- `gtm/db.py` SQLite schema (companies, people, signals, facts, history) and helpers (data/pipeline.db, not committed)
- `gtm/importer.py` CSV/old-data import; `gtm/migrate.py` one-time upgrade from the job-hunt layout
- `gtm/clean.py` plain-code rules (headcount ranges, country, signal date check)
- `gtm/sources/ats.py` job board fetchers; `gtm/sources/funding.py` funding RSS parser; `gtm/sources/pages.py` source publish dates
- `gtm/queries.py` the lists and numbers pages show (tested without Streamlit)
- `gtm/profiles.py` ICP profiles: goal presets, load/save/validate, the active profile;
  `profiles/*.yaml` the saved profiles, `profiles/active.txt` which one is in use. Git ignores every
  profile except `profiles/example.yaml` (the owner's own profile and About me stay private); tests
  load `example.yaml`, never the owner's file
- `gtm/demo.py` demo mode (`python -m gtm demo`): builds `data/demo/run/demo.db` from the made-up
  `data/demo/*.csv` (dates as "days ago", recent requests as "hours ago") with three demo profiles
  (`data/demo/profiles.yaml`: two copies of the example with one company type each, plus the non-GTM
  `dental_profile.yaml` written in full, no finders) and an empty `.env`, then opens the
  dashboard with `MYGTM_DEMO=1` (`config.DEMO` points `db.DB_PATH`, `profiles.PROFILES_DIR` and
  `env.ENV_FILE` at that folder). Never opens `data/pipeline.db`
- `gtm/offline.py` demo mode's made-up web and Claude: with `config.DEMO`, `web.session()` is a `DemoWeb`
  (pages only from `data/demo/web.yaml` + `data/demo/web/`, anything else 404; `{{date-N}}` = N days
  ago) and `claude.ask` answers from `data/demo/claude.yaml` (`match` texts); nothing goes online, the
  real Claude is never started. Demo data names only `*.example.com` sites (`tests/test_demo.py`)
- `gtm/engine.py` the engine run; `gtm/match.py` fit / decision maker / freshness / score rules;
  `gtm/sources/` yc, clay, hubspot, sec, hn, ats, funding, companies_house, tavily, site (company
  pages), directories, pasted, claude_reader (lists read by Claude), access (may a site be read),
  web (safe fetching); `gtm/env.py` reads free keys from `.env` (see `.env.example`)
- `gtm/signal_library.yaml` (read by `gtm/library.py`) every signal and source we can really fetch:
  name, description, sources, fetcher, default fresh_days/points, cost, business types it fits
- `gtm/sources/osm.py` OpenStreetMap (Overpass, free, no key) local businesses + opening signals
- `views/setup.py` Setup page (first page for a new user: Claude Code installed + signed in, keys saved to
  `.env` via `env.save`, Test = `keys.check_all`); `.env.example` lists the key names
- `gtm/keys.py` `check-keys` (one cheap call per key); `gtm/icp_ai.py` plain English -> filters via
  `claude -p`; `views/define_icp.py` the Define ICP page
- `gtm/panels.py` detail-panel pieces shared by People and Companies (facts, sources, signals) and the ice
  breaker panel (`icebreaker_panel`, used on Today in a pop-up and on People)
- `gtm/research.py` public facts for one person (saved in `research`); `gtm/icebreakers.py` facts list,
  prompt, plain-code rules check, saving (`icebreakers` table); `gtm/claude.py` the shared `claude -p` runner;
  `.claude/commands/icebreaker.md` the ice breaker rules (also the `/icebreaker` command)
- `gtm/split.py` split a profile's workspace by company type, the "Check these" list;
  `gtm/connections.py` the shared rolling 24-hour connection counter
- `views/overview.py` the read-only **All profiles** page (first in the menu): numbers per profile
  + total, the counter, follow-ups due across profiles. No Find new people button
- `gtm/cli.py` commands (`python -m gtm --help`)
- `app.py` Streamlit entry point: the profile switcher at the top of the sidebar (writes
  active.txt), then the menu; `views/` one file per page; `gtm/ui.py` shared look
- `HOW_IT_WORKS.md` plain-language guide, updated with every page
- `.streamlit/config.toml` theme colours; `config.yaml` source settings only (job board slugs, feed URLs)

## Workspace rules (profiles)
- **Every profile is its own workspace**: companies, people, signals and looked_at carry
  `profile_id` (the profile's `id:` in its YAML, else its file stem; `profiles.id_of`). Every
  query (`gtm/queries.py`), engine step and command works inside ONE profile; the same company can
  exist in two profiles (companies are UNIQUE per profile_id + name). Never read or change another
  profile's rows, except the shared things below.
- **Shared across profiles:** the Tavily usage count (one account), the 24-hour connection
  counter (`gtm/connections.py`, one LinkedIn account) and **never contact twice**
  (`db.contacted_anywhere`: request sent or any status past To connect, or Not a fit, in ANY
  profile = never added or queued elsewhere).
- **Per profile:** finders (`sources:`; not listed = never runs), signals with fresh_days,
  filters, `people_per_run` (default 10), `max_people_per_company`, optional `short_name`.
- **Wrong group** (`match.wrong_group`): a lead clearly of another business type than the
  profile's company types (single-kind finder, or `library.BUSINESS_WORDS` clearly one way) is
  not added; it goes to looked_at with kind `wrong_group` (Companies page list).
- **Profile files:** `archived: true` keeps a profile but hides it from the switcher;
  `profiles/example.yaml` (`profiles.TEMPLATE_FILE`) is only a template for "+ New profile"
  (`profiles.from_template`), never listed as a workspace. `gtm/split.py` splits a profile by
  company type (`split-profile`, preview then `--yes`, backup first); unclear companies go to
  `profiles.CHECK_THESE` (People page "Check these" list, `split.move_company`).
- **Countries** (`clean.mentions_region`): a country name/alias, the region's own name ("Nordics"),
  or `clean.place_country` (US state / Canadian province after a comma, big cities). Locations from
  a company's own site via `site.location`. `engine.recheck_rejected` (`recheck-rejected`) re-checks
  country rejections with Tavily off (`run(recheck=keys)`).
- **Decision-maker titles per profile:** `decision_maker_titles` (e.g. Partner) count on top of
  seniority unless the title holds a `profiles.JUNIOR_WORDS` word; rank after CEO; passed to
  `site.read(extra_titles=...)` so team pages pick them up.
- **Status signals that renew:** a library signal with `renews: true` (e.g. `clay_partner`, dated the
  day the directory listed them) moves its date forward each time it is seen (`engine.save_signal`).
- **Leads without a website** (HubSpot, pasted) get one from `site.find_website` (name as a web
  address, checked against the page title, parked domains skipped), saved as a low-confidence fact.
- **Pasted directory pages** (`gtm/sources/pasted.py`, Today's "Paste a directory page"): parsed from
  the pasted text only, never fetched; saved in `pasted_leads` per profile, fed to the engine as
  source "pasted" (not a finder toggle) and removed once saved or on the didn't-fit list.
- **Spend only where it pays off** (`engine.enrich`): free steps first (directory page, `read_site`
  with a 7-day `site_cache`, job boards, Companies House), then `engine.free_check` (every filter Tavily
  cannot change); a company that fails costs 0 credits. Founder search only without a decision maker;
  news only WITH one. `tavily.not_news_reason` / `about_company`: real news only. Every run is logged
  (`runs`, `run_steps`, kind find / re-check / paste / founders; `queries.last_run`).
- **Directories** (`gtm/sources/directories.py`): Clay and Instantly are read; Smartlead and Apollo are
  **paste only** (`terms: forbids` + `terms_clause` in the library, never fetched); list and partner
  pages cached a week (`directory_cache`), `DELAY_SECONDS` between requests, `_polite_get` checks
  robots.txt; merged by domain or name, every listing kept as a `listed_in` fact; a single-kind
  directory gives the profile's matching company type.
- **People rules:** `site.short_title` (never a word from a sentence), `tavily.names_company` (company
  in the snippet's Name - Title - Company part), `linkedin.search_query`, `match.solo_person` (needs
  evidence from the directory text), `people_check` (`recheck-people`).
- **Countries:** also ISO codes (`clean.COUNTRY_CODES`), contact page / footer / phone code
  (`site.place_in_text`, `site.phone_country`); per type `include_unknown_country` (-10 points).
- **Sources page** (`views/sources.py`): paste box, `discover` (Claude Code with `tools=["WebSearch"]`,
  never LinkedIn); `discover.keep` = a built-in reader (`discover.READERS`: Clay, Instantly, yc-oss)
  switches its finder on, else `access.may_read` -> `claude_sources` (read by Claude), else
  `paste_sources` with `why_paste`; `engine.find_founders` ("Find decision makers for saved
  {kinds_label} with nobody", 10 per press, known country only, not again within 30 days);
  per-profile feed switches (`profile["feeds"]`); `queries.source_counts`.

## Site rules (robots.txt, terms, walls)
- **Check before reading** (`gtm/sources/access.py`): `robots_allows` (cached per site in `_robots`; a
  Crawl-delay goes into `web.HOST_DELAYS`; no robots.txt = allowed) before every finder fetch, company
  website page (`site.read`, `found["blocked"]`) and directory page. `source_allowed(http, key)` per
  finder (library `terms: forbids` or robots.txt) in `engine.gather`; log "not read, because ...".
  `may_read` (robots + anti-bot wall / page built by script + Terms link text, cached a week) for
  lists. `never` / `DO_NOT_READ` (LinkedIn, Clutch, G2, social sites, databases, Smartlead, Apollo,
  YC's own pages, BetaKit, TechCrunch) are never fetched.
- **Every finder records its check** in `signal_library.yaml` (`check_url`, `terms_note`); a new
  reader needs its robots.txt and terms read first.
- **Lists read by Claude** (`claude_reader`): list page + next pages (`MAX_PAGES` 5), one request a
  second, pages cached a week, `claude.ask(prompt)` without tools, `claude_reads_per_run` (config.yaml
  `engine:`, default 3); `parse_reply` keeps only names in the page text and websites on the page;
  leads have source `claude_read` and a `found_by` fact "Read by Claude: {list}".
- **Feeds**: `config.yaml` `funding_feeds` are `{url, read, note}` (the key is `read:`, because YAML
  reads `on:` as True); TechCrunch and BetaKit `read: false` (terms); `engine.feeds` / `feeds_on`
  (profile `feeds` overrides, robots.txt still decides).
- **SEC**: only `/Archives` addresses (EDGAR daily index, `sec.latest_filings`; `check-keys` asks for
  `sec.DAILY_INDEX_HOME`); never `/cgi-bin` (robots.txt disallows it). YC: only the yc-oss community
  list, never ycombinator.com pages.

## Any niche, any new user
- **No niche words in the code or pages**: labels from the profile (`profiles.plural`, `kinds_label`),
  neutral `db.SKIP_REASONS` ("Wrong kind of company"), neutral `match.COMPANY_WORDS`;
  `tests/test_any_niche.py` checks the pages hold no agency/GTM words.
- **Goal presets carry `decision_maker_titles`** (new profiles only; a file without the field gets
  `[]`, so existing profiles are unchanged); `profiles.search_titles` feeds the LinkedIn people search.
- **A new profile starts with only `profiles.HELPERS` on** (tavily, company_pages); `profiles.finders_on`
  = its finders + paste sources. No finders and no queue = Today's button is off with a pointer to Sources.
- **Getting started** (`ui.getting_started`): Setup (.env exists) > Define ICP (a profile) > Sources
  (`finders_on`) > Today (anyone with a date_added), on Setup, Define ICP, Sources, Today and All
  profiles; gone when all four are done. `ui.need_a_profile` stops profile pages with none;
  `ui.page_link` falls back to text when a page is opened on its own (tests).
- **New location** is one rule (`clean.NEW_LOCATION`) for news (`tavily.kind_of`) and blog posts
  (`site.blog_signals`).
- **Connection counter:** `people.request_sent_at` (UTC) is set when Request sent goes on and
  cleared when it goes off; rolling 24 hours, exactly 24 hours old = out; limit and amber point
  in `config.yaml` (`connections:`); at the limit the switch asks to confirm
  (`panels.request_sent_changed`). Times are never guessed for older requests.

## Signal library rules
- **Only signals and sources we can really fetch** go in `gtm/signal_library.yaml`, each with a
  `fetcher` ("module:function") that exists (a test checks it) and a real date from the source.
  `profiles.SIGNAL_DEFAULTS`, `profiles.SOURCES` and `db.SIGNAL_KINDS` are built from it; the
  order of signals is the "strongest first" order.
- **Only what is ticked is used**: the engine never fetches a signal that is off in the active
  profile and never spends a credit on it (`engine.signal_on`, `needs_job_boards`). News-type
  kinds that are off count as "news" if news is on (`engine.NEWS_KINDS`).
- Claude (`icp_ai`) ranks every library signal and source with a one-line reason and ticks the
  best (`icp_ai.apply`); its suggestions outside the library are `ai_notes.ideas`, shown greyed
  out as "idea, not available yet", never used.
- New signals default OFF in existing profiles, so a profile keeps working as before.
- Per company type: `business_type` (library.BUSINESS_TYPES) and `osm_tags`; per profile:
  `web_phrases` (web mention signal, 1 Tavily credit per phrase per run) and `ai_notes`.

## Engine rules (Step 4 must follow these)
- **Everything comes from the active ICP profile** (`profiles.active()`), which uses the
  **standard filter fields** for every user and goal: per company type `keywords`, `regions`,
  `headcount_min/max`, `include_unknown_size`, `funding_stages`, `raised_within_months`,
  `hiring_now`, `founded_from/to`, `tech_stack`, `business_type`, `osm_tags`; per profile
  `seniority`, `functions`, `hiring_keywords`, `exclusions`, `signals` (`use`, `fresh_days`,
  `points`), `web_phrases` and `sources`.
  Company and person types are the profile's type keys; labels come from the profile.
- **The engine** is `gtm/engine.py` (`python -m gtm discover`), rules in `gtm/match.py`, sources in
  `gtm/sources/` (each returns `Lead`s). All fetching goes through `sources/web.get`, which
  refuses linkedin.com. Limits (Tavily monthly budget, look-ups per run) are in `config.yaml`.
- **Job boards for every company:** `engine.check_boards` reads Greenhouse/Lever/Ashby for every
  saved company (known boards each run, others re-probed every 30 days via `ats.find_boards`,
  slugs guessed from domain and name); new leads are probed during enrichment. Greenhouse jobs
  are dated by `first_published`, not `updated_at`.
- **Tavily budget:** one per-run cap (`tavily_per_run`) shared by every Tavily use; `Run.tavily_used`
  reports the credits each run spent.
- **Every Tavily use goes through `tavily.search`**, which enforces the per-run cap (`run_left`,
  `RunCapReached`) and the monthly limit, and records the credits Tavily reports (`include_usage`).
- **Say it before spending**: any command or button that may spend Tavily credits says so first
  (`engine.may_spend`, `cli.spend_warning`) and offers a free way (`discover --no-search`,
  `run(tavily_on=False)`, Today's "No Tavily credits" switch).
- **Tavily's account count lags**: `usage` rows `tavily` (best count) and `tavily_pending` (spent, not
  shown by the account yet); `tavily.sync_usage` subtracts what the account caught up. Show
  "52 + 9 this session = 61" (`engine.tavily_used_text`); read the account again at the end of a run.
- **SEC Form D: operating companies only** (`sec.is_operating_company`): no funds, banking/financial
  or real estate industry groups; `python -m gtm remove-funds` cleans saved ones. Read from the daily
  index (see Site rules).
- **OpenStreetMap data needs its credit**: "Map data © OpenStreetMap contributors" (sidebar, README).
- **The Tavily count shown anywhere is the account's** (`engine.tavily_status`, free usage endpoint,
  which also corrects the database count); say so when it falls back to the local count.
- **Guessed job boards must match** (`ats.board_matches`): Greenhouse board name, or company name /
  domain in Lever/Ashby job texts. Boards linked from the company's own site are trusted.
- **Never twice:** same normalized domain (`clean.domain`) or same name = same company.
- **Freshness:** hiring within 30 days and still open (`recheck_hiring` deletes 404/closed),
  funding within 183 days, other signals 60 days; defaults in the shipped profile, editable per
  profile. **No real date on the source = no signal.** Fresher signals score higher.
- **People:** decision makers only, by a title from a source (`match.is_decision_maker`, every level in
  the title; a plain "Partner" is not an owner; `ceo` is its own level), at most `max_people_per_company`
  (default 2) per company, best title first (`match.title_rank`); `tidy-people` cleans saved ones (asks first); no email guessing; LinkedIn =
  Google search link, or Tavily search-result snippets, never a linkedin.com page.
- **Headcount** is always a number ("12") or a range (1-10, 11-50, 51-200, 201-500, 501-1000,
  1001+), via `clean.normalize_headcount`. Guesses get low confidence; the original wording is
  kept as a `headcount_as_found` fact.
- **Signal date check:** a signal's date must come from the source itself (structured data such
  as a job board, filing or feed date, or the page's publish date). `python -m gtm check-dates`
  re-checks every signal with `pages.source_date` + `clean.check_signal_date`: unreachable, no
  date, or more than one month from the claimed date = **low** confidence with the reason in
  `signals.date_check`.
- **Confidence** (facts): 2+ different sources agree = high, one source = medium, our own
  inference = low. Set by code only, never AI.
- **date_added** is the one date for a person: the day they joined the Today list.
- **Find new people, no approval step** (`engine.find_new_people`, the Today button,
  `python -m gtm add-daily`): each press adds **up to the profile's `people_per_run`** (default 10)
  new people to THAT profile, ranked by company score, stamped with today's date. Its queue
  (waiting people, empty date_added) is used first with no searches; the engine runs only when the
  queue cannot fill the press. Any number of presses a day. A slot freed
  by "Not a fit" is **never refilled**. The button shows Tavily searches left and credits used.
- **Skipped people:** "Not a fit" sets status Skip plus an optional `skip_reason` (Wrong size,
  Wrong region, Not GTM, Inactive, Other). The engine must **never suggest a skipped person
  again**: `add_person` refuses duplicates, and the daily run must never put a Skip person on
  Today. Skipped people stay in the database; the People page can restore them.

## Define ICP page rules (Step 4 part C)
- A standard, Sales Navigator-style filter panel for **any** user, any profile, any goal preset:
  company filters (headcount ranges, countries/regions, type/industry, funding stage, raised in
  last X months, hiring now, founded year, tech stack, include unknown size) and person filters
  (seniority, function), exactly the fields in `profiles.new_company_type` / `new_profile`.
- Create a profile from scratch or from a goal preset, edit any profile, save it, make it active.
- A new user with no profile lands on this page first.
- The plain-English box fills the filters via `claude -p` (the owner's plan, no API key); the
  user adjusts them by hand before saving. The example profile is only the shipped example.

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

## Ice breaker build notes (Step 5)
- Up to 3 Tavily searches per press (`research.MAX_SEARCHES`), through `tavily.search` (run cap + month);
  said before running (`research.may_spend`); saved, so a second press or rewrite is free; `refresh`.
- Facts are numbered F1.. by code; Claude must name one per line; the shown source is OUR saved source.
  `icebreakers.NOT_ALLOWED` and the 300-character note limit drop lines that break the rules.
- Every number and name in a line must be in its cited fact's text (`icebreakers.unsupported`; the
  person's/company's names and the About me are allowed); otherwise the line is dropped.
- Facts are "by them" or "about them" (`icebreakers.by_them`, plain rules); "by them" first and preferred.
- Write from the About me angle (`angle` per line; warn if none); no deep technical questions.
- **Nothing about the owner in the code**: the angle, stay-away topics and tone come only from the
  profile's structured `about_me` (`gtm/about_me.py`: what_i_do, what_i_want, topics, stay_away, proof,
  tone; `compact()` is what Claude sees). A test checks the rules file and checks hold no owner words.
- Thin facts = fewer lines and a "thin" note.
- `db.delete_person` removes their ice breakers and research (ON DELETE CASCADE).

## Public repo rules
- Never commit real data: `*.db`, everything in `data/` except `data/demo/`, `.env`, the owner's
  profiles, exports. Demo and test data are made up (fake names, `example.com` domains, no emails or
  LinkedIn links); test fixtures never use real people or companies from the owner's research.

## Commands
- Demo: `python -m gtm demo` (made-up data; `--build-only` just builds it)
- Install: `python -m pip install -r requirements.txt`
- Tests: `python -m pytest -q`
- Dashboard: `streamlit run app.py` (port 8501), or double-click `Start My GTM.bat` (Windows; opens the
  browser, or just the browser if already running). The demo uses port 8502 (`demo.DEMO_PORT`)

## Style
Keep it simple and readable; the owner is learning. Explain changes in plain language.
