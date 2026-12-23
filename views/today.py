"""Today: the numbers, today's new people, follow-ups that are due, and anyone from
earlier days you have not sent a request to yet.

Every control saves the moment you use it (no Save button). How that works:
each widget has an on_change "callback", a small function Streamlit runs as soon as
the value changes. The callback writes to the database; then the page redraws.
"""
from datetime import date
from html import escape

import streamlit as st

from gtm import db, queries
from gtm.ui import apply_theme, card, icebreaker_button, page_header, stat_card, type_badge

apply_theme()
conn = db.connect()
today = date.today().isoformat()

page_header("Today", f"{date.today():%A %d %B}. Send requests by hand on LinkedIn, then tick them off here.")

# ---- Stat cards -------------------------------------------------------------------
stats = queries.today_stats(conn, today)
cols = st.columns(5)
with cols[0]:
    stat_card("Added today", stats["added_today"], "blue", "On today's list")
with cols[1]:
    stat_card("Total people", stats["total"], "navy", "Your whole list")
with cols[2]:
    stat_card("Requests sent", stats["requests_sent"], "teal", "All time")
with cols[3]:
    stat_card("Waiting for reply", stats["waiting"], "amber", "Sent, not connected yet")
with cols[4]:
    stat_card("In conversation", stats["in_conversation"], "green", "Talking now")


# ---- Callbacks: run the moment a control changes, and save to the database ----------
# Each widget's key includes the person's id, e.g. "sent_12", so we know who changed.
# Each callback opens its own database connection: Streamlit may run it on a different
# thread than the page, and SQLite connections must stay on the thread that made them.

def on_request_sent(pid: int) -> None:
    sent = st.session_state[f"sent_{pid}"]
    db.set_request_sent(db.connect(), pid, sent)
    st.toast("Request marked as sent today" if sent else "Undone: request not sent")


def on_status(pid: int, name: str) -> None:
    new = st.session_state[f"status_{pid}"]
    if new == "Skip":  # choosing Skip here works like "Not a fit" (no reason)
        not_a_fit(pid, name, "")
    else:
        db.set_status(db.connect(), pid, new)


def not_a_fit(pid: int, name: str, reason: str) -> None:
    """Mark as Not a fit (status Skip + reason). Remember it so the Undo message can restore it."""
    old = db.mark_not_fit(db.connect(), pid, reason)
    st.session_state["last_not_fit"] = {"id": pid, "name": name, "reason": reason,
                                        "old_status": old if old != "Skip" else "To connect"}


def undo_not_fit() -> None:
    last = st.session_state.pop("last_not_fit")
    db.restore(db.connect(), last["id"], last["old_status"])


def on_follow_up(pid: int) -> None:
    when = st.session_state[f"followup_{pid}"]
    db.set_follow_up(db.connect(), pid, when.isoformat() if when else None)


def person_row(p: dict, low_signals: list[dict]) -> None:
    """One person as a card: who, why now, LinkedIn, the quick controls and "Not a fit"."""
    pid = p["id"]
    # The database is the truth: copy each saved value into the widget before drawing it.
    st.session_state[f"sent_{pid}"] = bool(p["request_sent"])
    st.session_state[f"status_{pid}"] = p["status"] if p["status"] in db.STATUSES else "To connect"
    st.session_state[f"followup_{pid}"] = (date.fromisoformat(p["next_follow_up"])
                                           if p["next_follow_up"] else None)

    with card(f"person_{pid}"):
        who, link, sent, status, follow, ib = st.columns(COLUMNS, vertical_alignment="center")
        with who:
            # escape() makes names safe to put inside HTML (e.g. a "<" in a name).
            why = escape(p["why_now"] or "No signal yet")
            if p["why_now_url"]:
                why += f' <a href="{escape(p["why_now_url"])}" target="_blank" title="Source">🔗</a>'
            role = f" · {escape(p['role'])}" if p["role"] else ""
            # Low-confidence signals stay visible, with the reason in red.
            warnings = ""
            for sig in low_signals:
                what = "" if sig["url"] == p["why_now_url"] else f"{escape(sig['title'])}: "
                warnings += (f'<br><span style="color:#B91C1C;font-size:0.85rem">⚠ Low confidence. '
                             f'{what}{escape(sig["date_check"] or "")}</span>')
            st.markdown(
                f'**{escape(p["name"])}** &nbsp;{type_badge(p["person_type"])}<br>'
                f'<span style="color:#475569">{escape(p["company"])}{role}</span><br>'
                f'<span style="color:#64748B;font-size:0.9rem">{why}</span>{warnings}',
                unsafe_allow_html=True)
            # "Not a fit": one click to open, one click for the reason (optional).
            with st.popover("Not a fit", type="tertiary"):
                st.caption("Why? One click. They leave Today and are never suggested again.")
                for reason in db.SKIP_REASONS:
                    st.button(reason, key=f"nf_{pid}_{reason}", width="stretch",
                              on_click=not_a_fit, args=(pid, p["name"], reason))
                st.button("No reason", key=f"nf_{pid}_none", width="stretch",
                          on_click=not_a_fit, args=(pid, p["name"], ""))
        # We never open LinkedIn ourselves: this is your pasted URL or a Google search.
        link.link_button("LinkedIn", db.linkedin_link(p, p["company"]), width="stretch",
                         help="Their profile (you pasted it)" if p["linkedin_url"]
                         else "Google search for their LinkedIn profile")
        # Turn on after you send the request (saves today's date); turn off to undo.
        sent.toggle("Sent", key=f"sent_{pid}", on_change=on_request_sent, args=(pid,))
        status.selectbox("Status", db.STATUSES, key=f"status_{pid}", on_change=on_status, args=(pid, p["name"]),
                         label_visibility="collapsed")
        # value=None matters: Streamlit only shows the "clear" (x) on a date box whose
        # starting value is empty. Without it you could never remove a follow-up date.
        follow.date_input("Follow up", value=None, key=f"followup_{pid}", on_change=on_follow_up,
                          args=(pid,), label_visibility="collapsed", format="DD/MM/YYYY")
        with ib:
            if icebreaker_button(pid):
                st.toast("Ice breakers come in Step 5.")


# Column widths for a person row: who | LinkedIn | Sent | Status | Follow up | ▶
COLUMNS = [3.8, 1.2, 1.1, 1.7, 2.0, 0.6]


def column_labels() -> None:
    """A small line of headings above a list, lined up with the controls in each row."""
    cols = st.columns(COLUMNS)
    for col, label in zip(cols, ["Person", "", "Request sent", "Status", "Follow up", "Ice"]):
        col.caption(label)


def section(title: str, people: list[dict], empty: str) -> None:
    st.header(f"{title} ({len(people)})")
    if not people:
        st.caption(empty)
        return
    column_labels()
    for p in people:
        person_row(p, low_by_company.get(p["company_id"], []))


# ---- Undo message after "Not a fit" ------------------------------------------------------
last = st.session_state.get("last_not_fit")
if last:
    msg, btn = st.columns([5, 1], vertical_alignment="center")
    because = f" ({last['reason'].lower()})" if last["reason"] else ""
    msg.info(f"{last['name']} marked as not a fit{because}. Find them later under People → Not a fit.")
    btn.button("Undo", on_click=undo_not_fit, width="stretch")

# ---- The three lists (each person shows only once) ------------------------------------
low_by_company = queries.low_signals_by_company(conn)
new_today = queries.todays_people(conn, today)
shown = {p["id"] for p in new_today}
due = [p for p in queries.follow_ups_due(conn, today) if p["id"] not in shown]
shown |= {p["id"] for p in due}
earlier = [p for p in queries.earlier_not_sent(conn, today) if p["id"] not in shown]

section("New today", new_today,
        "Nobody new yet today. The daily 20 arrive once the engine is built (Step 4).")
section("Follow-ups due", due, "No follow-ups due. Set a date on anyone you want to come back to.")
if earlier:
    section("Earlier, still to contact", earlier, "")
