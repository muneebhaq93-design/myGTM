"""Companies. PLACEHOLDER: the real table and detail panel are built in Page 2.

For now it only shows the company you opened from Home, so the "Open" buttons work.
"""
import streamlit as st

from gtm import db
from gtm.ui import apply_theme, stage_badge

apply_theme()
conn = db.connect()

st.title("Companies")
st.info("This page is being redesigned next. For now it shows the company you opened.")

company_id = st.session_state.get("selected_company_id")
row = conn.execute("SELECT * FROM companies WHERE id = ?", (company_id,)).fetchone() if company_id else None
if row:
    st.markdown(f"### {row['name']} &nbsp; {stage_badge(row['stage'])}", unsafe_allow_html=True)
    st.write(row["what_they_do"] or "")
else:
    st.caption("Open a company from the Home page.")
