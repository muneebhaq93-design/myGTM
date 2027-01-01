"""Companies: every company found, with type, country, size, funding, tech stack, signals,
score and how many people. Click a company to see its details, sources and people."""
from html import escape

import pandas as pd
import streamlit as st

from gtm import db, panels, profiles, queries
from gtm.ui import apply_theme, card, page_header, status_badge, text, type_badge, need_a_profile

apply_theme()
need_a_profile()   # these pages work inside one profile: none yet = a pointer to Define ICP
conn = db.connect()
profile = profiles.active()   # the company types come from your ICP profile
companies = queries.all_companies(conn, profile["id"])   # this profile's workspace only

page_header("Companies", f"{len(companies)} companies found. Discovery starts here; outreach happens with their people.")

# ---- Filters -----------------------------------------------------------------------------
# Companies the engine found for this profile but did not add, because they clearly belong
# to another group (another kind of business than this profile is for).
skipped_group = queries.wrong_group(conn, profile["id"])
if skipped_group:
    with st.expander(f"Skipped: wrong group ({len(skipped_group)})"):
        st.caption("Found for this profile but not added: they clearly belong to another group.")
        st.dataframe(pd.DataFrame([{"Company": r["name"], "Why": r["reason"], "Checked": r["checked_on"]}
                                   for r in skipped_group]), hide_index=True, width="stretch")

f1, f2, f3, f4 = st.columns([2.4, 1.3, 1.5, 1.5], vertical_alignment="bottom")
search = f1.text_input("Search", placeholder="Company, what they do or tech stack")
kinds = {t["label"]: t["key"] for t in profile["company_types"]}
kind = f2.selectbox("Type", ["All"] + list(kinds))
countries = sorted({c["country"] for c in companies if c["country"]})
country = f3.selectbox("Country", ["All"] + countries)
funding = f4.selectbox("Funding", ["All", "Funded", "Bootstrapped", "Unknown"])


def keep(c: dict) -> bool:
    """True if a company passes every filter."""
    text = f"{c['name']} {c['what_they_do'] or ''} {c['tech_stack'] or ''}".lower()
    if search and search.lower() not in text:
        return False
    if kind != "All" and c["company_type"] != kinds[kind]:
        return False
    if country != "All" and c["country"] != country:
        return False
    if funding != "All" and (c["funding_status"] or "unknown") != funding.lower():
        return False
    return True


rows = [c for c in companies if keep(c)]

# ---- Table (left) and detail panel (right) -------------------------------------------------
left, right = st.columns([1.7, 1], gap="large")

with left:
    st.caption(f"{len(rows)} of {len(companies)} shown · click a company for details")
    table = pd.DataFrame([{
        "Company": c["name"],
        "Type": profiles.type_label(profile, c["company_type"]),
        "Country": c["country"] or "",
        "Headcount": c["headcount"] or "",
        "Funding": (c["funding_status"] or "unknown").capitalize(),
        "Tech stack": c["tech_stack"] or "",
        "Top signal": c["top_signal"],
        "Signals": c["signal_count"],
        "Score": c["score"],
        "People": c["people_count"],
    # Short columns first, long text last, so the numbers are visible without scrolling.
    } for c in rows], columns=["Company", "Type", "Country", "Headcount", "Funding", "Score", "People",
                               "Signals", "Tech stack", "Top signal"])

    # Same approach as the People page: re-highlight the open company, click any cell to open.
    open_id = st.session_state.get("company_id")
    ids = [c["id"] for c in rows]
    default = {"selection": {"rows": [ids.index(open_id)]}} if open_id in ids else None
    event = st.dataframe(
        table, hide_index=True, width="stretch",
        height=min(38 + 35 * max(len(rows), 1), 640),
        on_select="rerun", selection_mode=["single-row", "single-cell"], selection_default=default,
        key=f"companies_table_{search}_{kind}_{country}_{funding}",
        column_config={
            "Company": st.column_config.TextColumn(width="medium"),
            "Top signal": st.column_config.TextColumn(width="large"),
            "Signals": st.column_config.NumberColumn(width="small"),
            "People": st.column_config.NumberColumn(width="small"),
            # The score arrives with the engine (Step 4); until then the bar is empty.
            "Score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d", width="small"),
        },
    )

picked = event.selection.rows or [cell[0] for cell in event.selection.cells]
if picked and picked[0] < len(rows):
    st.session_state["company_id"] = rows[picked[0]]["id"]
c = next((x for x in companies if x["id"] == st.session_state.get("company_id")), None)


def open_person(pid: int, skipped: bool) -> None:
    """Jump to the People page with this person open."""
    st.session_state["person_id"] = pid
    st.session_state["people_view"] = "Not a fit" if skipped else "On my list"
    # Clear the People table's remembered row (see forget_table_selection on that page).
    st.session_state["table_version"] = st.session_state.get("table_version", 0) + 1


with right:
    if c is None:
        st.caption("Click a company in the table to see its details here.")
        st.stop()

    with card("company_detail"):
        found = f"Found {c['date_found'] or 'on an unknown date'}"
        found += f" · score {c['score']}" if c["score"] is not None else ""
        st.markdown(f"<div class='gtm-name'>{escape(c['name'])}</div>"
                    f"<div class='gtm-gap'>{text(found, 'muted')}</div>",
                    unsafe_allow_html=True)
        tab_co, tab_sig, tab_people = st.tabs(["Company", "Signals", f"People ({c['people_count']})"])
        with tab_co:
            panels.company_facts(c)
            st.markdown("#### Sources")
            panels.sources(conn, c["id"])
        with tab_sig:
            panels.signals(conn, c["id"])
        with tab_people:
            people = queries.company_people(conn, c["id"])
            if not people:
                st.caption("No people found at this company yet.")
            for p in people:
                who, btn = st.columns([3, 1], vertical_alignment="center")
                role = "<br>" + text(escape(p["role"]), "muted") if p["role"] else ""
                reason = f" ({escape(p['skip_reason'])})" if p["status"] == "Skip" and p["skip_reason"] else ""
                who.markdown(f"<b>{escape(p['name'])}</b> &nbsp;{type_badge(p['person_type'], person=True, role=p['role'])} "
                             f"{status_badge(p['status'])}{reason}{role}", unsafe_allow_html=True)
                if btn.button("Open", key=f"open_person_{p['id']}", width="stretch",
                              on_click=open_person, args=(p["id"], p["status"] == "Skip")):
                    st.switch_page("views/people.py")
