"""My GTM. Run with:  streamlit run app.py

This file only builds the left sidebar menu. Each page lives in its own file in views/.
(Not "pages/": Streamlit would briefly list that folder in the menu by itself.)
To add a page: create views/<name>.py and add one st.Page(...) line below.
"""
import streamlit as st

# The menu, in order. Icons come from Google's free Material icon set.
# (Two temporary pages for now. Today, Review, People and Companies come in Step 3.)
data_check = st.Page("views/data_check.py", title="Data check", icon=":material/table:", default=True)
style_preview = st.Page("views/style_preview.py", title="Style preview", icon=":material/palette:")

nav = st.navigation([data_check, style_preview])

st.set_page_config(page_title="My GTM", page_icon=":material/hub:", layout="wide")

nav.run()  # show whichever page is selected in the menu
