"""My GTM. Run with:  streamlit run app.py

This file only builds the left sidebar menu. Each page lives in its own file in pages/.
To add a page: create pages/<name>.py and add one st.Page(...) line below.
"""
import streamlit as st

# The menu, in order. Icons come from Google's free Material icon set.
# (Step 1: one temporary page. Today, Review, People and Companies come in Step 3.)
data_check = st.Page("pages/data_check.py", title="Data check", icon=":material/table:", default=True)

nav = st.navigation([data_check])

st.set_page_config(page_title="My GTM", page_icon=":material/hub:", layout="wide")

nav.run()  # show whichever page is selected in the menu
