# How My GTM works

A plain-language guide. It grows as each page is built.

## The idea in one paragraph

My GTM is a free table for going to market as one person, by growing your LinkedIn network
with your ICP (the people you most want to meet). A job seeker, a freelancer or a writer each
describe their own ICP in a profile (see "Your ICP profile" below); the example that comes
with it targets agency owners and small US SaaS founders. It finds companies first, then the
people behind them. Each press of **Find new people** adds a few new people (10 by default) to
your Today list, best first. You can keep several profiles (for example one for agency owners
and one for SaaS founders): each is its own **workspace** with its own companies, people and
Today. There is no approval step. You send connection requests yourself, by hand, on LinkedIn. The tool never visits LinkedIn; it only finds, reminds and suggests.

## Trying it with made-up data (demo mode)

```powershell
python -m gtm demo
```

This builds a small, invented dataset (25 companies, about 30 people, signals and two people with
ice breakers) and opens the dashboard on it. It has **three profiles** to switch between in the
sidebar, "Demo: agency owners", "Demo: SaaS founders" and "Demo: SEO freelancer, US dental
clinics", and five connection requests sent in the last few hours, so the 24-hour counter has
something to count. A note in the menu says **Demo mode**. Nothing in it is real: the websites
end in `example.com`, the names are obviously fake, nobody has an email or LinkedIn link. It
never opens your real database, your own profiles or your keys: it uses its own folder,
`data/demo/run/`, which is rebuilt from scratch every time.

**Nothing goes online in demo mode.** The demo has its own made-up web: every page My GTM asks
for comes from `data/demo/web.yaml` (a few made-up directory pages and clinic websites, in
`data/demo/web/`), and any other address is "not found". Every question to Claude gets a
prepared answer from `data/demo/claude.yaml`; the real Claude is never started. So "Find new
people" and "Discover sources" really run, but only on those made-up pages.

**The dental profile shows the whole flow** for a niche that has nothing to do with GTM. It
starts with no finders, so its Today points you to Sources:
1. **Sources > Discover sources** suggests three made-up lists. Tick all three and press
   **Keep**. "US Family Dentists" is read by Claude (its robots.txt and terms allow it); "Clinic
   Ratings" stays paste only (its terms forbid bots); "Dental Guide" stays paste only (its
   robots.txt says no, so its page is never opened).
2. **Today > Find new people** reads both pages of the list with Claude and checks every clinic
   against the profile: four clinic owners are added. A 420-person dental group is too big, a
   Toronto clinic is not in the US, a dental software company is the wrong kind of company, and
   a clinic Claude made up is dropped because it is not on the page.
3. Press it again: nothing is read twice (the list's pages are kept a week) and nobody is added
   twice.

The demo opens on its own address
(`localhost:8502`), so it never gets mixed up with your real dashboard (`localhost:8501`). Press
`Ctrl+C` to stop it. To just build
the demo database without opening the dashboard: `python -m gtm demo --build-only`.

## Starting it

```powershell
streamlit run app.py
```

Or, on Windows, double-click **Start My GTM.bat** in the My GTM folder (or a Desktop shortcut
to it). It goes to the right folder, starts the dashboard on `localhost:8501` and opens your
browser after a few seconds. If My GTM is already running, it just opens the browser. Keep its
black window open while you use My GTM; closing it stops My GTM.

Your browser opens on the **Today** page. The very first time it opens on **Setup**, then
**Define ICP**, so you can get ready and say who you want to meet.

**Getting started.** Until you have done the four first steps, a box at the top of Setup,
Define ICP, Sources, Today and All profiles lists them, with a ✓ for each one done and ▶ on the
next one (with a button to it):
1. **Setup**: check Claude Code and save your free keys.
2. **Define ICP**: your first profile.
3. **Sources**: choose where to find them (Discover sources and Keep, or paste a directory page).
4. **Today**: press Find new people.

It disappears once all four are done. Pages that work inside one profile (Today, People,
Companies, Sources) say "You have no profile yet" with a button to Define ICP until you make one. The left side starts with
the **Profile** switcher (see "Profiles are separate workspaces" below), then the menu: All
profiles, Today, People, Companies, Define ICP and Setup. The menu also shows "Map data © OpenStreetMap contributors", because some
companies come from the free OpenStreetMap map.

## Setup

The first page a new user sees, and always in the menu. Everything on it is free.

1. **Claude Code**: checks that it is installed **and signed in** (it only reads whether you
   are signed in and your plan, never your email). If not, it shows the download link, the
   install command for Windows or Mac, and `claude auth login` to sign in.
2. **Free keys**: paste your **Tavily** key (with a "get a free key" link), and optionally
   your **SEC contact email** (for US funding filings) and a **Companies House** key (only
   for UK targets). **Save keys** writes them into the `.env` file in the My GTM folder; it
   keeps the comments in it, and an empty box keeps the key already saved. Keys are never
   shown on the page, only "A key is saved".
3. **Test**: the same checks as `python -m gtm check-keys`, with a green tick for each that
   works.

When no ICP profile exists yet, a **Go to Define ICP** button takes you to the next step.

## The words it uses

- **Status**: where you are with a person.
  - To connect: not contacted yet
  - Request sent: you sent a connection request
  - Connected: they accepted
  - Engaging: you are commenting on or reacting to their posts
  - Follow up: you want to come back to them
  - In conversation: you are talking
  - Skip: "Not a fit". They stay in the database but leave Today and are never suggested again
- **Why now**: one line saying why this person is worth contacting today, taken from the
  company's strongest recent signal (funding, hiring, news...). The 🔗 next to it opens the source.
- **Confidence**: how sure we are about a fact. High = two different sources agree.
  Medium = one source says it. Low = we worked it out ourselves, or the source looks off
  (for example its date does not match).

## Sources

The page that shows where this profile's companies come from, and adds more.

**Paste a directory page.** For directories My GTM must not read itself (Clutch, G2, HubSpot, and
any site whose robots.txt or terms say no, such as Smartlead's and Apollo's partner pages):
select the list on that page, copy it (Ctrl+C) and paste it here. My GTM never opens that
directory: it only reads the text you pasted.

- It picks out each company's **name** and its **own website**. It skips the directory's own
  links (a site linked on several lines with different pages), social sites, company databases
  and email addresses, and shows you what it found before you press anything.
- Lines next to a company like "Stockholm, Sweden · 12 employees" are kept as its details, so
  it can get its country from them.
- **Add to queue** saves them for the profile you are in and reads each company's own website
  (its country, size and founders on About/Team pages). The profile's filters and the
  wrong-group check decide, as for any company found. Founders found join this profile's queue,
  so the next Find new people press adds them, free.
- It is free unless you switch on **Also look up decision makers with Tavily** (it then says
  first how many credits it may spend: decision-maker and news look-ups, 2 per company).

**Discover sources.** Claude Code (on your plan, with web search) suggests public directories and
lists of this profile's companies: name, link, roughly how many companies, and whether it names
the owners. Each discovery uses some of your Claude plan's limits. Tick the ones to keep and press
**Keep**. What happens to each one is decided by plain code, never by Claude, and shown to you
with the reason:
- **A site My GTM has a reader for** (the Clay and Instantly partner directories, the community
  YC list): its finder is switched on for this profile.
- **Another list that may be read**: it becomes a list **read by Claude** (below). "May be read"
  means all three of: its robots.txt allows it; it is not behind an anti-bot wall (a "checking
  your browser" page, a captcha, a 403 / 429 / 503 answer) and is not a page built by script
  (almost no text without a browser); and its terms page (a Terms / Legal link on it) does not
  forbid automated access, scraping or crawling. The check is kept a week.
- **Everything else** becomes a **paste source**, with its link and the reason ("its terms forbid
  automated access", "its robots.txt does not allow it"...). LinkedIn, and sites My GTM never
  reads itself (Clutch, G2, social sites, company databases, Smartlead, Apollo, YC's own pages),
  always end up here without being opened.

**Lists read by Claude.** On each run, My GTM fetches a kept list's page and its next pages (at
most 5), one request a second, each page kept a week. Claude (your plan, no web search) turns each
page's text into companies: name, website, location, one line on what they do, and any people
named with their titles. Nothing Claude invents gets in: a company or person is kept only if their
name is in the page's text, and a website only if its address is on the page. Then the normal
flow runs (filters before spending, country and size, the people rules, no duplicates). At most
`claude_reads_per_run` Claude reads per run (3 by default, in `config.yaml` under `engine:`); a
cached page costs nothing. If your plan's limit is reached, the list is simply skipped that run.

**Find decision makers for saved companies with nobody** (named after your profile, e.g. "saved
dental clinics"). Companies that fit but whose website named no decision maker, best score first,
10 per press: one Tavily search of LinkedIn search results each (1 credit), using the profile's
own titles. It says the cost before you press, leaves out companies whose country is unknown, and
never searches the same company again within 30 days. People found join the queue.

**This profile's sources.** Every finder that is on, every list read by Claude and every paste
source, with how many companies (that fit) and people each has produced. The Kind column marks
**Paste only** finders and the **community source** YC list. A profile with no finders yet says
so, with what to do.

**Funding news feeds.** One switch per feed, for this profile. tech.eu and Wamda are on by
default. TechCrunch and BetaKit are **off by default**: their terms (Yahoo's for TechCrunch) forbid
collecting their content by automated means without permission. Their RSS feeds are published for
feed readers, so switch one on only if you are comfortable with that; the note under it says why.

## Profiles are separate workspaces

A **profile** says who you want to meet (see "Your ICP profile" below). Each profile is also
its own **workspace**: its own companies, people, signals, scores, queue and Today page. A
profile never sees another profile's companies or people. The same company can be in two
profiles, as two separate entries.

- **Switch** with the **Profile** box at the top of the sidebar, on every page. It saves your
  choice (in `profiles/active.txt`), and Today, People, Companies and Define ICP then show only
  that profile.
- **Create** one on Define ICP with **＋ New profile**: start from a goal preset or from a copy
  of the example profile. Saving gives it a new, empty workspace.
- **Each profile has its own engine settings**: its own **finders** (the free sources it may
  search; one that is not ticked never runs for it), its own **signals** with how fresh they must
  be, its own filters, and **people per press** of Find new people (`people_per_run`, default 10).
- **Wrong group.** When a company found for a profile is clearly another kind of business (for
  example a SaaS company in an agency profile), it is not added. Plain rules decide "clearly":
  a finder that only lists one kind (the YC list only has startups, the Clay partner directory
  only agencies), or the words the company uses about itself pointing clearly one way ("a SaaS
  platform for agencies" is SaaS; "an agency that builds SaaS" is not clear, so the normal
  filters decide). These go on a short **Skipped: wrong group** list on the Companies page, with
  the reason. A profile with an "Other" business type takes any kind.
- **Shared by every profile:** your Tavily credits (one account), the **24-hour connection
  counter** (one LinkedIn account) and **never contacting anyone twice**: someone you sent a
  request to, or marked Not a fit, in one profile is never added or queued in another.
- **Splitting a profile** into two (by company type): `python -m gtm split-profile old.yaml
  --into agency=agencies.yaml --into saas=saas.yaml` shows where every company would go and
  changes nothing; add `--yes` to do it (a backup is saved first). Each company moves with its
  people and signals; every status, date and Not a fit stays exactly as it was. Companies it
  cannot sort clearly go on the **Check these** list on the People page, where you pick.
- **Archiving** a profile (`archived: true` in its file) keeps it and its data, but takes it out
  of the switcher. The example profile (`profiles/example.yaml`) is only a template for
  ＋ New profile, never a workspace of its own.

## All profiles

The first page in the menu: one read-only look across every profile. Nothing can be changed
here, and there is no Find new people button (switch profile and use its Today for that).

- **Numbers per profile**, side by side, with a total: people on your list, to connect, request
  sent (all time), connected and in conversation.
- **The 24-hour connection counter** (below).
- **Follow-ups due today**, from every profile in one list, each tagged with its profile
  (overdue ones say so), with a LinkedIn link.

## The 24-hour connection counter

LinkedIn limits connection requests per account, and you have one account, so My GTM counts the
requests you mark as sent in **every** profile, over a **rolling 24 hours**: a request sent at
14:05 yesterday stops counting at 14:05 today (not at midnight). It sits at the top of every
Today page and on All profiles:

> Connections sent in the last 24 hours: 7 / 20 (Agencies 3 · SaaS 4)

- The colour is normal under 15, **amber** from 15 to 19 and **red** at 20. At 20 it also says
  **Limit reached. Next free slot at 14:05** (when the oldest request turns 24 hours old), and
  switching on Request sent asks you to confirm first.
- The exact time is saved when you switch **Sent** on (stored in UTC, shown in your computer's
  time). Switching it off removes it, so an undo never counts.
- **Sent in the last 24 hours** (fold-out) lists each person, their company, profile and time.
- Requests marked before the counter existed have no time recorded. They are not counted, and
  their times are never guessed; the fold-out says how many there are.
- The limit (20) and the amber point (15) are in `config.yaml` under `connections:`. The names
  in brackets are each profile's **Short name** (Define ICP), or its full name.

## Today

The page you will use every day, for the profile chosen in the sidebar (its name is in the
title). The connection counter is at the top.

**Find new people** (the blue button): each press adds up to the profile's **people per
press** (10 by default) new people to this profile, best score first. People already queued
for this profile come first, which costs nothing; only when its queue is empty does it search
the free sources (that can take a few minutes). It never repeats anyone already shown in this
profile, and never adds anyone you contacted or marked Not a fit in any profile. Under the
button one line says **Added today: X · Queued: Y · Tavily credits left: Z**, and a note says
before you press whether it may spend Tavily credits; afterwards it says how many that press
used. Press it as often as you like, two or three times in a row too. Marking someone "Not a
fit" never brings in a replacement: only new people are ever added. A profile with no finders
and nobody queued has nowhere to look, so the button is off and a note points you to Sources.
With no Tavily key saved, the line says "Tavily: no key yet (see Setup)".

1. **The numbers at the top**: people added today, everyone on your list, requests you have
   sent, people who have not accepted yet (Waiting for reply), and people you are talking to.
2. **New today**: the people who joined your list today.
3. **Follow-ups due**: anyone whose follow-up date is today or has passed.
4. **Earlier, still to contact**: people from earlier days you have not sent a request to yet,
   so nobody slips through if you did not finish a day's list.

Each person is a card with:

- their name, type (from your ICP profile, e.g. purple = agency owner, blue = SaaS founder), company and role
- the **why now** line with its 🔗 source
- a red **⚠ Low confidence** line if one of the company's signals looks doubtful, with the reason
  (for example "date mismatch" or "source not reachable")
- **LinkedIn**: opens their profile if you pasted it, otherwise a Google search for it
- **Sent**: turn it on after you send the request on LinkedIn. It saves today's date and the
  exact time (for the 24-hour counter) and moves them to "Request sent". Turn it off again to
  undo. At the 24-hour limit it asks you to confirm first.
- **Status**: change it as things move along
- **Follow up**: pick a date and they will appear under "Follow-ups due" on that day. To remove
  the date, click the small **×** inside the date box. The Sent switch never sets or removes
  a follow-up date; the two are separate.
- **▶**: ice breakers (coming in Step 5)
- **Not a fit**: click it, then (optionally) one reason: wrong size, wrong region, wrong kind of
  company, inactive or other. The person leaves Today straight away and a message offers **Undo**.
  They are never deleted and the engine will never suggest them again. You will find them
  later on the People page under "Not a fit", where you can restore them. Choosing "Skip" in
  the status list does the same, without a reason.

Everything saves the moment you change it. There is no Save button. Anyone you change today
stays on the page until tomorrow, so nothing disappears while you are working and you can
always undo.

## People

Everyone on this profile's list, newest first, with the person's name in the first column.

- **Check these** (only when there are any): companies a profile split could not sort clearly,
  with their people and why. Pick a profile and press **Move**: the company goes there with its
  people and signals, and every status and date stays as it is.

- **On my list / Not a fit**: switch between your list and the people you marked Not a fit.
  In the Not a fit view the "Reason" column shows why you skipped them.
- **Filters**: search (name, company or why now), date added, request sent (yes/no), type,
  status and country.
- **Click any cell of a row** to open that person on the right:
  - LinkedIn button, the Sent switch and the status (same as on Today)
  - **Company**: type, country, headcount, founded, funding, tech stack, website, what they
    do, your research notes, and **Sources**: every fact with its confidence label and 🔗 link
  - **Signals**: each with its date, confidence and, if low, the reason in red
  - **LinkedIn**: paste their real profile URL (then the LinkedIn buttons open it instead of a
    Google search) and, if you like, paste their posts or About text. This is optional: the
    ice breakers find public information by themselves and use your paste as extra context. These
    save when you click outside the box. My GTM never opens LinkedIn itself.
  - **Notes** and their **history** (every change, with its date)
  - **Ice breakers** (Step 5)
- **Restore to my list**: shown for a Not a fit person. They go back to "To connect".
- **Delete this person**: removes them and everything about them (notes, history, facts).
  It asks you to confirm and cannot be undone. To just hide someone, use Not a fit.

## Companies

Every company found for this profile. Discovery starts with companies; outreach happens with
their people. **Skipped: wrong group** (a fold-out, only when there are any) lists companies the
engine found for this profile but did not add because they clearly belong to another group,
with the reason.

- **Filters**: search (name, what they do or tech stack), type (the company types in your ICP profile), country and
  funding (funded, bootstrapped, unknown).
- **The table**: type, country, headcount, funding, score, how many people (not counting Not a
  fit), how many signals, tech stack and the top signal. The score fills in once the engine
  is built (Step 4).
- **Click any cell of a row** to open the company on the right:
  - **Company**: the facts, what they do, your research notes and **Sources** (every fact with
    its confidence label and 🔗 link). It looks the same as on the People page.
  - **Signals**: each with its date, confidence and, if low, the reason in red
  - **People**: everyone at the company with their type and status. **Open** takes you to that
    person on the People page.

## Your ICP profile (who you want to meet)

My GTM works for anyone going to market as one person: a job seeker, a freelancer, an agency,
a writer, a developer. Who you want to meet is not built into the program. It lives in an
**ICP profile**, a small text file in the `profiles` folder. You can keep several and choose
one to use (the **active** one). Every list, badge and filter, the search and the score follow
the active profile.

Every profile uses the same standard filters, like a Sales Navigator search:

- **Goal**: Job seeker, Service provider (SEO, marketing, dev, design), Writer/creator or
  Custom. The goal is a starting point. It switches on the signals that usually matter for it
  and picks the usual seniority and functions.
- **Company types**: the kinds of company you target. Each one has the company filters:
  - type / industry keywords (whole words; any of them)
  - countries or regions (empty = anywhere; "Nordics" means its five countries)
  - smallest and biggest headcount, and **include unknown size** (keep companies whose size we
    could not find; they score a little lower)
  - funding stages: bootstrapped, pre-seed, seed, Series A, Series B, Series C or later, funded
    (round unknown), unknown
  - raised in the last X months, hiring now, founded between two years, tech stack
  - **business type**: startup/SaaS, agency/service business, local business, ecommerce or
    other. It decides which signals and sources "suit" this kind of company
  - **OpenStreetMap tags** (local businesses only), e.g. `amenity=dentist` or `shop=bakery`
  The first type gets a purple badge, the second blue, and so on.
- **People** (seniority and function): who counts as a decision maker, always from a title a
  source gave (never assumed). Owners (Owner, Managing Director, Managing Partner), founders,
  CEOs and other C-level always count if you chose them; VP, Head, Director and Manager only in
  the functions you chose (for example Head of Sales, but not Head of Engineering). A plain
  "Partner" is not an owner. "Executive officer" (how SEC Form D filings name the people
  running a company) counts as CEO-level. "ABM" and "account-based" count as marketing.
  Only these people get added.
- **Also counts as a decision maker** (`decision_maker_titles`, optional): extra job titles that
  count for this profile on top of the seniority, e.g. Partner, Principal, Managing Partner. A new
  profile gets its goal preset's usual ones (Service provider: Co-founder, Practice Owner,
  Principal, Managing Partner, Partner, Managing Director; Job seeker: Co-founder, Hiring Manager,
  Managing Director; Writer/creator: Co-founder, Editor in Chief, Publisher; Custom: Co-founder,
  Managing Director), which you can change. The LinkedIn people search uses them too. A
  whole-word match, but not with a junior word in the title ("Partner Manager", "Channel Partner
  Lead" and "Principal Consultant" do not count). They rank just after CEO, and the website
  reader picks them up from About and Team pages.
- **Max people per company** (`max_people_per_company`, default 2): the best titles are kept
  first (owner, founder, CEO, then VP, Head...).
- **People per press** (`people_per_run`, default 10): how many new people one press of Find
  new people adds to this profile.
- **Short name** (optional, e.g. "Agencies"): used in the connection counter.
- **Paste sources** (`paste_sources`, from Discover sources): directories to copy and paste.

**People, and finding the right one.** A title from a website must be a short title on the
person's line or the next one, never a word from a sentence; names like McKenzie or O'Neill are
read, job titles are never taken for names. A LinkedIn search snippet counts only when the company
(its name or the word of its web address) is in the "Name - Title - Company" part. A solo
consultant listed under their own name (with the directory saying so: "I help...", or an
advisor/consultant role and no "we") is their company's decision maker, titled only as the source
says, else "unknown". The LinkedIn button is a Google search like
`"Ruth Abara" ("brightkeel revops" OR brightkeelrevops) co-founder site:linkedin.com/in`.
`python -m gtm recheck-people` re-reads the pages people were found on (free) and fixes titles,
adds missed decision makers (up to the per-company limit) and solo consultants.
- **About me** (for ice breakers): six short fields: what you do, what you want from these
  people, topics you can talk about, topics to stay away from, proof points, and tone.
- **Hiring keywords**: job ads with these words count as a hiring signal.
- **Exclusions**: words that rule a company out.
- **Signals**: which reasons to reach out count, how recent they must be, and how many points
  they are worth. A brand-new signal scores more than an old one. They come from the
  **signal library** (below).
- **Web mention phrases**: words a company's own website would say, for the "web mention"
  signal (for example "now accepting new patients").
- **Finders** (`sources:` in the file): which free sources the search may use for this
  profile. A finder that is not switched on never runs for it. A new profile starts with only the
  two helpers that look up companies found elsewhere (Tavily web search and the companies' own
  websites); you choose its finders on Sources (Discover sources) or Define ICP.
- **Lists read by Claude** (`claude_sources`, from Discover sources): public lists Claude reads.
- **Funding feeds** (`feeds`, optional): your on/off choice per feed, over the defaults in
  `config.yaml`.
- **id**: the workspace's name in the database, written at the top of the file. It never
  changes, so renaming the file keeps the profile's data.

### The signal library

`gtm/signal_library.yaml` lists every signal and every source My GTM can **really** fetch,
for any kind of business. For each one it says what it is, where it comes from, which part of
the code fetches it, how fresh it must be and how many points it is worth by default, what it
costs, and which business types it suits. Nothing goes in the library unless the code can
fetch it with a real date. The engine and the score use **only** what your profile ticks: a
signal that is off is never fetched and never costs a search.

| Signal | Where it comes from | Suits |
|---|---|---|
| Raised funding | funding news, SEC filings, YC batch | startups |
| Hiring | Greenhouse / Lever / Ashby boards, Hacker News | startups, agencies, ecommerce |
| New service, launch or partner badge | their blog, news | startups, agencies, ecommerce |
| Case study or client win | their blog, news | agencies, startups |
| News, interview or podcast | news (Tavily) | everyone |
| Founder speaks or posts | podcasts, interviews (Tavily) | startups, agencies |
| **New location or opening** | OpenStreetMap opening dates, a dated post on their own blog or news ("opens a new clinic", "expands to a second location", "grand opening") | local, ecommerce |
| **Recently incorporated** | Companies House incorporation date | UK companies |
| **Director change** | Companies House officer records | UK companies |
| **Website or tech change** | their home page, re-read every 30 days: a new tool (booking, shop, chat) appeared | local, ecommerce, anyone |
| **Job ad found via search** | Tavily search (Indeed, their own site): for companies with no job board. 1 credit per company | local, ecommerce, agencies |
| **Web mention of your phrase** | Tavily finds pages that say your phrase; dated by the page. 1 credit per phrase per run | everyone |

"Website or tech change" is the one signal not dated by the source: it is dated the day we
first saw the new tool, and its detail says when we last looked and it was not there.

The example that comes with My GTM is a job seeker's: owners of GTM, outbound, Clay and B2B
marketing agencies with 5-30 people in the US, UK, Ireland, the Netherlands, the Nordics
(Sweden, Norway, Denmark, Finland, Iceland), Canada or the UAE, and founders of US SaaS companies under 50 people (funded or
bootstrapped). Its freshness rules: hiring within 30 days, funding within 6 months, everything
else within 60 days.

Edit profiles on the **Define ICP** page (below), or from the terminal:

```powershell
python -m gtm profiles                  # your profiles; * marks the active one
python -m gtm show-profile              # what the active profile says, and any problems
python -m gtm new-profile "SEO for dentists" --goal service_provider
python -m gtm use-profile seo-for-dentists.yaml
```

You can also open a profile file in any text editor. `show-profile` tells you in plain words
if something is wrong (for example "Add at least one company type").

## Define ICP

The page where you say who you want to meet, and a little about yourself.

**About me** (a card near the top): describe yourself roughly and press **Fill with Claude**,
or fill in the six short fields by hand: what you do, what you want from these people, topics
you can talk about credibly, topics to stay away from (ones you couldn't follow up on), proof
points, and tone. The ice breakers use only these to sound like you. It works the same for everyone, whatever the goal.

1. **Profile**: pick one of your saved profiles to edit, or **＋ New profile** (a new, empty
   workspace). For a new one, **Start from** a goal preset (Job seeker, Service provider,
   Writer/creator, or Custom to start from scratch; it only sets the usual signals, seniority,
   functions and extra decision-maker titles) or **the example profile** (a copy of its filters,
   signals and finders). Next to
   the name is the optional **Short name** for the connection counter.
2. **Describe your ICP in plain English** and press **Fill the filters with Claude**. Claude
   Code (on your own plan, no API key) turns it into the filters below. It also **ranks every
   signal and source in the library** for your ICP, best first, with a one-line reason each,
   and ticks the ones that suit it. For "UK dental clinics with 5-20 staff" it ticks new
   location, website change, incorporated, director change and web mention, uses
   OpenStreetMap and Companies House, and unticks job boards, funding and partner directories.
   Claude may also suggest signals we cannot fetch yet: they are shown greyed out as **idea, not
   available yet** and are never used. Nothing is saved yet. If your Claude usage limit is
   reached it says "try again later"; you can always fill everything in by hand.
3. **Company filters**, one card per kind of company: keywords, countries/regions, headcount
   (quick-pick ranges, or exact numbers), include unknown size, funding stage, raised in the
   last X months, hiring now, founded years, tech stack. **Add another kind of company** for a
   second group (for example agencies and SaaS).
4. **Person filters**: seniority and function, the job ads that count as a hiring signal,
   words that rule a company out, **new people per press** of Find new people, and decision
   makers kept per company.
5. **Signals and finders**: two tables in Claude's order (or the library's). Tick **Use** to
   switch one on or off, and change how many days a signal stays fresh and its points. **Why**
   is Claude's reason (or what it is), **Suits** shows a ✓ when it suits one of your business
   types, **Needs** says which key it needs (and if it is missing from `.env`), and **Cost**
   says what it costs. The web mention phrases are under the signals, with their cost
   (each phrase is 1 Tavily credit per run).
6. **Save** (the warnings above it say what is still missing) and, ticked by default, make it
   the active profile.

## Checking your keys

```powershell
python -m gtm check-keys
```

Tests each free key in `.env` with one cheap call (no Tavily search is used) and checks that
Claude Code is installed and signed in. Each line says OK, MISSING (with where to get the key) or FAILED.
The SEC line shows the exact address it calls: `https://www.sec.gov/Archives/edgar/daily-index/`,
one small page the SEC's robots.txt allows.

## The engine (finding new people)

```powershell
python -m gtm discover                      # every source that is on in your profile
python -m gtm discover --source clay_partners   # just one source
python -m gtm add-daily                     # the same as the "Find new people" button
python -m gtm icebreaker "Jane Doe"          # ice breakers for one person (--no-search, --refresh)
```

Each run works for the active profile only: it reads that profile's finders, keeps what fits
it, and scores that profile's companies. It takes one
or two minutes and prints what each source gave.

**Where it looks** (all free):

| Source | What it gives |
|---|---|
| Y Combinator company list (community source) | startups with website, team size, location, from the public yc-oss list (made by the community, not by YC). YC's own company pages are never read: its terms forbid scraping |
| Clay and Instantly partner directories | partners that build on Clay or Instantly, with website and country |
| Lists read by Claude | companies and named people from public lists you kept on Sources (see Sources) |
| Funding news feeds (tech.eu, Wamda; TechCrunch and BetaKit off by default) | companies that just raised, with the date. Each profile switches feeds on or off on Sources |
| Hacker News "Who is hiring" | this month's job ads that match your hiring keywords |
| Greenhouse, Lever, Ashby job boards | open jobs with the day they were posted, for **every** company found or saved: the board its careers page links to, or the one its domain or name suggests (acme.com -> "acme"). A **guessed** board is kept only if it names the company: Greenhouse gives the board's company name, and on Lever and Ashby the job texts must say the company's name or website. Otherwise it is someone else's board with the same name and is dropped (a saved one is removed). Known boards are read every run; companies without one are tried again every 30 days |
| Company websites | what they do, founded year, team size, tools they use, team page names, dated blog posts, their job board |
| SEC Form D (needs your email in `.env`) | US companies that just raised, with their executive officers, from EDGAR's daily index files (the newest days first; robots.txt disallows the SEC's "latest filings" page, so it is not used). Only operating companies: pooled investment funds, banks, insurers, investment firms and real estate filings are skipped (by the filing's industry group, a filled-in fund type, or a name like "Elm Street Properties LLC"). `python -m gtm remove-funds` finds any already saved and removes them with their people (it asks first, and makes a backup) |
| UK Companies House (free key) | UK companies, their incorporation date, current directors and director changes. UK companies found elsewhere (e.g. on the map) are looked up by name |
| OpenStreetMap (free, no key) | local businesses (clinics, shops, offices, trades) in your countries, by their map tags, with website and address. Each run asks for the next slice of the alphabet, so over the month it covers every country |
| Tavily (free key, 1,000 searches a month) | decision makers from **LinkedIn search-result snippets** (we read the search result text; LinkedIn itself is never opened), dated news, job ads, pages that say your phrases, HubSpot partner pages |

A missing key only skips that source, with a message saying which key to add. Copy
`.env.example` to `.env` and fill in what you have. `.env` is never put on GitHub.

**Directories** (free, read lightly): the Clay partner directory and Instantly experts. A
directory's list is read at most once a week and cached, with a second between requests. Each
partner's own directory page gives its website; the country comes from that page or the company's
own website. The same company in several directories is one company, with every listing kept on
it ("Listed in" facts). **Smartlead and Apollo partner pages are paste only**: Smartlead's terms
forbid "bots or other automated tools", and Apollo's say they "prohibit" web-scraping tools. The
engine never fetches them: copy their page into **Paste a directory page** instead. The Sources
page shows the clause.

**Reading only where it is allowed.** Before any finder runs, and before a company's website or
one of its pages is read, My GTM checks the site's robots.txt (a site without one counts as
allowed). A page robots.txt disallows is never fetched; the run log says "not read, because its
robots.txt does not allow it. Paste its page on Sources instead." A site's own Crawl-delay is kept,
Lever always gets a second between requests and the SEC a short pause. Each finder's terms and
robots check are recorded in the signal library (`check_url`, `terms_note`); a finder whose terms
forbid automated access is marked `terms: forbids` with the exact clause and never runs.

**Spending only where it pays off.** After the free steps (the directory page and the company's
website: what they do, size, location, founders on the team page), every filter a search cannot
change is checked: country, size, funding, excluded words, wrong group. A company that fails costs
0 credits. Only then: a founder search (only if the website named no decision maker), and a news
search (only once the company has a decision maker). News must be real news: list articles,
review, comparison and sales pages, directory and database listings, other companies' blogs and
pages about something else with the same name never count (`python -m gtm recheck-news` checks
saved ones). Each run's log shows every company looked at, the credits spent on it and why, and
whether it was kept: one line under Find new people, and the full table in its fold-out.

**Countries.** A location counts for a region when it names the country ("Boston, United
States"), or, without a country, by a US state or Canadian province after a comma ("Malvern, PA",
"Boston, Massachusetts", "Toronto, ON") or a big city ("Amsterdam", "Dubai", "Copenhagen"). A
company with no location at all gets one from its own website when it can: a structured address,
a US street address, or "based in / headquartered in ...". Vague places ("Global", "Europe")
never match. Two-letter codes count too ("Eskilstuna, SE"), with a known city deciding codes that
are also US states ("Berlin, DE" is Germany). Still nothing? The contact page and the footer are
read for a country, a city or a phone number's country code (+353 Ireland, +31 Netherlands...).
A company type can **Include unknown country** (Define ICP): such companies are kept, 10 points
lower. `python -m gtm recheck-rejected --profile my-profile.yaml` looks again, for free (no
Tavily), at the companies a profile rejected for their country, with today's rules.

**Directory leads without a website** (the HubSpot directory, a pasted page): the website is
found from the name for free (its name as a web address, e.g. `acme.com`, `acme.io`), and kept
only if that site's title names the company and it is not a parked domain. It is saved as a
**low-confidence** fact, because we worked it out. The HubSpot finder reads partner pages and the
partner names inside its list pages ("The 23 Best ... Agencies in Utah"), never the list titles.
The web-mention finder skips list articles ("Top 10 Best Clay Agencies in Denmark") and company
databases, counts the phrase's words in any order, and takes the country from the result's title.

**The rules it follows:**

- **Only what fits.** Every company is checked against your profile's filters. A company the
  engine looked into that did not fit is not looked at again for 30 days.
- **Never twice.** In a profile, the same website (acme.com, www.acme.com/about) or the same name
  is the same company. Someone you marked Not a fit, or sent a request to, is never added again,
  in any profile.
- **Wrong group.** A company that is clearly another kind of business than the profile is for
  is not added (see "Profiles are separate workspaces").
- **Decision makers only, by their own title.** Founders, owners, CEOs and the Head/VP levels
  you chose, at most 2 per company (your profile's setting), best title first. The badge says
  "Agency owner" only when their title says owner, founder or CEO; anyone else shows the company
  type ("Agency"). No email addresses are ever guessed or stored.
  `python -m gtm tidy-people` shows saved people who don't meet this (not a decision maker by
  title, a broken or duplicate name, or over the limit). It changes nothing until you add
  `--yes`, makes a backup first, never removes anyone you already worked with (request sent,
  status, notes, ice breakers...) and never touches anyone you marked Not a fit.
- **Fresh, dated signals only.** A job ad must be from the last 30 days and still open (a job
  page that has gone is removed on the next run), funding from the last 6 months, anything else
  from the last 60 days (your profile can change these). A source with no real date makes no
  signal.
- **The score (0-100), by plain rules:** 25 for fitting your filters, +5 if the size is known,
  up to +60 for the best fresh signal (worth half when it is at the end of its window, and half
  again if its date looks doubtful), +5 for each other fresh signal (up to two). A company that
  does not fit scores 0.
- **Why now** is the best fresh signal, with its source link.
- **Credits are said before they are spent.** `discover`, `add-daily` and the **Find new people**
  button say up front whether they may spend Tavily credits (and up to how many). Use
  `python -m gtm discover --no-search`, `add-daily --no-search` or the **No Tavily credits**
  switch on Today to spend none. Even a run of one source (`--source sec_form_d`) looks up
  people and news for the new companies it finds, so it can spend credits unless you add
  `--no-search`.
- **One cap for everything.** Every Tavily use (people, news, job ads, your phrases, HubSpot
  pages) goes through one function that refuses the search once the run has spent its 25.
- **Tavily's own count lags behind.** A search can take a while to show in your Tavily account
  and on its dashboard. So each search records the credits Tavily says it charged, and until the
  account catches up My GTM shows both: "52 + 10 this session = 62". The account is read again
  at the end of every run.
- **Free searches are counted, with your real Tavily number.** The Today page, `discover`,
  `add-daily` and `check-keys` all read the count from your Tavily account (a free call that
  uses no search), so it matches your Tavily dashboard even if you use the same key elsewhere.
  If the account cannot be read, the page says it is showing My GTM's own count. Each run spends
  at most 25 searches (HubSpot pages, people, news, job ads, phrases together), says how many
  credits it used, and stops 50 short of your monthly limit.
- **Fair turns.** Each run looks closely at up to 15 new companies, shared between your company
  types, so thousands of startups never crowd out the agencies. The rest wait for the next run.

New people **wait** until **Find new people** gives them a place on Today. The People page
tells you how many are waiting.

## Ice breakers

Press the teal **▶** on a Today card (it opens a pop-up), open the **Ice breakers** tab in a
person's panel on the People page, or run `python -m gtm icebreaker "Jane Doe"` (or their id).
It only runs when you press it, for that one person: never in bulk, never on a schedule.

**1. It gathers public facts by itself** (you don't have to paste anything):
- free first: the company's saved signals with their sources, and the company's own About,
  Blog and News pages (read once, then saved)
- then up to **3 Tavily searches** on the person's name and company: recent posts, podcasts,
  interviews, talks. LinkedIn only as **search snippets**: we read the result text and keep a
  Google search link; a linkedin.com page is never opened. Public X posts and personal sites
  are fine.

Before it runs, it says **"May spend up to 3 Tavily credits"** (or that it is free). The
searches count towards the same Tavily limits as the engine, and the **No Tavily credits**
switch (`--no-search`) skips them. Everything found is saved with its source link and date,
so pressing again, or writing new ice breakers, costs nothing. **Refresh: search again**
(`--refresh`) looks again for new facts. The LinkedIn text box in the panel stays optional,
for things you copy in yourself (like a post).

**2. Claude writes them** (one `claude -p` call on your own plan). Its rules are in
`.claude/commands/icebreaker.md`; the same file is the `/icebreaker` command if you use
Claude Code yourself. Claude gets your goal, your **About me** fields from the active profile
(set them on Define ICP: a few short lines, so the request stays small) and a numbered list of
real facts. Nothing about you is in the code: the angle comes from your **Topics** and **What I
want**, a line that touches a **Stay away from** topic is removed, and it uses your **Tone**.
A writer, a recruiter and a developer get different ice breakers for the same person. It writes:
- **What they care about**: 3 to 5 short bullets, each with its source link
- **3 to 5 ice breakers**, a mix of a comment on a recent post, a connection note (under 300
  characters) and a genuine question. Each uses one real, specific fact and shows its source.

Each fact is marked **by them** (their own post, profile, interview, podcast, talk, personal
site, or text you pasted) or **about them** (someone else's post, an article, a saved signal).
"By them" facts come first and Claude is told to prefer them; an "about them" fact must say
whose it is. Facts about someone else with the same name are ignored.

Ice breakers are written **from your About me angle**: at least one connects to your own field
(for a GTM person: go-to-market, growth, how they found customers), and none asks a deep
technical question you couldn't follow up on. No flattery, no pitch, no asking for a job, no
"I came across your profile". If the facts are thin, it says so and writes fewer.

Plain code then checks every line and removes it if it points to no real fact, **uses a number
or a name that is not in the text of the fact it cites** (for example "1,000 customers" when
the fact never says 1,000), is a connection note of 300 characters or more, or has flattery,
a pitch, a job request or a stock opener. It also warns if none of them connects to your field.
The message says how many were removed and why. The source shown is always the one
My GTM saved for that fact, never a link Claude wrote. If your Claude usage limit is reached,
it says "try again later" and keeps what was written before.

**3. Using them**: each ice breaker has a **Copy** button (top right of the text) and a
**Used** tick. The panel shows the date they were written, where the facts came from, and
every fact found (under **Facts we found**). Deleting a person also deletes their ice breakers
and the facts found for them.

## Tests

`python -m pytest -q` runs every test. The tests can never spend anything: before each test,
`tests/conftest.py` hides your `.env` and API keys, blocks the internet (any web request or
connection that leaves your computer fails at once), blocks starting any program (such as
`claude`) and blocks Claude. So a test can never sit waiting on the network or a program:
it fails straight away with a message saying what it tried. Each test also starts with no
robots.txt answers remembered and no pauses between requests. The whole suite takes one to two
minutes; if it takes much longer, something else on the computer is busy (a long-running
Claude Code session, for example, can use two CPU cores by itself). They never touch your database either: each test uses a
temporary one: `tests/conftest.py` stops any test that tries to open `data/pipeline.db`, and
gives every test a temporary profiles folder holding only the example, so your own profiles are
never read.

Two tests walk a whole flow like a person would: `tests/test_first_run.py` is a brand-new user
(no keys, no profile) going Setup > Define ICP > Sources > Today with the Getting started box, and
`tests/test_dental_demo.py` runs the dental demo profile from Discover sources to four clinic owners
on Today, on the made-up web and made-up Claude answers, and checks no other address was asked for.

## Your data and privacy

Everything is stored in one file on your computer, `data/pipeline.db`. It is never put on
GitHub. We keep only what outreach needs (name, role, company, a LinkedIn link, public
signals with their sources, your notes) and never collect emails or phone numbers. To delete
someone completely, use **Delete this person** on the People page (or
`python -m gtm delete-person <id>`).
