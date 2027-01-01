"""Today: the numbers, today's new people, follow-ups that are due, and anyone from
earlier days you have not sent a request to yet.

Every control saves the moment you use it (no Save button). How that works:
each widget has an on_change "callback", a small function Streamlit runs as soon as
the value changes. The callback writes to the database; then the page redraws.
"""
import time
from datetime import date
from html import escape

import pandas as pd
import streamlit as st

from gtm import db, engine, env, panels, profiles, queries
from gtm.config import DEMO
from gtm.ui import (apply_theme, card, getting_started, icebreaker_button, need_a_profile, page_header, page_link,
                    stat_card, text, type_badge)

apply_theme()
need_a_profile()   # these pages work inside one profile: none yet = a pointer to Define ICP
conn = db.connect()
today = date.today().isoformat()
profile = profiles.active()   # this page shows only this profile's workspace
pid_profile = profile["id"]

page_header("Today", f"{profile['name']} · {date.today():%A %d %B}. Send requests by hand on LinkedIn, "
            "then tick them off here.")
getting_started("today")   # for a new user: which of the four first steps they are on

# ---- The shared 24-hour connection counter (every profile: one LinkedIn account) ----------
panels.connection_counter()
panels.confirm_sent_if_asked()

# ---- Stat cards -------------------------------------------------------------------
stats = queries.today_stats(conn, pid_profile, today)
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
    # Saves the exact time (for the 24-hour counter); at the limit it asks you first.
    panels.request_sent_changed(pid, f"sent_{pid}")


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


@st.dialog("Ice breakers", width="large")
def icebreaker_dialog(pid: int, name: str) -> None:
    """The ▶ button: ice breakers for one person, in a pop-up (only when you press it)."""
    st.markdown(f"**{escape(name)}**")
    panels.icebreaker_panel(pid, f"today_{pid}")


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
                warnings += "<br>" + text(f'⚠ Low confidence. {what}{escape(sig["date_check"] or "")}', "warn")
            st.markdown(
                f'**{escape(p["name"])}** &nbsp;{type_badge(p["person_type"], person=True, role=p["role"])}<br>'
                f'{text(escape(p["company"]) + role, "sub")}<br>'
                f'{text(why, "muted", "small")}{warnings}',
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
                icebreaker_dialog(pid, p["name"])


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


# ---- "Find new people" ---------------------------------------------------------------------
# Each press adds up to people_per_run NEW people (set in the profile), best score first. People found earlier come first
# (no searches spent); only if there are not enough does the engine search (1-3 minutes).
# Press it as often as you like. A place freed by "Not a fit" is never refilled.
waiting = len(engine.waiting_people(conn, pid_profile))
per_run = profile["people_per_run"]   # how many one press adds (set in the profile)
# The real count from your Tavily account (a free call, no search used). Asked again after
# 5 minutes or after a press, not on every click.
cached = st.session_state.get("tavily_status")
if not cached or time.time() - cached["at"] > 300:
    cached = {"at": time.time(), **engine.tavily_status(conn)}
    st.session_state["tavily_status"] = cached
left = cached["left"]
source_note = "" if cached["from_account"] else " (My GTM's own count: your Tavily account could not be read)"
go, info, free = st.columns([1.3, 3.4, 1.3], vertical_alignment="center")
no_credits = free.toggle("No Tavily credits", key="find_free",
                         help="Search only the free sources (no Tavily people, news, job ads or phrases).")
# The one line under the button: this profile's numbers, and the Tavily account's credits.
tavily_part = (f"Tavily credits left: {left}" if env.key("TAVILY_API_KEY") else "Tavily: no key yet (see Setup)")
info.markdown(text(f"Added today: {stats['added_today']} · Queued: {waiting} · {tavily_part}", "sub"),
              unsafe_allow_html=True)
spend = 0 if waiting >= per_run or no_credits else engine.may_spend(profile)
# A profile with no finder yet and nobody queued has nowhere to find people: say so, point to Sources.
nowhere = not profiles.finders_on(profile) and not waiting
pressed = go.button("Find new people", type="primary", icon=":material/person_search:", width="stretch",
                    disabled=not profiles.active_file() or nowhere)
if nowhere:
    st.info("This profile has no finders yet, so there is nowhere to find people. Choose some on Sources "
            "(Discover sources, or paste a directory page).")
    page_link("views/sources.py", "Go to Sources")
# Said BEFORE pressing: whether this press can spend Tavily credits.
cost = ("Free: enough people are queued." if waiting >= per_run else
        f"Only {waiting} queued, so it will search after using them. "
        + (f"**This may spend up to {spend} Tavily credits.**" if spend else "No Tavily credits will be spent."))
if DEMO:
    cost = (f"Demo mode: {waiting} made-up people are waiting; a search only reads made-up pages on this "
            "computer (nothing goes online, no credits).")
st.caption(f"Each press adds up to {per_run} new people to {profile['name']}, best first: people already "
           f"queued first (free), and only when the queue is empty a new search. {cost} "
           f"Tavily this month: {engine.tavily_used_text(cached)} of {cached['limit']} used, "
           f"{left} left for My GTM{source_note}.")
if pressed:
    with st.status("Finding new people…", expanded=True) as status:
        if waiting < per_run:
            st.write(f"{waiting} found earlier. Searching for more; this can take a few minutes.")
        # Demo mode never searches: it only adds the made-up people who are waiting.
        # In demo mode the "search" only reaches the made-up web on this computer (gtm/offline.py).
        result = engine.find_new_people(conn, profile, tavily_on=not no_credits)
        status.update(label=f"{len(result.people)} new people added to Today", state="complete")
    st.session_state.pop("tavily_status", None)   # read the real count again after the press
    st.session_state["last_find"] = {
        "added": len(result.people), "from_waiting": result.from_waiting,
        "tavily_used": result.run.tavily_used if result.run else 0,
        "log": result.run.log if result.run else []}
    st.rerun()
found = st.session_state.get("last_find")
if found:
    searched = f", {found['added'] - found['from_waiting']} from a new search" if found["log"] else ""
    st.success(f"{found['added']} new people added ({found['from_waiting']} already found{searched}). "
               f"Tavily credits used: {found['tavily_used']}.")
    if found["log"]:
        with st.expander("What each source found"):
            st.text("\n".join(found["log"]))

# ---- The last run of this profile: where its credits went (the run log) --------------------
last_run = queries.last_run(conn, pid_profile)
if last_run and last_run["finished_at"]:
    from gtm import connections
    from datetime import datetime
    when = connections.local(datetime.fromisoformat(last_run["finished_at"]))
    kinds = ", ".join(f"{n} on {what}es" if what.endswith("search") else f"{n} on {what}"
                      for what, n in last_run["credits_by_kind"].items()) or "none"
    st.caption(f"Last run ({when}): looked at {last_run['looked_at']} companies, kept {last_run['kept']}, rejected "
               f"{last_run['rejected']} ({last_run['free_rejections']} before spending anything), {last_run['new_people']} new people. "
               f"Tavily credits: {last_run['credits']} ({kinds}).")
    with st.expander("Where the last run's credits went"):
        st.dataframe(pd.DataFrame([{"Company": s["company"], "Credits": s["credits"], "Spent on": s["spent_on"],
                                    "Result": s["outcome"], "Why": s["reason"]} for s in last_run["steps"]]),
                     hide_index=True, width="stretch")

# ---- Undo message after "Not a fit" ------------------------------------------------------
last = st.session_state.get("last_not_fit")
if last:
    msg, btn = st.columns([5, 1], vertical_alignment="center")
    because = f" ({last['reason'].lower()})" if last["reason"] else ""
    msg.info(f"{last['name']} marked as not a fit{because}. Find them later under People → Not a fit.")
    btn.button("Undo", on_click=undo_not_fit, width="stretch")

# ---- The three lists (each person shows only once) ------------------------------------
low_by_company = queries.low_signals_by_company(conn, pid_profile)
new_today = queries.todays_people(conn, pid_profile, today)
shown = {p["id"] for p in new_today}
due = [p for p in queries.follow_ups_due(conn, pid_profile, today) if p["id"] not in shown]
shown |= {p["id"] for p in due}
earlier = [p for p in queries.earlier_not_sent(conn, pid_profile, today) if p["id"] not in shown]

section("New today", new_today,
        "Nobody new yet today. Press **Find new people** above.")
section("Follow-ups due", due, "No follow-ups due. Set a date on anyone you want to come back to.")
if earlier:
    section("Earlier, still to contact", earlier, "")
