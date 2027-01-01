"""People: the whole growing list, newest first. Filters on top, click a person to open
their details on the right (company and sources, signals, LinkedIn text, notes, history,
ice breakers, delete). A separate "Not a fit" view shows skipped people and restores them.
"""
from datetime import date
from html import escape

import pandas as pd
import streamlit as st

from gtm import db, panels, profiles, queries, split
from gtm.ui import apply_theme, card, page_header, status_badge, text, type_badge, need_a_profile

apply_theme()
need_a_profile()   # these pages work inside one profile: none yet = a pointer to Define ICP
conn = db.connect()
profile = profiles.active()   # the person types (labels) come from your ICP profile
everyone = queries.all_people(conn, profile["id"])   # this profile's workspace only
# People the engine found but who have not joined Today yet (empty date_added) are not on
# your list; "Find new people" on Today brings them in, best first.
waiting = [p for p in everyone if p["status"] != "Skip" and not p["date_added"]]
active = [p for p in everyone if p["status"] != "Skip" and p["date_added"]]
skipped = [p for p in everyone if p["status"] == "Skip"]

page_header("People", f"{len(active)} on your list · newest first. Click a person to see everything about them."
            + (f" {len(waiting)} more found and waiting for a place on Today." if waiting else ""))

# ---- Callbacks (each opens its own connection; see the Today page for why) ----------------

def save_field(pid: int, field: str, key: str) -> None:
    """Save a text box straight away (runs when you click outside the box)."""
    value = (st.session_state[key] or "").strip() or None
    db.update_person(db.connect(), pid, **{field: value})
    st.toast("Saved")


def on_sent(pid: int) -> None:
    # Saves the exact time (for the 24-hour counter); at the limit it asks you first.
    panels.request_sent_changed(pid, f"p_sent_{pid}")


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


panels.confirm_sent_if_asked()

# ---- "Check these": companies a profile split could not sort, waiting for your pick ---------
# They belong to no profile yet, so the list shows on every profile's People page.
def move_to_profile(company_id: int, name: str) -> None:
    file = st.session_state[f"check_pick_{company_id}"]
    target = profiles.load(file)
    try:
        split.move_company(db.connect(), company_id, target)
        st.toast(f"{name} moved to {target['name']}")
    except ValueError as e:
        st.session_state["check_error"] = str(e)


to_check = split.check_these(conn)
if to_check:
    workspaces = {p["file"]: p["name"] for p in profiles.list_profiles()}
    n_people = sum(len(c["people"]) for c in to_check)
    with st.expander(f"Check these: {n_people} people at {len(to_check)} companies need a profile", expanded=True):
        st.caption("These could not be sorted clearly. Pick the right profile for each company: it moves there "
                   "with its people and signals, and every status, date and Not a fit stays exactly as it is.")
        if st.session_state.get("check_error"):
            st.error(st.session_state.pop("check_error"))
        for c in to_check:
            who, pick, go = st.columns([3.2, 2, 1], vertical_alignment="center")
            people_line = ", ".join(f"{x['name']} ({x['status']})" for x in c["people"]) or "no people yet"
            why = "; ".join(w for _, w in split.evidence(conn, c)) or "its type did not match a profile"
            who.markdown(f"**{escape(c['name'])}** · typed '{escape(c['company_type'] or 'none')}'<br>"
                         f"{text(escape(people_line), 'sub')}<br>{text(escape(why), 'muted', 'small')}",
                         unsafe_allow_html=True)
            pick.selectbox("Profile", list(workspaces), format_func=workspaces.get, key=f"check_pick_{c['id']}",
                           label_visibility="collapsed")
            go.button("Move", key=f"check_move_{c['id']}", on_click=move_to_profile, args=(c["id"], c["name"]),
                      width="stretch")

# ---- Which list, and the filters ---------------------------------------------------------
# Fixed option names (a count inside the name would change and confuse the control).
# The starting value is set here, not with default=..., because other code (Restore, and
# "Open" on the Companies page) also sets it, and Streamlit warns if both are used.
st.session_state.setdefault("people_view", "On my list")
view = st.segmented_control("Show", ["On my list", "Not a fit"], key="people_view",
                            label_visibility="collapsed",
                            help=f"{len(active)} on your list, {len(skipped)} marked Not a fit")
not_fit_view = view == "Not a fit"
people = skipped if not_fit_view else active

f1, f2, f3, f4, f5, f6 = st.columns([2.2, 1.4, 1.1, 1.3, 1.6, 1.3], vertical_alignment="bottom")
search = f1.text_input("Search", placeholder="Name, company or why now")
dates = sorted({p["date_added"] for p in people if p["date_added"]}, reverse=True)
day = f2.selectbox("Date added", ["All dates"] + dates)
sent = f3.selectbox("Request sent", ["All", "Yes", "No"])
# Type options from the profile: label shown -> the key stored on each person.
kinds = {t["person_label"]: t["key"] for t in profile["company_types"]}
kind = f4.selectbox("Type", ["All"] + list(kinds))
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
    if kind != "All" and p["person_type"] != kinds[kind]:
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
        "Type": profiles.type_label(profile, p["person_type"], person=True),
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
        st.markdown(f"<div class='gtm-name'>{escape(p['name'])}</div>"
                    f"<div class='gtm-gap'>{type_badge(p['person_type'], person=True, role=p['role'])} &nbsp;{status_badge(p['status'])}</div>"
                    f"{role}<b>{escape(company['name'])}</b>", unsafe_allow_html=True)
        if p["status"] == "Skip":
            reason = p["skip_reason"] or "no reason given"
            st.warning(f"Not a fit ({reason}). They are not on Today and the engine will not suggest them.")
            st.button("Restore to my list", on_click=restore, args=(pid,), type="primary")
        else:
            st.session_state[f"p_sent_{pid}"] = bool(p["request_sent"])
            st.session_state[f"p_status_{pid}"] = p["status"]
            a, b, c = st.columns([1.2, 1, 1.6], vertical_alignment="center")
            a.link_button("LinkedIn", db.linkedin_link(p, company["name"], company["website"]), width="stretch")
            b.toggle("Sent", key=f"p_sent_{pid}", on_change=on_sent, args=(pid,))
            c.selectbox("Status", db.STATUSES, key=f"p_status_{pid}", on_change=on_status, args=(pid,),
                        label_visibility="collapsed")

        tab_co, tab_sig, tab_li, tab_notes, tab_ib = st.tabs(
            ["Company", "Signals", "LinkedIn", "Notes", "Ice breakers"])

        # --- Company and Signals: drawn by gtm/panels.py (the Companies page uses the same code)
        with tab_co:
            panels.company_facts(company)
            st.markdown("#### Sources")
            panels.sources(conn, company["id"], pid)
        with tab_sig:
            panels.signals(conn, company["id"])

        # --- LinkedIn: things YOU paste. We never fetch LinkedIn.
        with tab_li:
            st.caption("Paste these by hand from LinkedIn. My GTM never opens LinkedIn itself.")
            st.text_input("Their real LinkedIn URL", value=p["linkedin_url"] or "", key=f"p_url_{pid}",
                          placeholder="https://www.linkedin.com/in/...",
                          on_change=save_field, args=(pid, "linkedin_url", f"p_url_{pid}"))
            st.text_area("Their posts or About text", value=p["pasted_linkedin_text"] or "", height=180,
                         key=f"p_text_{pid}", placeholder="Optional. Ice breakers find public info by themselves; "
                         "anything you paste here is extra context.",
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
            panels.icebreaker_panel(pid, f"people_{pid}")

    # Delete: behind a confirmation, because it cannot be undone.
    with st.popover("Delete this person", type="tertiary"):
        st.write(f"Delete **{p['name']}** and everything stored about them (notes, history, facts, ice breakers and the public info found for them)? "
                 "This cannot be undone. To just hide them, use **Not a fit** instead.")
        st.button("Yes, delete", type="primary", on_click=delete, args=(pid, p["name"]))
