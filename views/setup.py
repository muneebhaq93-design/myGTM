"""Setup: the first page a new user sees (and always in the menu).

  1. Claude Code: is it installed and signed in? (Define ICP's plain-English box and the ice
     breakers use it.) If not: a link and the install command.
  2. Free keys: paste them here and they are saved to the .env file in this folder (git
     ignores it, so keys are never committed). An empty box keeps the saved key.
  3. Test: the same checks as `python -m gtm check-keys`, with a tick for each.
Keys are never shown on the page, only whether one is saved.
"""
import streamlit as st

from gtm import db, env, keys, profiles
from gtm.ui import apply_theme, card, page_header, getting_started

apply_theme()
page_header("Setup", "Two minutes, once. Everything here is free. You can come back any time from the menu.")
getting_started("setup")   # for a new user: which of the four first steps they are on

LINKS = {
    "tavily": "https://app.tavily.com",
    "companies_house": "https://developer.company-information.service.gov.uk",
    "sec": "https://www.sec.gov/os/accessing-edgar-data",
}


def show(result: tuple[str, str], label: str) -> None:
    """One check as a tick (ok), a warning (missing) or an error (failed)."""
    state, message = result
    if state == "ok":
        st.success(f"**{label}**: {message}", icon=":material/check_circle:")
    elif state == "missing":
        st.warning(f"**{label}**: {message}", icon=":material/radio_button_unchecked:")
    else:
        st.error(f"**{label}**: {message}", icon=":material/error:")


# ---- 1. Claude Code ----------------------------------------------------------------------------
with card("setup_claude"):
    st.markdown("#### 1. Claude Code")
    st.caption("Fills your ICP filters from plain English and writes ice breakers, on your own Claude plan "
               "(no API key, no extra cost).")
    claude = st.session_state.get("setup_claude") or keys.check_claude()
    st.session_state["setup_claude"] = claude
    show(claude, "Claude Code")
    if claude[0] == "missing":
        st.markdown(f"Install it ([how-to and download]({keys.CLAUDE_LINK})), in a terminal:")
        for where, command in keys.CLAUDE_INSTALL.items():
            st.caption(where)
            st.code(command, language="bash")
        st.markdown("Then sign in once:")
        st.code(keys.CLAUDE_SIGN_IN, language="bash")
    elif claude[0] == "failed":
        st.markdown("Sign in once, in a terminal:")
        st.code(keys.CLAUDE_SIGN_IN, language="bash")
    if st.button("Check Claude Code again", icon=":material/refresh:"):
        st.session_state.pop("setup_claude", None)
        st.rerun()

# ---- 2. Free keys ------------------------------------------------------------------------------
with card("setup_keys"):
    st.markdown("#### 2. Free keys")
    st.caption("Saved to the .env file in the My GTM folder, on your computer only (never put on GitHub). "
               "Leave a box empty to keep what is saved.")

    def saved_note(name: str) -> str:
        return "A key is saved." if env.is_set(name) else "Nothing saved yet."

    with st.form("setup_form", border=False):
        st.markdown(f"**Tavily** (recommended): finds decision makers and dated news. "
                    f"[Get a free key]({LINKS['tavily']}) (1,000 searches a month).")
        tavily_key = st.text_input("Tavily API key", type="password", placeholder="tvly-...",
                                   help=saved_note("TAVILY_API_KEY"))
        st.caption(saved_note("TAVILY_API_KEY"))
        st.markdown(f"**SEC contact email** (optional): switches on US funding filings (SEC Form D). The SEC asks "
                    f"automated tools for a contact email; it is only sent to the SEC. [Why]({LINKS['sec']})")
        sec_email = st.text_input("SEC contact email", placeholder="you@example.com", help=saved_note("SEC_CONTACT_EMAIL"))
        st.caption(saved_note("SEC_CONTACT_EMAIL"))
        st.markdown(f"**UK Companies House** (optional, **only for UK targets**): UK companies, directors and "
                    f"incorporation dates. [Get a free key]({LINKS['companies_house']})")
        ch_key = st.text_input("Companies House API key", type="password", help=saved_note("COMPANIES_HOUSE_API_KEY"))
        st.caption(saved_note("COMPANIES_HOUSE_API_KEY"))
        submitted = st.form_submit_button("Save keys", type="primary", icon=":material/save:")
    if submitted:
        problems = []
        if tavily_key and not tavily_key.strip().startswith("tvly-"):
            problems.append("A Tavily key starts with tvly-. Check that you copied all of it.")
        if sec_email and "@" not in sec_email:
            problems.append("The SEC contact email needs an @.")
        for p in problems:
            st.error(p)
        if not problems:
            names = env.save({"TAVILY_API_KEY": tavily_key, "SEC_CONTACT_EMAIL": sec_email,
                              "COMPANIES_HOUSE_API_KEY": ch_key})
            st.session_state["setup_msg"] = (f"Saved {', '.join(names)} to .env. Press Test to check them."
                                             if names else "Nothing new to save. Your .env is ready.")
            st.session_state.pop("setup_results", None)
            st.rerun()
    if st.session_state.get("setup_msg"):
        st.success(st.session_state.pop("setup_msg"))

# ---- 3. Test -----------------------------------------------------------------------------------
with card("setup_test"):
    st.markdown("#### 3. Test")
    st.caption("The same checks as `python -m gtm check-keys`: one free call per key (no Tavily search is used).")
    if st.button("Test", icon=":material/task_alt:"):
        with st.spinner("Checking each key…"):
            st.session_state["setup_results"] = keys.check_all(conn=db.connect())
    for label, state, message in st.session_state.get("setup_results") or []:
        show((state, message), label)

# ---- Next ----------------------------------------------------------------------------------------
st.markdown("")
if profiles.active_file() is None:
    st.markdown("**Next: say who you want to meet.**")
    if st.button("Go to Define ICP", type="primary", icon=":material/arrow_forward:"):
        if not env.ENV_FILE.exists():
            env.save({})   # an empty .env (from .env.example), so Setup counts as done
        st.switch_page("views/define_icp.py")
