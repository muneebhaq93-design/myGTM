"""All profiles: one read-only look across every workspace.

  - the numbers per profile side by side, plus a total
  - the shared 24-hour connection counter (one LinkedIn account)
  - every follow-up due today (or overdue), in one list, tagged by profile

Nothing can be changed here and there is no Find new people button: switch to a profile in the
sidebar and use its Today page for that.
"""
from datetime import date

import pandas as pd
import streamlit as st

from gtm import connections, db, panels, profiles, queries
from gtm.ui import apply_theme, page_header, getting_started

apply_theme()
conn = db.connect()
today = date.today().isoformat()
workspaces = profiles.list_profiles()               # not archived ones, not the template
names = {p["id"]: p.get("short_name") or p["name"] for p in workspaces}
ids = list(names)
if queries.all_people(conn, profiles.CHECK_THESE):  # waiting on the People page for your pick
    names[profiles.CHECK_THESE] = "Check these"
    ids.append(profiles.CHECK_THESE)

page_header("All profiles", f"{date.today():%A %d %B}. Every profile side by side. Read only: "
            "switch profile in the sidebar to work on one.")
getting_started("")   # for a new user: which of the four first steps they are on

# ---- The shared 24-hour connection counter ---------------------------------------------------
panels.connection_counter()

# ---- Numbers per profile, plus a total ---------------------------------------------------------
st.header("Numbers per profile")
numbers = queries.profile_numbers(conn, ids)
table = pd.DataFrame([{"": label, **{names[pid]: row[pid] for pid in ids}, "Total": row["total"]}
                      for label, row in numbers.items()])
st.dataframe(table, hide_index=True, width="stretch",
             column_config={"": st.column_config.TextColumn("", width="medium")})
st.caption("People = on your list (not waiting in a queue, not Not a fit). Request sent = all time. "
           "Connected and In conversation = their status now.")

# ---- Follow-ups due, from every profile --------------------------------------------------------
due = queries.follow_ups_due_everywhere(conn, today)
st.header(f"Follow-ups due today ({len(due)})")
if not due:
    st.caption("No follow-ups due in any profile.")
else:
    label = lambda pid: connections.profile_label(pid, names)
    st.dataframe(pd.DataFrame([{
        "Due": p["next_follow_up"] + (" (overdue)" if p["next_follow_up"] < today else ""),
        "Name": p["name"], "Role": p["role"] or "", "Company": p["company"], "Profile": label(p["profile_id"]),
        "Status": p["status"], "LinkedIn": db.linkedin_link(p, p["company"]),
    } for p in due]), hide_index=True, width="stretch",
        column_config={"LinkedIn": st.column_config.LinkColumn("LinkedIn", display_text="Open", width="small")})
    st.caption("To update someone, switch to their profile in the sidebar and open Today or People.")
