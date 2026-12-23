# My GTM build log

Short notes on what was built each day, written so they can become LinkedIn posts.

## 2026-12-21: New look and a Home page that says what to do next
Renamed the project to My GTM and began turning a single crowded dashboard into a multi-page app with a sidebar menu. I set up one shared theme (calm blue palette, Inter font, white cards, coloured stage badges) so every page will look the same. The new Home page shows four numbers that matter (companies, in conversation, follow-ups due, missing research) and a "next best actions" list in plain English, like "Follow Rosa Lindqvist at Brambleworks", with a button that opens the company.

## 2026-12-21: A Companies page you can actually scan
Replaced a 10-column wall of data with a five-column table (company, priority, stage, HQ, score) and one row of filters: search, stage and priority. Clicking a company opens a panel on the right with tabs for the overview (signals, founders, engagement angles), the research brief, and an update form that logs what I did and when the next step is due. Stages are colour-coded the same way everywhere, so I can see at a glance who is cold, warm or in conversation.

## 2026-12-21: Pivot. From a job-hunt tracker to a people-first network builder
Changed direction: My GTM is now a free, Clay-style table for growing my LinkedIn network with agency owners and US SaaS founders. I rebuilt the database around two linked tables, companies and people, where every enriched fact keeps its source link and a confidence label set by simple rules (two sources agree = high), with no AI guessing. The old data moved over automatically with a backup first, and I fixed a small import bug that had split one founder into two people because of a semicolon inside brackets.
Then I tightened the data before saving it. Headcounts are now always a number or a standard range (1-10, 11-50...), with guesses marked low confidence and the original wording kept. Every signal is now date-checked against its source page: that caught a funding round linked to the wrong year's article, a job post that no longer exists, and a hiring signal pointing at an unrelated blog post.

## 2026-12-21: Giving My GTM a proper look
Built one shared "Calm Ocean" theme that every page uses: a deep navy sidebar with a bright blue active page, a blue-to-teal header band behind each title, and the Inter font. Stat cards now have soft tints and a bold coloured edge (blue for added today, teal for requests sent, amber for waiting, green for in conversation), and every person gets coloured badges for their type and status, so I can read a row at a glance. The small detail I like most: the ▶ button that writes ice breakers is teal, so the one "AI" action stands out from everything else.

## 2026-12-23: A Today page built for doing, not reading
Built the page I'll open every morning: five numbers at the top, then today's new people, follow-ups that are due, and anyone from earlier days I haven't contacted yet. Each person is one card with their why-now reason and its source, a LinkedIn button, a "Sent" switch that saves today's date, a status dropdown and a follow-up date, and everything saves the moment I touch it. Testing it caught two real problems: cards vanished the instant I changed them (so "undo" was impossible), and saving from a switch crashed because of how the database is shared between threads. Both are fixed, and anyone I touch today now stays on the page until tomorrow.
