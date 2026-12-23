"""Pieces of the detail panels shared by the People and Companies pages, so a company
looks the same wherever you open it."""
from html import escape

import streamlit as st

from . import db, queries
from .ui import confidence_badge, type_badge


def website_link(website: str | None) -> str:
    """'kettlebrook.example' -> a clickable link. Text that is not a web address stays plain."""
    site = (website or "").strip()
    if not site or " " in site:
        return escape(site)
    url = site if site.startswith(("http://", "https://")) else f"https://{site}"
    return f'<a href="{escape(url)}" target="_blank">{escape(site)}</a>'


def company_facts(company: dict) -> None:
    """Type, country, size, founded, funding, tech stack, website; then what they do and your notes."""
    facts = [("Type", type_badge(company["company_type"])),
             ("Country", escape(company["country"] or "")),
             ("Headcount", escape(company["headcount"] or "")),
             ("Founded", company["founded_year"] or ""),
             ("Funding", escape(company["last_funding"] or company["funding_status"] or "")),
             ("Tech stack", escape(company["tech_stack"] or "")),
             ("Website", website_link(company["website"]))]
    unknown = "<span style='color:#94A3B8'>unknown</span>"
    # One compact block, one fact per line.
    st.markdown("<br>".join(f"<b>{label}:</b> {value or unknown}" for label, value in facts),
                unsafe_allow_html=True)
    if company["what_they_do"]:
        st.write(company["what_they_do"])
    if company["research_notes"]:
        with st.expander("Your research notes"):
            st.write(company["research_notes"])


def sources(conn, company_id: int, person_id: int | None = None) -> None:
    """Every enriched fact with its confidence label and 🔗 source link (company facts,
    plus the person's own facts if a person is given)."""
    facts = db.facts_for(conn, company_id)
    if person_id:
        facts += db.facts_for(conn, company_id, person_id)
    if not facts:
        st.caption("No enriched facts yet.")
        return
    lines = []
    for f in facts:
        src = f' <a href="{escape(f["source_url"])}" target="_blank">🔗</a>' if f["source_url"] else ""
        lines.append(f"<div style='margin:0.3rem 0'>{confidence_badge(f['confidence'])} &nbsp;"
                     f"<b>{escape(f['field'].replace('_', ' '))}:</b> {escape(f['value'])}{src}</div>")
    st.markdown("".join(lines), unsafe_allow_html=True)


def signals(conn, company_id: int) -> None:
    """A company's signals, newest first, with confidence and (if low) the reason in red."""
    sigs = queries.company_signals(conn, company_id)
    if not sigs:
        st.caption("No signals yet.")
        return
    for s in sigs:
        link = f' <a href="{escape(s["url"])}" target="_blank">🔗</a>' if s["url"] else ""
        note = (f"<br><span style='color:#B91C1C;font-size:0.85rem'>{escape(s['date_check'] or '')}</span>"
                if s["confidence"] == "low" else "")
        when = f" · {s['signal_date']}" if s["signal_date"] else ""
        st.markdown(f"{confidence_badge(s['confidence'])} &nbsp;<b>{db.SIGNAL_KINDS.get(s['kind'], s['kind'])}</b>"
                    f"{when}<br>{escape(s['title'])}{link}{note}", unsafe_allow_html=True)
