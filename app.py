"""My GTM. Run with:  streamlit run app.py

This file only builds the left sidebar menu. Each page lives in its own file in pages/.
To add a page later: create pages/<name>.py and add one st.Page(...) line below.
"""
import streamlit as st

# The menu, in order. Icons come from Google's free Material icon set.
home = st.Page("pages/home.py", title="Home", icon=":material/home:", default=True)
companies = st.Page("pages/companies.py", title="Companies", icon=":material/apartment:")

nav = st.navigation([home, companies])

st.set_page_config(page_title="My GTM", page_icon=":material/radar:", layout="wide")
st.sidebar.caption("My GTM · warm outreach, done by hand")

nav.run()  # show whichever page is selected in the menu
