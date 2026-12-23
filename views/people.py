"""People: the whole growing list, newest first. Filters on top, click a person to open
their details on the right (company and sources, signals, LinkedIn text, notes, history,
ice breakers, delete). A separate "Not a fit" view shows skipped people and restores them.
"""
from datetime import date
from html import escape

import pandas as pd
import streamlit as st

from gtm import db, queries
from gtm.ui import (TYPE_BADGES, apply_theme, card, confidence_badge, icebreaker_button,
                    page_header, status_badge, type_badge)

apply_theme()
conn = db.connect()
everyone = queries.all_people(conn)
active = [p for p in everyone if p["status"] != "Skip"]
skipped = [p for p in everyone if p["status"] == "Skip"]

page_header("People", f"{len(active)} on your list · newest first. Click a person to see everything about them.")

# ---- Callbacks (each opens its own connection; see the Today page for why) ----------------

def save_field(pid: int, field: str, key: str) -> None:
    """Save a text box straight away (runs when you click outside the box)."""
    value = (st.session_state[key] or "").strip() or None
    db.update_person(db.connect(), pid, **{field: value})
    st.toast("Saved")


def on_sent(pid: int) -> None:
    db.set_request_sent(db.connect(), pid, st.session_state[f"p_sent_{pid}"])


def on_status(pid: int) -> None:
    new = st.session_state[f"p_status_{pid}"]
    if new == "Skip":
        db.mark_not_fit(db.connect(), pid)
    else:
        db.set_status(db.connect(), pid, new)


def restore(pid: int) -> None:
    db.restore(db.connect(), pid)
    st.session_state["people_view"] = "On my list"
    st.toast("Restored to your list as To connect")


def forget_table_selection() -> None:
    """The table remembers the row NUMBER you clicked. After a delete that number would point at
    the next person, so we give the table a fresh key (bump a counter) to clear its selection."""
    st.session_state["table_version"] = st.session_state.get("table_version", 0) + 1


def delete(pid: int, name: str) -> None:
    db.delete_person(db.connect(), pid)
    st.session_state.pop("person_id", None)
    forget_table_selection()
    st.toast(f"Deleted {name} and everything stored about them")


# ---- Which list, and the filters ---------------------------------------------------------
# Fixed option names (a count inside the name would change and confuse the control).
view = st.segmented_control("Show", ["On my list", "Not a fit"], default="On my list", key="people_view",
                            label_visibility="collapsed",
                            help=f"{len(active)} on your list, {len(skipped)} marked Not a fit")
not_fit_view = view == "Not a fit"
people = skipped if not_fit_view else active

f1, f2, f3, f4, f5, f6 = st.columns([2.2, 1.4, 1.1, 1.3, 1.6, 1.3], vertical_alignment="bottom")
search = f1.text_input("Search", placeholder="Name, company or why now")
dates = sorted({p["date_added"] for p in people if p["date_added"]}, reverse=True)
day = f2.selectbox("Date added", ["All dates"] + dates)
sent = f3.selectbox("Request sent", ["All", "Yes", "No"])
kind = f4.selectbox("Type", ["All", "Agency owner", "SaaS founder"])
statuses = f5.multiselect("Status", [s for s in db.STATUSES if s != "Skip"], placeholder="All statuses",
                          disabled=not_fit_view)
countries = sorted({p["country"] for p in people if p["country"]})
country = f6.selectbox("Country", ["All"] + countries)


def keep(p: dict) -> bool:
    """True if a person passes every filter."""
    if search and search.lower() not in f"{p['name']} {p['company']} {p['why_now'] or ''}".lower():
        return False
    if day != "All dates" and p["date_added"] != day:
        return False
    if sent != "All" and bool(p["request_sent"]) != (sent == "Yes"):
        return False
    if kind != "All" and p["person_type"] != {"Agency owner": "agency_owner", "SaaS founder": "saas_founder"}[kind]:
        return False
    if statuses and p["status"] not in statuses:
        return False
    if country != "All" and p["country"] != country:
        return False
    return True


rows = [p for p in people if keep(p)]

# ---- The table (left) and the detail panel (right) ----------------------------------------
left, right = st.columns([1.7, 1], gap="large")

with left:
    st.caption(f"{len(rows)} of {len(people)} shown")
    table = pd.DataFrame([{
        "Name": p["name"],
        "Sent": bool(p["request_sent"]),
        "Type": TYPE_BADGES.get(p["person_type"] or "", ("",))[0],
        "Company": p["company"],
        # In the Not a fit view, the reason is more useful than "why now".
        "Why now": (p["skip_reason"] or "No reason given") if not_fit_view else (p["why_now"] or ""),
        "Status": p["status"],
        "Added": p["date_added"] or "",
        "LinkedIn": db.linkedin_link(p, p["company"]),
    } for p in rows], columns=["Name", "Sent", "Type", "Company", "Why now", "Status", "Added", "LinkedIn"])

    # Re-highlight the person you had open (if they are still in the filtered list).
    open_id = st.session_state.get("person_id")
    ids = [p["id"] for p in rows]
    default = {"selection": {"rows": [ids.index(open_id)]}} if open_id in ids else None

    event = st.dataframe(
        table, hide_index=True, width="stretch",
        height=min(38 + 35 * max(len(rows), 1), 640),
        # Clicking any cell (or the box at the left of a row) opens that person.
        on_select="rerun", selection_mode=["single-row", "single-cell"], selection_default=default,
        # A new key whenever the filters change, so the highlight above is applied again.
        key=f"people_table_{st.session_state.get('table_version', 0)}_{view}_{search}_{day}_{sent}_{kind}_{statuses}_{country}",
        column_config={
            "Sent": st.column_config.CheckboxColumn("Sent", width="small",
                                                    help="Switch it on Today or in the panel on the right"),
            "Why now": st.column_config.TextColumn("Reason" if not_fit_view else "Why now", width="large"),
            "LinkedIn": st.column_config.LinkColumn("LinkedIn", display_text="Open", width="small"),
            "Added": st.column_config.TextColumn("Added", width="small"),
        },
    )

# A clicked row, or the row of a clicked cell (cells come as (row number, column name)).
picked = event.selection.rows or [cell[0] for cell in event.selection.cells]
if picked and picked[0] < len(rows):
    st.session_state["person_id"] = rows[picked[0]]["id"]
p = next((x for x in everyone if x["id"] == st.session_state.get("person_id")), None)

# ---- Detail panel ---------------------------------------------------------------------------
with right:
    if p is None:
        st.caption("Click a person in the table to see their details here.")
        st.stop()
    pid = p["id"]
    company = dict(conn.execute("SELECT * FROM companies WHERE id = ?", (p["company_id"],)).fetchone())

    with card("person_detail"):
        role = f"{escape(p['role'])} at " if p["role"] else ""
        st.markdown(f"<div style='font-size:1.6rem;font-weight:800;line-height:1.2'>{escape(p['name'])}</div>"
                    f"<div style='margin-top:0.4rem'>{type_badge(p['person_type'])} &nbsp;{status_badge(p['status'])}</div>"
                    f"{role}<b>{escape(company['name'])}</b>", unsafe_allow_html=True)
        if p["status"] == "Skip":
            reason = p["skip_reason"] or "no reason given"
            st.warning(f"Not a fit ({reason}). They are not on Today and the engine will not suggest them.")
            st.button("Restore to my list", on_click=restore, args=(pid,), type="primary")
        else:
            st.session_state[f"p_sent_{pid}"] = bool(p["request_sent"])
            st.session_state[f"p_status_{pid}"] = p["status"]
            a, b, c = st.columns([1.2, 1, 1.6], vertical_alignment="center")
            a.link_button("LinkedIn", db.linkedin_link(p, company["name"]), width="stretch")
            b.toggle("Sent", key=f"p_sent_{pid}", on_change=on_sent, args=(pid,))
            c.selectbox("Status", db.STATUSES, key=f"p_status_{pid}", on_change=on_status, args=(pid,),
                        label_visibility="collapsed")

        tab_co, tab_sig, tab_li, tab_notes, tab_ib = st.tabs(
            ["Company", "Signals", "LinkedIn", "Notes", "Ice breakers"])

        # --- Company: the facts, then every enriched fact with its source and confidence
        with tab_co:
            site = (company["website"] or "").strip()
            site_md = f"[{site}](https://{site.removeprefix('https://')})" if site and " " not in site else site
            facts = [("Type", type_badge(company["company_type"])), ("Country", company["country"]),
                     ("Headcount", company["headcount"]), ("Founded", company["founded_year"]),
                     ("Funding", company["last_funding"] or company["funding_status"]),
                     ("Tech stack", company["tech_stack"]), ("Website", site_md)]
            # One compact block, one fact per line.
            st.markdown("<br>".join(f"<b>{label}:</b> {value or '<span style=color:#94A3B8>unknown</span>'}"
                                    for label, value in facts), unsafe_allow_html=True)
            if company["what_they_do"]:
                st.write(company["what_they_do"])
            if company["research_notes"]:
                with st.expander("Your research notes"):
                    st.write(company["research_notes"])
            st.markdown("#### Sources")
            all_facts = db.facts_for(conn, company["id"]) + db.facts_for(conn, company["id"], pid)
            lines = []
            for f in all_facts:
                src = f' <a href="{escape(f["source_url"])}" target="_blank">🔗</a>' if f["source_url"] else ""
                lines.append(f"<div style='margin:0.3rem 0'>{confidence_badge(f['confidence'])} &nbsp;"
                             f"<b>{escape(f['field'].replace('_', ' '))}:</b> {escape(f['value'])}{src}</div>")
            if lines:
                st.markdown("".join(lines), unsafe_allow_html=True)
            if not all_facts:
                st.caption("No enriched facts yet.")

        # --- Signals, with their confidence and the reason when it is low
        with tab_sig:
            for s in queries.company_signals(conn, company["id"]):
                link = f' <a href="{escape(s["url"])}" target="_blank">🔗</a>' if s["url"] else ""
                note = (f"<br><span style='color:#B91C1C;font-size:0.85rem'>{escape(s['date_check'] or '')}</span>"
                        if s["confidence"] == "low" else "")
                when = f" · {s['signal_date']}" if s["signal_date"] else ""
                st.markdown(f"{confidence_badge(s['confidence'])} &nbsp;**{db.SIGNAL_KINDS.get(s['kind'], s['kind'])}**"
                            f"{when}<br>{escape(s['title'])}{link}{note}", unsafe_allow_html=True)

        # --- LinkedIn: things YOU paste. We never fetch LinkedIn.
        with tab_li:
            st.caption("Paste these by hand from LinkedIn. My GTM never opens LinkedIn itself.")
            st.text_input("Their real LinkedIn URL", value=p["linkedin_url"] or "", key=f"p_url_{pid}",
                          placeholder="https://www.linkedin.com/in/...",
                          on_change=save_field, args=(pid, "linkedin_url", f"p_url_{pid}"))
            st.text_area("Their posts or About text", value=p["pasted_linkedin_text"] or "", height=180,
                         key=f"p_text_{pid}", placeholder="Paste a few recent posts or their About section. "
                         "The ice breakers use this.",
                         on_change=save_field, args=(pid, "pasted_linkedin_text", f"p_text_{pid}"))

        # --- Notes and history
        with tab_notes:
            st.text_area("Notes", value=p["notes"] or "", height=120, key=f"p_notes_{pid}",
                         on_change=save_field, args=(pid, "notes", f"p_notes_{pid}"))
            st.markdown("#### History")
            past = queries.history(conn, pid)
            for h in past:
                st.markdown(f"- {h['happened_on']}: {escape(h['action'])}")
            if not past:
                st.caption("Nothing yet.")

        # --- Ice breakers (Step 5)
        with tab_ib:
            if p["icebreakers"]:
                st.markdown(p["icebreakers"])
                st.caption(f"Written {p['icebreakers_on']}")
            else:
                st.caption("No ice breakers yet. Press ▶ to write some (arrives in Step 5).")
            if icebreaker_button(f"people_{pid}", "▶ Ice breakers"):
                st.toast("Ice breakers come in Step 5.")

    # Delete: behind a confirmation, because it cannot be undone.
    with st.popover("Delete this person", type="tertiary"):
        st.write(f"Delete **{p['name']}** and everything stored about them (notes, history, facts)? "
                 "This cannot be undone. To just hide them, use **Not a fit** instead.")
        st.button("Yes, delete", type="primary", on_click=delete, args=(pid, p["name"]))
