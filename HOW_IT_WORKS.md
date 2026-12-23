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

## Your data and privacy

Everything is stored in one file on your computer, `data/pipeline.db`. It is never put on
GitHub. We keep only what outreach needs (name, role, company, a LinkedIn link, public
signals with their sources, your notes) and never collect emails or phone numbers. To delete
someone completely: `python -m gtm delete-person <id>` (a button is coming on the People page).
