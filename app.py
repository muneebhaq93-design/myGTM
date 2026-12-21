"""Dashboard.  Run with:  streamlit run app.py"""
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from gtm import db
from gtm.config import load_config
from gtm.linkedin import search_link
from gtm.scoring import score

st.set_page_config(page_title="GTM job-hunt pipeline", layout="wide")
conn = db.connect()
cfg = load_config()


def load():
    companies = [dict(r) for r in conn.execute("SELECT * FROM companies")]
    signals = [dict(r) for r in conn.execute("SELECT * FROM signals")]
    founders = [dict(r) for r in conn.execute("SELECT * FROM founders")]
    by_co = {}
    for s in signals:
        by_co.setdefault(s["company_id"], []).append(s)
    for c in companies:
        sigs = by_co.get(c["id"], [])
        c["score"] = score(c, sigs, cfg)
        c["signals"] = "; ".join(f"{s['kind']}: {s['title']}" for s in sigs)
        c["founders"] = ", ".join(f["name"] for f in founders if f["company_id"] == c["id"])
    return companies, by_co, founders


companies, signals_by_co, founders = load()
today = date.today().isoformat()

st.title("GTM job-hunt pipeline")

# ---- Top numbers -------------------------------------------------------------
cols = st.columns(5)
cols[0].metric("Companies", len(companies))
cols[1].metric("Engaging or further", sum(c["stage"] not in ("Not started", "Following", "Parked") for c in companies))
cols[2].metric("Talking", sum(c["stage"] in ("Talking", "Role discussed") for c in companies))
due = [c for c in companies if c["next_step_due"] and c["next_step_due"] <= today and c["stage"] != "Parked"]
cols[3].metric("Due today", len(due))
cols[4].metric("No brief yet", sum(not c["brief"] for c in companies))

# ---- Today's actions ---------------------------------------------------------
st.subheader("Today's actions")
if due:
    for c in sorted(due, key=lambda c: c["next_step_due"]):
        st.write(f"**{c['name']}** ({c['stage']}), due {c['next_step_due']}. Last: {c['last_action'] or 'none'}")
else:
    st.caption("Nothing due. Pick a 'Not started' company below and follow its founder.")

# ---- Pipeline table ----------------------------------------------------------
st.subheader("Pipeline")
f1, f2, f3 = st.columns(3)
stage_filter = f1.multiselect("Stage", db.STAGES, default=[s for s in db.STAGES if s != "Parked"])
prio_filter = f2.multiselect("Priority", ["A", "B", "C"], default=["A", "B", "C"])
text = f3.text_input("Search")

rows = [c for c in companies
        if c["stage"] in stage_filter and (c["priority"] or "C") in prio_filter
        and (not text or text.lower() in f"{c['name']} {c['what_they_do']} {c['founders']}".lower())]
df = pd.DataFrame(rows, columns=["name", "priority", "score", "stage", "next_step_due", "hq",
                                 "team_size", "remote_fit", "founders", "signals"]) if rows else pd.DataFrame()
if not df.empty:
    st.dataframe(df.sort_values(["priority", "score"], ascending=[True, False]),
                 width="stretch", hide_index=True)

# ---- Company detail ----------------------------------------------------------
st.subheader("Company detail")
names = sorted(c["name"] for c in companies)
if not names:
    st.info("No companies yet. Run:  python -m gtm import-csv data/seed_companies.csv")
    st.stop()
pick = st.selectbox("Company", names)
c = next(x for x in companies if x["name"] == pick)

left, right = st.columns([3, 2])
with left:
    st.markdown(f"**{c['name']}** · {c['hq'] or ''} · team {c['team_size'] or '?'} · {c['website'] or ''}")
    st.write(c["what_they_do"] or "")
    st.markdown("**Signals**")
    for s in signals_by_co.get(c["id"], []):
        link = f" ([source]({s['url']}))" if s["url"] else ""
        st.write(f"- {s['kind']}: {s['title']} {s['signal_date'] or ''}{link}")
    st.markdown("**Founders**")
    for f in (f for f in founders if f["company_id"] == c["id"]):
        li = f["linkedin_url"] or search_link(f["name"], c["name"])
        label = "LinkedIn" if f["linkedin_url"] else "Find on LinkedIn (Google)"
        st.write(f"- {f['name']} {('(' + f['role'] + ')') if f['role'] else ''}: [{label}]({li})")
    st.markdown("**Engagement angles**")
    st.write(c["engagement_angles"] or "_None yet_")
    st.markdown("**Brief**")
    st.write(c["brief"] or "_No brief yet. In Claude Code run:_ `/research " + c["name"] + "`")

with right:
    with st.form("update"):
        stage = st.selectbox("Stage", db.STAGES, index=db.STAGES.index(c["stage"]) if c["stage"] in db.STAGES else 0)
        prio = st.selectbox("Priority", ["A", "B", "C"], index=["A", "B", "C"].index(c["priority"] or "C"))
        action = st.text_input("What did you do today? (e.g. commented on post about X)")
        default_due = date.fromisoformat(c["next_step_due"]) if c["next_step_due"] else date.today() + timedelta(days=3)
        nxt = st.date_input("Next step due", default_due)
        notes = st.text_area("Notes", c["notes"] or "")
        if st.form_submit_button("Save"):
            db.update_company(conn, c["id"], stage=stage, priority=prio,
                              next_step_due=nxt.isoformat(), notes=notes)
            if action:
                db.log_activity(conn, c["id"], action)
            st.success("Saved")
            st.rerun()
    st.markdown("**History**")
    for a in conn.execute("SELECT * FROM activities WHERE company_id = ? ORDER BY happened_on DESC", (c["id"],)):
        st.write(f"- {a['happened_on']}: {a['action']}")
