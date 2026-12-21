"""Shared look for every page of My GTM.

Each page calls apply_theme() at the top, so fonts, cards and spacing stay the same
everywhere. Colours for the page itself live in .streamlit/config.toml.
"""
import html

import streamlit as st

# The Calm Ocean palette, in one place so pages can reuse it.
BLUE = "#2563EB"    # primary
TEAL = "#14B8A6"    # accent: positive things and links
TEXT = "#1E293B"
MUTED = "#64748B"   # secondary text
BORDER = "#E2E8F0"  # soft card border

# Stage badge colours: (text colour, background colour)
GREY = ("#475569", "#F1F5F9")
BLUE_BADGE = ("#1D4ED8", "#DBEAFE")
AMBER = ("#B45309", "#FEF3C7")
GREEN = ("#047857", "#D1FAE5")

STAGE_COLOURS = {
    "Not started": GREY,
    "Following": BLUE_BADGE,
    "Engaging": BLUE_BADGE,
    "Connected": AMBER,
    "Talking": GREEN,
    "Role discussed": GREEN,
    "Parked": GREY,
}

_CSS = f"""
<style>
/* Load the Inter font from Google Fonts (free) and use it everywhere. */
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, [class*="css"], .stApp, button, input, textarea, select {{
    font-family: 'Inter', sans-serif;
}}

/* Generous spacing around the page content. */
.block-container {{ padding-top: 2.5rem; padding-bottom: 3rem; max-width: 1200px; }}

/* Larger, bolder headings. */
h1 {{ font-size: 2.4rem !important; font-weight: 700 !important; letter-spacing: -0.02em; }}
h2 {{ font-size: 1.6rem !important; font-weight: 600 !important; margin-top: 1.5rem !important; }}
h3 {{ font-size: 1.25rem !important; font-weight: 600 !important; }}

/* Links are teal. */
.stApp a {{ color: {TEAL} !important; }}

/* Our own HTML cards (stat cards). */
.gtm-card {{
    background: #FFFFFF;
    border: 1px solid {BORDER};
    border-radius: 14px;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
    padding: 1.1rem 1.3rem;
    margin-bottom: 0.75rem;
}}
.gtm-stat-label {{ color: {MUTED}; font-size: 0.85rem; font-weight: 500; }}
.gtm-stat-value {{ color: {TEXT}; font-size: 2rem; font-weight: 700; line-height: 1.2; }}
.gtm-stat-hint {{ color: {MUTED}; font-size: 0.8rem; margin-top: 0.2rem; }}

/* Streamlit containers made with card() get a key starting "card_".
   Streamlit turns that key into a CSS class "st-key-card_...", which we style here. */
[class*="st-key-card_"] {{
    background: #FFFFFF;
    border: 1px solid {BORDER};
    border-radius: 14px;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
    padding: 0.9rem 1.2rem;
}}

/* Small coloured pill for a company's stage. */
.gtm-badge {{
    display: inline-block;
    padding: 0.15rem 0.6rem;
    border-radius: 999px;
    font-size: 0.75rem;
    font-weight: 600;
    white-space: nowrap;
}}
</style>
"""


def apply_theme() -> None:
    """Inject the shared CSS. Call once at the top of every page."""
    st.markdown(_CSS, unsafe_allow_html=True)


def stage_badge(stage: str) -> str:
    """Return HTML for a coloured stage pill. Show it with st.markdown(..., unsafe_allow_html=True)."""
    fg, bg = STAGE_COLOURS.get(stage, GREY)
    return f'<span class="gtm-badge" style="color:{fg};background:{bg}">{html.escape(stage)}</span>'


def stat_card(label: str, value, hint: str = "") -> None:
    """A white card with a small label, a big number and an optional hint line."""
    hint_html = f'<div class="gtm-stat-hint">{html.escape(hint)}</div>' if hint else ""
    st.markdown(
        f'<div class="gtm-card"><div class="gtm-stat-label">{html.escape(label)}</div>'
        f'<div class="gtm-stat-value">{html.escape(str(value))}</div>{hint_html}</div>',
        unsafe_allow_html=True,
    )


def card(key: str):
    """A Streamlit container styled as a card. Use it with `with card("x"):`.
    Inside it you can put any Streamlit widgets (text, buttons...)."""
    return st.container(key=f"card_{key}")
