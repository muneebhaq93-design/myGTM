"""My GTM. Run with:  streamlit run app.py

This file only builds the left sidebar menu. Each page lives in its own file in views/.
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
today = st.Page("views/today.py", title="Today", icon=":material/today:", default=start == "today")
people = st.Page("views/people.py", title="People", icon=":material/group:", url_path="people")
companies = st.Page("views/companies.py", title="Companies", icon=":material/apartment:", url_path="companies")

define_icp = st.Page("views/define_icp.py", title="Define ICP", icon=":material/tune:", url_path="define-icp",
                     default=start == "define_icp")
setup = st.Page("views/setup.py", title="Setup", icon=":material/settings:", url_path="setup",
                default=start == "setup")

nav = st.navigation([today, people, companies, define_icp, setup])

st.set_page_config(page_title="My GTM", page_icon=":material/hub:", layout="wide")

if DEMO:   # python -m gtm demo: made-up data, your real database is not opened
    st.sidebar.info("**Demo mode**: every company and person here is made up. "
                    "Your real data is not touched.", icon=":material/science:")

# OpenStreetMap's data licence asks every app that uses it to say so.
st.sidebar.caption("Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)")

nav.run()  # show whichever page is selected in the menu
