# How My GTM works

A plain-language guide. It grows as each page is built.

## The idea in one paragraph

My GTM is a free table that helps you grow your LinkedIn network with the right people:
owners of GTM, outbound, Clay and B2B marketing agencies (any country), and founders of
small US SaaS companies. It finds companies first, then the people behind them. Every day
up to 20 new people join your Today list, best first. There is no approval step. You send connection requests yourself, by hand, on
LinkedIn. The tool never visits LinkedIn; it only finds, reminds and suggests.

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

- their name, type (purple = agency owner, blue = SaaS founder), company and role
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

- **Filters**: search (name, what they do or tech stack), type (agency or SaaS), country and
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

## Your data and privacy

Everything is stored in one file on your computer, `data/pipeline.db`. It is never put on
GitHub. We keep only what outreach needs (name, role, company, a LinkedIn link, public
signals with their sources, your notes) and never collect emails or phone numbers. To delete
someone completely, use **Delete this person** on the People page (or
`python -m gtm delete-person <id>`).
