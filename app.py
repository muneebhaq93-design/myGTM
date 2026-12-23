"""My GTM. Run with:  streamlit run app.py

This file only builds the left sidebar menu. Each page lives in its own file in views/.
(Not "pages/": Streamlit would briefly list that folder in the menu by itself.)
To add a page: create views/<name>.py and add one st.Page(...) line below.
"""
import streamlit as st

# The menu, in order. Icons come from Google's free Material icon set.
today = st.Page("views/today.py", title="Today", icon=":material/today:", default=True)
people = st.Page("views/people.py", title="People", icon=":material/group:", url_path="people")
companies = st.Page("views/companies.py", title="Companies", icon=":material/apartment:", url_path="companies")

nav = st.navigation([today, people, companies])

st.set_page_config(page_title="My GTM", page_icon=":material/hub:", layout="wide")

nav.run()  # show whichever page is selected in the menu
