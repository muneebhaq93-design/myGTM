# How My GTM works

A plain-language guide. It grows as each page is built.

## The idea in one paragraph

My GTM is a free table for going to market as one person, by growing your LinkedIn network
with your ICP (the people you most want to meet). A job seeker, a freelancer or a writer each
describe their own ICP in a profile (see "Your ICP profile" below); the example that comes
with it targets agency owners and small US SaaS founders. It finds companies first, then the
people behind them. Up to 20 new people at a time join your Today list, best first. There is
no approval step. You send connection requests yourself, by hand, on LinkedIn. The tool never visits LinkedIn; it only finds, reminds and suggests.

## Starting it

```powershell
streamlit run app.py
```

Your browser opens on the **Today** page. The menu on the left switches pages.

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

## Today

The page you will use every day.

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
- **Sent**: turn it on after you send the request on LinkedIn. It saves today's date and moves
  them to "Request sent". Turn it off again to undo.
- **Status**: change it as things move along
- **Follow up**: pick a date and they will appear under "Follow-ups due" on that day. To remove
  the date, click the small **×** inside the date box. The Sent switch never sets or removes
  a follow-up date; the two are separate.
- **▶**: ice breakers (coming in Step 5)
- **Not a fit**: click it, then (optionally) one reason: wrong size, wrong region, not GTM,
  inactive or other. The person leaves Today straight away and a message offers **Undo**.
  They are never deleted and the engine will never suggest them again. You will find them
  later on the People page under "Not a fit", where you can restore them. Choosing "Skip" in
  the status list does the same, without a reason.

Everything saves the moment you change it. There is no Save button. Anyone you change today
stays on the page until tomorrow, so nothing disappears while you are working and you can
always undo.

## People

Everyone on your list, newest first, with the person's name in the first column.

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

Every company found. Discovery starts with companies; outreach happens with their people.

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
  The first type gets a purple badge, the second blue, and so on.
- **People** (seniority and function): who counts as a decision maker. Owners, founders and
  C-level always count if you chose them; VP, Head, Director and Manager only in the functions
  you chose (for example Head of Sales, but not Head of Engineering). Only these people get added.
- **Hiring keywords**: job ads with these words count as a hiring signal.
- **Exclusions**: words that rule a company out.
- **Signals**: which reasons to reach out count, how recent they must be, and how many points
  they are worth. A brand-new signal scores more than an old one.
- **Sources**: which free sources the search may use.

The example that comes with My GTM is a job seeker's: owners of GTM, outbound, Clay and B2B
marketing agencies with 5-30 people in the US, UK, Ireland, the Netherlands, the Nordics
(Sweden, Norway, Denmark, Finland, Iceland), Canada or the UAE, and founders of US SaaS companies under 50 people (funded or
bootstrapped). Its freshness rules: hiring within 30 days, funding within 6 months, everything
else within 60 days.

For now you manage profiles from the terminal. A **Define ICP** page with the same filters
comes next (Part C):

```powershell
python -m gtm profiles                  # your profiles; * marks the active one
python -m gtm show-profile              # what the active profile says, and any problems
python -m gtm new-profile "SEO for dentists" --goal service_provider
python -m gtm use-profile seo-for-dentists.yaml
```

You can also open a profile file in any text editor. `show-profile` tells you in plain words
if something is wrong (for example "Add at least one company type").

## The engine (finding new people)

```powershell
python -m gtm discover                      # every source that is on in your profile
python -m gtm discover --source clay_partners   # just one source
```

Each run reads free sources, keeps what fits your active profile, and scores it. It takes one
or two minutes and prints what each source gave.

**Where it looks** (all free):

| Source | What it gives |
|---|---|
| Y Combinator company list | startups with website, team size, location; founders from their YC page |
| Clay partner directory | agencies that build on Clay, with website and country |
| Funding news (TechCrunch, tech.eu feeds) | companies that just raised, with the date |
| Hacker News "Who is hiring" | this month's job ads that match your hiring keywords |
| Greenhouse, Lever, Ashby job boards | open jobs with the day they were posted, for **every** company found or saved: the board its careers page links to, or the one its domain or name suggests (acme.com -> "acme"). Known boards are read every run; companies without one are tried again every 30 days |
| Company websites | what they do, founded year, team size, tools they use, team page names, dated blog posts, their job board |
| SEC Form D (needs your email in `.env`) | US companies that just raised, with their executive officers |
| UK Companies House (free key) | UK companies and their current directors |
| Tavily (free key, 1,000 searches a month) | decision makers from **LinkedIn search-result snippets** (we read the search result text; LinkedIn itself is never opened), dated news, HubSpot partner pages |

A missing key only skips that source, with a message saying which key to add. Copy
`.env.example` to `.env` and fill in what you have. `.env` is never put on GitHub.

**The rules it follows:**

- **Only what fits.** Every company is checked against your profile's filters. A company the
  engine looked into that did not fit is not looked at again for 30 days.
- **Never twice.** The same website (acme.com, www.acme.com/about) or the same name is the same
  company. Someone you marked Not a fit is never added again.
- **Decision makers only.** Founders, owners, CEOs and the Head/VP levels you chose. No email
  addresses are ever guessed or stored.
- **Fresh, dated signals only.** A job ad must be from the last 30 days and still open (a job
  page that has gone is removed on the next run), funding from the last 6 months, anything else
  from the last 60 days (your profile can change these). A source with no real date makes no
  signal.
- **The score (0-100), by plain rules:** 25 for fitting your filters, +5 if the size is known,
  up to +60 for the best fresh signal (worth half when it is at the end of its window, and half
  again if its date looks doubtful), +5 for each other fresh signal (up to two). A company that
  does not fit scores 0.
- **Why now** is the best fresh signal, with its source link.
- **Free searches are counted.** Each run spends at most 25 Tavily searches (HubSpot pages,
  people, news together) and says how many it used; it stops 50 short of the monthly 1,000.
- **Fair turns.** Each run looks closely at up to 15 new companies, shared between your company
  types, so thousands of startups never crowd out the agencies. The rest wait for the next run.

New people **wait** until they get a place on Today (the "Find new people" button comes in
Part C). The People page tells you how many are waiting.

## Your data and privacy

Everything is stored in one file on your computer, `data/pipeline.db`. It is never put on
GitHub. We keep only what outreach needs (name, role, company, a LinkedIn link, public
signals with their sources, your notes) and never collect emails or phone numbers. To delete
someone completely, use **Delete this person** on the People page (or
`python -m gtm delete-person <id>`).
