"""Today: the numbers, today's new people, follow-ups that are due, and anyone from
earlier days you have not sent a request to yet.

Every control saves the moment you use it (no Save button). How that works:
each widget has an on_change "callback", a small function Streamlit runs as soon as
the value changes. The callback writes to the database; then the page redraws.
"""
import time
from datetime import date
from html import escape

import streamlit as st

from gtm import db, engine, panels, profiles, queries
from gtm.config import DEMO
from gtm.ui import apply_theme, card, icebreaker_button, page_header, stat_card, text, type_badge

apply_theme()
conn = db.connect()
today = date.today().isoformat()
profile = profiles.active()   # this page shows only this profile's workspace
pid_profile = profile["id"]

page_header("Today", f"{profile['name']} · {date.today():%A %d %B}. Send requests by hand on LinkedIn, "
            "then tick them off here.")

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
info.markdown(text(f"Added today: {stats['added_today']} · Queued: {waiting} · "
                   f"Tavily credits left: {left}", "sub"),
              unsafe_allow_html=True)
spend = 0 if waiting >= per_run or no_credits else engine.may_spend(profile)
pressed = go.button("Find new people", type="primary", icon=":material/person_search:", width="stretch",
                    disabled=not profiles.active_file())
# Said BEFORE pressing: whether this press can spend Tavily credits.
cost = ("Free: enough people are queued." if waiting >= per_run else
        f"Only {waiting} queued, so it will search after using them. "
        + (f"**This may spend up to {spend} Tavily credits.**" if spend else "No Tavily credits will be spent."))
if DEMO:
    cost = f"Demo mode: adds the {waiting} made-up people waiting; nothing is searched."
st.caption(f"Each press adds up to {per_run} new people to {profile['name']}, best first: people already "
           f"queued first (free), and only when the queue is empty a new search. {cost} "
           f"Tavily this month: {engine.tavily_used_text(cached)} of {cached['limit']} used, "
           f"{left} left for My GTM{source_note}.")
if pressed:
    with st.status("Finding new people…", expanded=True) as status:
        if waiting < per_run and not DEMO:
            st.write(f"{waiting} found earlier. Searching for more; this can take a few minutes.")
        # Demo mode never searches: it only adds the made-up people who are waiting.
        result = engine.find_new_people(conn, profile, tavily_on=not no_credits, search=not DEMO)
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

# ---- "Paste a directory page": companies from text YOU copied (the page is never fetched) -----
with st.expander("Paste a directory page"):
    st.caption(f"Copy a list of companies from any directory page (select it, Ctrl+C) and paste it here. "
               f"My GTM picks out their names and websites from the text and never opens that directory. "
               f"Each company's own website is then read for its country and founders, {profile['name']}'s "
               f"filters decide, and the founders found join this profile's queue for Find new people.")
    pasted_text = st.text_area("Pasted text", key="paste_text", height=160, label_visibility="collapsed",
                               placeholder="Acme Growth\nBoston, MA · 12 people\nacmegrowth.com\n...")
    from gtm.sources import pasted as pasted_source
    preview = pasted_source.parse(pasted_text) if pasted_text.strip() else []
    if pasted_text.strip():
        st.caption(f"Found {len(preview)} companies: " + ", ".join(f"{c['name']} ({c['website'].removeprefix('https://')})"
                                                                  for c in preview[:12]) + (" ..." if len(preview) > 12 else ""))
    paste_cost = 0 if no_credits else min(engine.limits()["tavily_per_run"], 2 * len(preview)) if engine.may_spend(profile) else 0
    st.caption("Free: only their own websites are read." if not paste_cost else
               f"**This may spend up to {paste_cost} Tavily credits** (founder and news look-ups, 2 per company). "
               "Switch on No Tavily credits above to spend none.")
    if st.button("Add to queue", disabled=not preview, icon=":material/playlist_add:"):
        with st.status("Reading their websites…", expanded=True) as box:
            added = pasted_source.save(conn, pid_profile, preview)
            st.write(f"{added} new companies (the rest are already in this profile or already pasted).")
            run_result = engine.run(conn, profile, only=["pasted"], tavily_on=not no_credits)
            box.update(label=f"{run_result.new_companies} companies kept, {run_result.new_people} people queued",
                       state="complete")
        st.session_state["paste_result"] = {"kept": run_result.new_companies, "people": run_result.new_people,
                                            "not_fit": run_result.not_fit, "wrong_group": run_result.wrong_group,
                                            "credits": run_result.tavily_used, "log": run_result.log}
        st.session_state.pop("paste_text", None)
        st.rerun()
    if st.session_state.get("paste_result"):
        r = st.session_state["paste_result"]
        st.success(f"{r['kept']} companies kept and {r['people']} founders added to the queue; {r['not_fit']} did not "
                   f"fit and {r['wrong_group']} were another group (see Companies). Tavily credits used: {r['credits']}.")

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
