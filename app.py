"""My GTM. Run with:  streamlit run app.py

This file only builds the left sidebar: the profile switcher at the top, then the menu.
Each page lives in its own file in views/.
(Not "pages/": Streamlit would briefly list that folder in the menu by itself.)
To add a page: create views/<name>.py and add one st.Page(...) line below.
"""
import streamlit as st

from gtm import env, profiles
from gtm.config import DEMO

# A new user lands on Setup first (no .env file yet), then on Define ICP (no ICP profile
# saved yet). Everyone else starts on Today.
needs_setup = not env.ENV_FILE.exists()
first_time = profiles.active_file() is None
start = "setup" if needs_setup else "define_icp" if first_time else "today"

# The menu, in order. Icons come from Google's free Material icon set.
# "All profiles" is read only: every profile's numbers, the shared counter and follow-ups due.
overview = st.Page("views/overview.py", title="All profiles", icon=":material/dashboard:", url_path="all-profiles")
today = st.Page("views/today.py", title="Today", icon=":material/today:", default=start == "today")
people = st.Page("views/people.py", title="People", icon=":material/group:", url_path="people")
companies = st.Page("views/companies.py", title="Companies", icon=":material/apartment:", url_path="companies")

define_icp = st.Page("views/define_icp.py", title="Define ICP", icon=":material/tune:", url_path="define-icp",
                     default=start == "define_icp")
setup = st.Page("views/setup.py", title="Setup", icon=":material/settings:", url_path="setup",
                default=start == "setup")

sources = st.Page("views/sources.py", title="Sources", icon=":material/source:", url_path="sources")
pages = [overview, today, people, companies, sources, define_icp, setup]
# "hidden": we draw the menu ourselves (below), so the profile switcher can sit above it.
nav = st.navigation(pages, position="hidden")

st.set_page_config(page_title="My GTM", page_icon=":material/hub:", layout="wide")


# ---- Profile switcher: every profile is its own workspace -----------------------------------
# Switching writes profiles/active.txt; Today, People, Companies and Define ICP then show only
# that profile's companies and people.
def switch_profile() -> None:
    profiles.set_active(st.session_state["profile_switch"])
    # Forget what was open or half-edited in the other workspace.
    for key in ("icp_draft", "last_find", "person_id", "company_id", "last_not_fit"):
        st.session_state.pop(key, None)


# Archived profiles and the example template are not offered.
workspaces = {p["file"]: p["name"] for p in profiles.list_profiles()}
if workspaces:
    current = profiles.active_file()
    if current not in workspaces:        # e.g. the template was active: use your first workspace
        current = next(iter(workspaces))
        profiles.set_active(current)
    st.session_state["profile_switch"] = current
    st.sidebar.selectbox("Profile", list(workspaces), format_func=workspaces.get, key="profile_switch",
                         on_change=switch_profile, help="Each profile has its own companies, people and "
                         "Find new people. Make a new one on Define ICP.")
for page in pages:
    st.sidebar.page_link(page)

if DEMO:   # python -m gtm demo: made-up data, your real database is not opened
    st.sidebar.info("**Demo mode**: every company and person here is made up. "
                    "Your real data is not touched.", icon=":material/science:")

# OpenStreetMap's data licence asks every app that uses it to say so.
st.sidebar.caption("Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)")

nav.run()  # show whichever page is selected in the menu
