"""TEMPORARY page for Step 2: every piece of the look in one place, with sample values.
Removed in Step 3 once the real pages use these pieces."""
from datetime import date

import pandas as pd
import streamlit as st

from gtm import db
from gtm.ui import (TYPE_BADGES, STATUS_BADGES, apply_theme, card, confidence_badge,
                    icebreaker_button, page_header, stat_card, status_badge, striped, type_badge)

apply_theme()
page_header("Style preview", "Sample values only. This page goes away in Step 3.")

st.header("Stat cards")
cols = st.columns(4)
with cols[0]:
    stat_card("Added today", 20, "blue", "New people on today's list")
with cols[1]:
    stat_card("Requests sent", 14, "teal", "This week")
with cols[2]:
    stat_card("Waiting for reply", 9, "amber", "Request sent, not connected yet")
with cols[3]:
    stat_card("In conversation", 3, "green", "Talking now")

st.header("Badges")
st.markdown("**Type:** &nbsp;" + " &nbsp;".join(type_badge(k) for k in ["agency_owner", "saas_founder"]),
            unsafe_allow_html=True)
st.markdown("**Status:** &nbsp;" + " &nbsp;".join(status_badge(s) for s in db.STATUSES), unsafe_allow_html=True)
st.markdown("**Confidence:** &nbsp;" + " &nbsp;".join(confidence_badge(c) for c in ["high", "medium", "low"]),
            unsafe_allow_html=True)

st.header("A table")
sample = pd.DataFrame([
    {"Person": "Sample Person 1", "Type": "Agency owner", "Company": "Example Agency", "Status": "To connect"},
    {"Person": "Sample Person 2", "Type": "SaaS founder", "Company": "Example SaaS", "Status": "Request sent"},
    {"Person": "Sample Person 3", "Type": "Agency owner", "Company": "Another Agency", "Status": "Connected"},
    {"Person": "Sample Person 4", "Type": "SaaS founder", "Company": "Another SaaS", "Status": "In conversation"},
])
st.dataframe(striped(sample), hide_index=True, width="stretch")

st.header("A person row inside a card")
with card("sample_row"):
    a, b, c, d, e = st.columns([3, 2, 2, 2, 1], vertical_alignment="center")
    a.markdown(f"**Sample Person 1** &nbsp; {type_badge('agency_owner')}<br>"
               f"<span style='color:#64748B'>Example Agency · New: became a Clay partner 🔗</span>",
               unsafe_allow_html=True)
    b.toggle("Request sent", key="sample_toggle")
    c.selectbox("Status", db.STATUSES, key="sample_status", label_visibility="collapsed")
    d.date_input("Follow up", date.today(), key="sample_date", label_visibility="collapsed")
    with e:
        icebreaker_button("sample")
st.button("A main (blue) button", type="primary")
st.button("A secondary button")
