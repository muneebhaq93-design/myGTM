---
description: Research a company and its founder, then save an engagement brief
argument-hint: <company name>
---
Research **$ARGUMENTS** for a warm LinkedIn engagement plan (not a cold pitch).

Rules: do NOT open or fetch linkedin.com in any form. Use web search, the company website,
press releases, funding news, podcasts, blog posts, and the founder's public talks or X/Twitter.
Free sources only.

1. Check what we already have: `python -m gtm list` and look at the company in data/pipeline.db.
2. Research and write a brief in Markdown with these sections:
   - **What they do and sell** (2-3 sentences, who buys it)
   - **Stage and recent news** (funding, launches, hires; with dates and source links)
   - **Remote fit** (evidence they hire remotely or internationally, or "unknown")
   - **Founder: what they care about** (themes they talk about publicly, with links)
   - **Likely GTM / RevOps pain** (what a 20-100 person team at this stage usually struggles with)
   - **5 engagement ideas** (specific, useful comments or questions tied to their topics)
   - **How I could help** (one paragraph connecting a GHL / marketing automation to RevOps
     background to their situation)
3. Save it: write the brief to a temp file and run
   `python -m gtm set-brief "<company>" --file <tempfile>`.
   Add any founders found with `python -m gtm add-founder "<company>" "<name>" --role "<role>"`.
4. Show me the brief and tell me the first action to take today.
