"""TEMPORARY page for Step 1: shows the new tables so you can check the data moved over.
The real pages (Today, Review, People, Companies) replace this in Step 3."""
import pandas as pd
import streamlit as st

from gtm import db
from gtm.ui import apply_theme, page_header, striped

apply_theme()
conn = db.connect()

page_header("Data check", "Temporary page. The real pages arrive in Step 3.")


def table(sql: str) -> pd.DataFrame:
    return striped(pd.DataFrame([dict(r) for r in conn.execute(sql)]))


st.header("People")
st.dataframe(table(
    "SELECT p.name AS Person, p.person_type, p.role, c.name AS company, p.why_now, p.status, p.skip_reason, "
    "p.date_added, p.request_sent FROM people p JOIN companies c ON c.id = p.company_id "
    "ORDER BY p.date_added DESC, p.id"), hide_index=True, width="stretch")

st.header("Companies")
st.dataframe(table(
    "SELECT name AS Company, company_type, country, headcount, funding_status, last_funding, tech_stack, "
    "founded_year, score, date_found FROM companies ORDER BY name"), hide_index=True, width="stretch")

st.header("Signals and their date check")
st.dataframe(table(
    "SELECT c.name AS Company, s.kind, s.title, s.signal_date, s.source_date, s.confidence, s.date_check, s.url "
    "FROM signals s JOIN companies c ON c.id = s.company_id ORDER BY s.confidence, c.name"),
    hide_index=True, width="stretch", column_config={"url": st.column_config.LinkColumn("source")})

st.header("Sources behind the rows (facts)")
st.dataframe(table(
    "SELECT p.name AS Person, c.name AS company, f.field, f.value, f.confidence, f.source_url "
    "FROM facts f JOIN companies c ON c.id = f.company_id LEFT JOIN people p ON p.id = f.person_id "
    "ORDER BY c.name, f.field"), hide_index=True, width="stretch",
    column_config={"source_url": st.column_config.LinkColumn("source")})
