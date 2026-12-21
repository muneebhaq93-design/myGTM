# GTM signal dashboard

A free, personal tool for a GTM / RevOps job search. It:

1. **Finds companies** that are hiring for GTM roles (public Greenhouse, Lever and Ashby job
   boards) or that recently raised money (free funding-news RSS feeds).
2. **Helps research founders** with a Claude Code command, `/research <company>`, that writes
   an engagement brief: what they do, recent news, what the founder cares about, and ideas
   for useful comments.
3. **Tracks warm engagement** in a Streamlit dashboard: follow, engage, connect, talk.

It never scrapes LinkedIn. You do every LinkedIn action yourself.

## Quick start (Windows PowerShell)

```powershell
python -m pip install -r requirements.txt
python -m gtm import-csv data/seed_companies.csv
streamlit run app.py
```

## Commands

```powershell
python -m gtm fetch-funding          # read funding news feeds in config.yaml
python -m gtm fetch-jobs             # check job boards listed in config.yaml
python -m gtm add-company "Acme" --hq "London" --size 25 --priority A
python -m gtm add-founder "Acme" "Jane Doe" --role CEO
python -m gtm list
python -m gtm export-csv             # for Google Sheets
python -m pytest -q                  # run tests
```
