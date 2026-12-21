"""Companies: a clean table on the left, details of the clicked company on the right."""
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from gtm import db, pipeline
from gtm.config import load_config
from gtm.linkedin import search_link
from gtm.ui import STAGE_COLOURS, GREY, apply_theme, card, stage_badge

apply_theme()

conn = db.connect()
companies = pipeline.load_companies(conn, load_config())
by_id = {c["id"]: c for c in companies}

st.title("Companies")

# After you press Save the page reloads; show the "Saved" message once.
if "saved_message" in st.session_state:
    st.toast(st.session_state.pop("saved_message"), icon=":material/check_circle:")

if not companies:
    st.info("No companies yet. In a terminal run:  `python -m gtm import-csv data/seed_companies.csv`")
    st.stop()

# ---- Search and filters, all in one row --------------------------------------
f_search, f_stage, f_prio = st.columns([3, 3, 2], vertical_alignment="bottom")
text = f_search.text_input("Search", placeholder="Company, founder or what they do")
stages = f_stage.multiselect("Stage", db.STAGES, placeholder="All active (not parked)")
prios = f_prio.pills("Priority", ["A", "B", "C"], selection_mode="multi", default=["A", "B", "C"])


def matches(c: dict) -> bool:
    """True if a company passes the search box and filters."""
    # No stage picked means "everything except Parked".
    if stages and c["stage"] not in stages:
        return False
    if not stages and c["stage"] == "Parked":
        return False
    if (c["priority"] or "C") not in prios:
        return False
    if text:
        founders = " ".join(f["name"] for f in c["founder_list"])
        haystack = f"{c['name']} {c['what_they_do'] or ''} {founders}".lower()
        if text.lower() not in haystack:
            return False
    return True


rows = [c for c in companies if matches(c)]
rows.sort(key=lambda c: (pipeline.PRIORITY_ORDER.get(c["priority"] or "C", 2), -c["score"]))

# ---- Layout: table (left) and detail panel (right) ---------------------------
left, right = st.columns([3, 2], gap="large")

with left:
    st.caption(f"{len(rows)} of {len(companies)} companies · click a row to see details")
    # Only 5 columns, so the table stays easy to scan.
    table = pd.DataFrame(
        [{"Company": c["name"], "Priority": c["priority"] or "C", "Stage": c["stage"],
          "HQ": c["hq"] or "", "Score": c["score"]} for c in rows],
        columns=["Company", "Priority", "Stage", "HQ", "Score"],
    )

    def colour_stage(stage: str) -> str:
        """Give the Stage cell the same colours as the stage badges."""
        fg, bg = STAGE_COLOURS.get(stage, GREY)
        return f"color: {fg}; background-color: {bg}; font-weight: 600"

    event = st.dataframe(
        table.style.map(colour_stage, subset=["Stage"]),
        hide_index=True,
        width="stretch",
        height=min(38 + 35 * max(len(rows), 1), 600),  # fit the rows, up to a limit
        on_select="rerun",            # clicking a row re-runs the page with the selection
        selection_mode="single-row",
        key="company_table",
        column_config={
            "Priority": st.column_config.TextColumn(width="small"),
            "Score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d"),
        },
    )

# Which company to show? A clicked row wins; otherwise the one opened from Home.
picked = event.selection.rows
if picked and picked[0] < len(rows):
    st.session_state["selected_company_id"] = rows[picked[0]]["id"]
c = by_id.get(st.session_state.get("selected_company_id"))

with right:
    if c is None:
        st.caption("Click a company in the table to see its details here.")
        st.stop()

    with card("detail"):
        st.markdown(f"## {c['name']} &nbsp; {stage_badge(c['stage'])}", unsafe_allow_html=True)

        # One line of facts. Only make the website a link if it looks like a web address.
        facts = [c["hq"], f"team {c['team_size']}" if c["team_size"] else None]
        site = (c["website"] or "").strip()
        if site and " " not in site:
            url = site if site.startswith("http") else f"https://{site}"
            facts.append(f"[{site}]({url})")
        st.markdown(" · ".join(f for f in facts if f))

        overview, brief_tab, update_tab = st.tabs(["Overview", "Brief", "Update"])

        # --- Overview: what they do, signals, founders, angles
        with overview:
            st.write(c["what_they_do"] or "_No description yet._")

            st.markdown("#### Signals")
            for s in c["signal_list"]:
                icon = "💼" if s["kind"] == "hiring" else "💰"
                link = f" · [source]({s['url']})" if s["url"] else ""
                st.markdown(f"{icon} **{s['kind'].title()}:** {s['title']} {s['signal_date'] or ''}{link}")
            if not c["signal_list"]:
                st.caption("No signals yet.")

            st.markdown("#### Founders")
            for f in c["founder_list"]:
                # We never visit LinkedIn: use the URL you pasted, or a Google search link.
                li = f["linkedin_url"] or search_link(f["name"], c["name"])
                label = "LinkedIn" if f["linkedin_url"] else "Find on LinkedIn (Google)"
                role = f" ({f['role']})" if f["role"] else ""
                st.markdown(f"- **{f['name']}**{role}: [{label}]({li})")
            if not c["founder_list"]:
                st.caption("No founders yet. Add one with `python -m gtm add-founder`.")

            st.markdown("#### Engagement angles")
            st.write(c["engagement_angles"] or "_None yet._")

        # --- Brief: the research written by /research
        with brief_tab:
            if c["brief"]:
                st.markdown(c["brief"])
            else:
                st.caption("No brief yet. In Claude Code run:")
                st.code(f"/research {c['name']}", language=None)

        # --- Update: stage, priority, what you did, next step, notes, history
        with update_tab:
            # A separate form per company, so switching company resets the fields.
            with st.form(f"update_{c['id']}", border=False):
                a, b = st.columns(2)
                stage = a.selectbox("Stage", db.STAGES,
                                    index=db.STAGES.index(c["stage"]) if c["stage"] in db.STAGES else 0)
                prio = b.selectbox("Priority", ["A", "B", "C"],
                                   index=["A", "B", "C"].index(c["priority"] or "C"))
                action = st.text_input("What did you do today?",
                                       placeholder="e.g. commented on their post about CRM hygiene")
                default_due = (date.fromisoformat(c["next_step_due"]) if c["next_step_due"]
                               else date.today() + timedelta(days=3))
                nxt = st.date_input("Next step due", default_due)
                notes = st.text_area("Notes", c["notes"] or "")
                if st.form_submit_button("Save", type="primary"):
                    db.update_company(conn, c["id"], stage=stage, priority=prio,
                                      next_step_due=nxt.isoformat(), notes=notes)
                    if action:
                        db.log_activity(conn, c["id"], action)
                    # Remember the message, reload the page, then show it (see top of page).
                    st.session_state["saved_message"] = f"Saved {c['name']}"
                    st.rerun()

            st.markdown("#### History")
            history = conn.execute(
                "SELECT * FROM activities WHERE company_id = ? ORDER BY happened_on DESC, id DESC",
                (c["id"],)).fetchall()
            for h in history:
                st.markdown(f"- {h['happened_on']}: {h['action']}")
            if not history:
                st.caption("Nothing logged yet.")
