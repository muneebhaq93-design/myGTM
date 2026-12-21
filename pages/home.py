"""Home: four numbers at a glance and a short list of what to do next."""
from datetime import date

import streamlit as st

from gtm import db, pipeline
from gtm.config import load_config
from gtm.ui import apply_theme, card, stage_badge, stat_card

apply_theme()

conn = db.connect()
companies = pipeline.load_companies(conn, load_config())
today = date.today().isoformat()

st.title("My GTM")
st.caption(f"Today is {date.today():%A %d %B %Y}. Every LinkedIn step below is one you do by hand.")

if not companies:
    st.info("No companies yet. In a terminal run:  `python -m gtm import-csv data/seed_companies.csv`")
    st.stop()

# ---- Four stat cards ---------------------------------------------------------
active = [c for c in companies if c["stage"] != "Parked"]
cols = st.columns(4)
with cols[0]:
    stat_card("Companies", len(active), f"{len(companies) - len(active)} parked")
with cols[1]:
    stat_card("In conversation", sum(pipeline.in_conversation(c) for c in companies), "Talking or role discussed")
with cols[2]:
    stat_card("Follow-ups due", sum(pipeline.is_due(c, today) for c in companies), "Today or overdue")
with cols[3]:
    stat_card("Missing research brief", sum(not c["brief"] for c in active), "Run /research <company>")

# ---- Next best actions -------------------------------------------------------
st.header("Next best actions")

actions = pipeline.next_best_actions(companies, today)
if not actions:
    st.caption("Nothing to do right now. Add companies or un-park one.")

for i, a in enumerate(actions):
    with card(f"action_{i}"):
        left, right = st.columns([5, 1], vertical_alignment="center")
        with left:
            st.markdown(f"**{a['text']}** &nbsp; {stage_badge(a['stage'])}", unsafe_allow_html=True)
            st.caption(a["why"])
        with right:
            # Remember which company was clicked, then jump to the Companies page.
            if st.button("Open", key=f"open_{a['company_id']}", width="stretch"):
                st.session_state["selected_company_id"] = a["company_id"]
                st.switch_page("pages/companies.py")
