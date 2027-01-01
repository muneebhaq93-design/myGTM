"""Shared look for every page of My GTM ("Calm Ocean").

Every page starts with:
    from gtm.ui import apply_theme, page_header
    apply_theme()
    page_header("Today", "20 new people to connect with")

Colours Streamlit understands natively are in .streamlit/config.toml.
This file adds the rest: Inter font, the gradient header band, stat cards,
badges, striped tables and the teal ▶ ice-breaker button.
"""
import html

import pandas as pd
import streamlit as st

from . import profiles

# ---- The palette (one place, so every page uses the same colours) -----------------
BLUE = "#2563EB"
TEAL = "#14B8A6"
AMBER = "#F59E0B"
GREEN = "#16A34A"
PURPLE = "#7C3AED"
INDIGO = "#4F46E5"
NAVY = "#1E3A8A"
TEXT = "#1E293B"
MUTED = "#64748B"
STRIPE = "#F3F7FC"   # alternate table rows
RED = "#DC2626"

# The 24-hour connection counter on Today: level -> (text and edge colour, background).
COUNTER_COLOURS = {
    "normal": ("#0F766E", "#ECFBF8"),   # teal: plenty of room
    "amber": ("#B45309", "#FFF8EB"),    # getting close to the limit
    "red": ("#B91C1C", "#FEE2E2"),      # limit reached
}

# Stat card colours: name -> (edge colour, soft tint behind the card)
CARD_COLOURS = {
    "blue": (BLUE, "#EFF5FF"),
    "teal": (TEAL, "#ECFBF8"),
    "amber": (AMBER, "#FFF8EB"),
    "green": (GREEN, "#EEFBF2"),
    "navy": (NAVY, "#EEF2FA"),   # neutral, for plain totals
}

# Company type badges: (text colour, background). The types come from your ICP profile:
# the first type gets the first colour pair, the second the second, and so on.
TYPE_COLOURS = [
    ("#6D28D9", "#EDE9FE"),   # purple
    ("#1D4ED8", "#DBEAFE"),   # blue
    ("#0F766E", "#CCFBF1"),   # teal
    ("#B45309", "#FEF3C7"),   # amber
    ("#BE185D", "#FCE7F3"),   # pink
]
GREY_BADGE = ("#475569", "#E2E8F0")   # anything unknown
STATUS_BADGES = {
    "To connect": ("#475569", "#E2E8F0"),       # grey
    "Request sent": ("#0F766E", "#CCFBF1"),     # teal
    "Connected": ("#1D4ED8", "#DBEAFE"),        # blue
    "Engaging": ("#4338CA", "#E0E7FF"),         # indigo
    "Follow up": ("#B45309", "#FEF3C7"),        # amber
    "In conversation": ("#15803D", "#DCFCE7"),  # green
    "Skip": ("#B91C1C", "#FEE2E2"),             # light red
}
CONFIDENCE_BADGES = {
    "high": ("#15803D", "#DCFCE7"),
    "medium": ("#B45309", "#FEF3C7"),
    "low": ("#B91C1C", "#FEE2E2"),
}

_CSS = f"""
<style>
/* ---------- Font: Inter from Google Fonts (free) ---------- */
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, .stApp, .stApp p, .stApp li, .stApp label, .stApp input, .stApp textarea,
.stApp button, .stApp h1, .stApp h2, .stApp h3, .stApp h4 {{
    font-family: 'Inter', sans-serif !important;
}}

/* ---------- Spacing and headings ---------- */
.block-container {{ padding-top: 2rem; padding-bottom: 4rem; max-width: 1500px; }}
.stApp h2 {{ font-size: 1.6rem; font-weight: 700; margin-top: 1.8rem; color: {TEXT}; }}
.stApp h3 {{ font-size: 1.25rem; font-weight: 600; color: {TEXT}; }}
[data-testid="stVerticalBlock"] {{ gap: 1.1rem; }}

/* ---------- Sidebar: deep navy, white text, bright blue active page ---------- */
[data-testid="stSidebar"] * {{ color: #FFFFFF; }}
[data-testid="stSidebarNavLink"] {{ border-radius: 8px; margin: 2px 0; padding: 0.45rem 0.75rem; }}
[data-testid="stSidebarNavLink"]:hover {{ background: rgba(255, 255, 255, 0.10); }}
[data-testid="stSidebarNavLink"][aria-current="page"],
[data-testid="stSidebarNavLinkContainer"] a[aria-current="page"] {{
    background: {BLUE} !important;
    box-shadow: 0 2px 8px rgba(37, 99, 235, 0.45);
}}
[data-testid="stSidebarNavLink"] span {{ font-weight: 500; }}

/* ---------- Gradient header band behind each page title ---------- */
.gtm-header {{
    background: linear-gradient(100deg, {BLUE} 0%, {TEAL} 100%);
    border-radius: 16px;
    padding: 1.6rem 2rem;
    margin-bottom: 1.5rem;
    box-shadow: 0 6px 20px rgba(37, 99, 235, 0.18);
}}
.gtm-header .gtm-title {{ color: #FFFFFF; font-size: 2.3rem; font-weight: 800; letter-spacing: -0.02em;
                          line-height: 1.15; margin: 0; }}
.gtm-header .gtm-subtitle {{ color: rgba(255, 255, 255, 0.9); font-size: 1rem; margin-top: 0.35rem; }}

/* ---------- Stat cards: soft tint, bold coloured left edge ---------- */
.gtm-stat {{
    border-radius: 12px;
    border-left: 6px solid;
    padding: 1rem 1.25rem;
    min-height: 150px;   /* all four cards the same height */
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
}}
.gtm-stat-label {{ color: {MUTED}; font-size: 0.85rem; font-weight: 600; text-transform: uppercase;
                   letter-spacing: 0.04em; }}
.gtm-stat-value {{ font-size: 2.2rem; font-weight: 800; line-height: 1.2; }}
.gtm-stat-hint {{ color: {MUTED}; font-size: 0.8rem; margin-top: 0.15rem; }}

/* ---------- The 24-hour connection counter (Today) ---------- */
.gtm-counter {{ border-radius: 12px; border-left: 6px solid; padding: 0.8rem 1.2rem; font-weight: 600; }}
.gtm-counter-normal {{ color: {COUNTER_COLOURS["normal"][0]}; background: {COUNTER_COLOURS["normal"][1]};
                         border-color: {COUNTER_COLOURS["normal"][0]}; }}
.gtm-counter-amber {{ color: {COUNTER_COLOURS["amber"][0]}; background: {COUNTER_COLOURS["amber"][1]};
                         border-color: {COUNTER_COLOURS["amber"][0]}; }}
.gtm-counter-red {{ color: {COUNTER_COLOURS["red"][0]}; background: {COUNTER_COLOURS["red"][1]};
                         border-color: {COUNTER_COLOURS["red"][0]}; }}


/* ---------- Badges (type, status, confidence) ---------- */
.gtm-badge {{ display: inline-block; padding: 0.15rem 0.65rem; border-radius: 999px;
              font-size: 0.75rem; font-weight: 600; white-space: nowrap; }}

/* ---------- Cards: containers made with card("key") ---------- */
[class*="st-key-card_"] {{
    background: #FFFFFF; border: 1px solid #DCE4EE; border-radius: 14px;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06); padding: 1rem 1.25rem;
}}

/* ---------- HTML tables we draw ourselves: tinted header, stripes ---------- */
.gtm-table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; background: #FFFFFF;
              border-radius: 12px; overflow: hidden; }}
.gtm-table th {{ background: #E3ECFA; color: {NAVY}; text-align: left; padding: 0.6rem 0.8rem; font-weight: 600; }}
.gtm-table td {{ padding: 0.55rem 0.8rem; border-top: 1px solid #EDF2F7; }}
.gtm-table tr:nth-child(even) td {{ background: {STRIPE}; }}

/* ---------- The teal ▶ ice-breaker button (made with icebreaker_button) ---------- */
[class*="st-key-ib_"] button {{
    background: {TEAL} !important; border: 1px solid {TEAL} !important; color: #FFFFFF !important;
    font-weight: 600;
}}
[class*="st-key-ib_"] button:hover {{ background: #0D9488 !important; border-color: #0D9488 !important; }}
[class*="st-key-ib_"] button p {{ color: #FFFFFF !important; }}

/* ---------- Text styles the pages use (so no page file holds a colour) ---------- */
.gtm-name {{ font-size: 1.6rem; font-weight: 800; line-height: 1.2; color: {TEXT}; }}
.gtm-sub {{ color: #475569; }}                        /* company and role under a name */
.gtm-muted {{ color: {MUTED}; }}
.gtm-small {{ font-size: 0.9rem; }}
.gtm-faint {{ color: #94A3B8; }}                      /* "unknown" */
.gtm-warn {{ color: #B91C1C; font-size: 0.85rem; }}   /* low-confidence reasons */
.gtm-gap {{ margin-top: 0.3rem; }}
.gtm-line {{ margin: 0.3rem 0; }}
</style>
"""


def apply_theme() -> None:
    """Add the shared CSS. Call once at the top of every page."""
    st.markdown(_CSS, unsafe_allow_html=True)


def page_header(title: str, subtitle: str = "") -> None:
    """The blue-to-teal band with the page title (and an optional line under it)."""
    sub = f'<div class="gtm-subtitle">{html.escape(subtitle)}</div>' if subtitle else ""
    st.markdown(f'<div class="gtm-header"><div class="gtm-title">{html.escape(title)}</div>{sub}</div>',
                unsafe_allow_html=True)


def page_link(target: str, label: str) -> None:
    """A link to another page of the menu. A page opened on its own (a test) has no menu: then the
    page's name is shown instead."""
    try:
        st.page_link(target, label=label, icon=":material/arrow_forward:")
    except Exception:
        st.markdown(f"→ {html.escape(label)}")


def getting_started(current: str = "") -> None:
    """The "Getting started" box at the top of the first pages a new user sees: the four steps,
    a tick for each one done, which step they are on, and a button to it. Gone once all are done.
      1 Setup         Claude Code checked and keys saved (.env exists)
      2 Define ICP    a first profile saved
      3 Sources       the profile has a finder, a list read by Claude or a paste source
      4 Today         a first Find new people press (anyone on a list)"""
    from . import db, env, profiles
    done1 = env.ENV_FILE.exists()
    file = profiles.active_file()
    profile = profiles.active() if file else None
    done2 = bool(file)
    done3 = bool(profile and profiles.finders_on(profile))
    try:
        conn = db.connect()
        done4 = conn.execute("SELECT COUNT(*) FROM people WHERE date_added IS NOT NULL").fetchone()[0] > 0
    except Exception:   # no database to look at (e.g. a test of one page): step 4 counts as not done
        done4 = False
    steps = [("setup", "Setup", "check Claude Code and save your free keys", done1),
             ("define_icp", "Define ICP", "say who you want to meet (your first profile)", done2),
             ("sources", "Sources", "choose where to find them: Discover sources, or paste a directory page", done3),
             ("today", "Today", "press Find new people", done4)]
    if all(d for *_, d in steps):
        return
    here = next(key for key, *_, d in steps if not d)
    lines = []
    for n, (key, name, what, done) in enumerate(steps, 1):
        mark = "✓" if done else ("▶" if key == here else "•")
        line = f"{mark} {n}. {name}: {what}"
        lines.append(f"**{line}** (next step)" if key == here else line)
    with st.container(border=True, key="getting_started"):
        st.markdown("**Getting started**  \n" + "  \n".join(lines))
        target = {"setup": "views/setup.py", "define_icp": "views/define_icp.py", "sources": "views/sources.py",
                  "today": "views/today.py"}[here]
        if current != here:
            page_link(target, f"Go to step {[k for k, *_ in steps].index(here) + 1}: "
                              f"{dict((k, n) for k, n, *_ in steps)[here]}")


def need_a_profile() -> None:
    """On a page that works inside one profile: if there is none yet, say so and stop the page."""
    from . import profiles
    if profiles.active_file() is None:
        st.info("You have no profile yet. Make your first one on Define ICP: who you want to meet.")
        page_link("views/define_icp.py", "Go to Define ICP")
        st.stop()


def stat_card(label: str, value, colour: str = "blue", hint: str = "") -> None:
    """A tinted card with a coloured left edge. colour: blue, teal, amber, green or navy."""
    edge, tint = CARD_COLOURS[colour]
    hint_html = f'<div class="gtm-stat-hint">{html.escape(hint)}</div>' if hint else ""
    st.markdown(
        f'<div class="gtm-stat" style="background:{tint};border-left-color:{edge}">'
        f'<div class="gtm-stat-label">{html.escape(label)}</div>'
        f'<div class="gtm-stat-value" style="color:{edge}">{html.escape(str(value))}</div>{hint_html}</div>',
        unsafe_allow_html=True)


def _badge(label: str, fg: str, bg: str) -> str:
    return f'<span class="gtm-badge" style="color:{fg};background:{bg}">{html.escape(label)}</span>'


def type_badge(kind: str | None, person: bool = False, role: str | None = None) -> str:
    """A company type from the active ICP profile, e.g. 'Agency'. For a person, the profile's
    person label ('Agency owner') only if their OWN title says owner, founder or CEO; anyone
    else gets the company type ('Agency'), so nobody is called an owner by assumption.
    Returns HTML for st.markdown(..., unsafe_allow_html=True)."""
    from . import match
    profile = profiles.active()
    keys = [t["key"] for t in profile["company_types"]]
    fg, bg = TYPE_COLOURS[keys.index(kind) % len(TYPE_COLOURS)] if kind in keys else GREY_BADGE
    as_person = person and match.is_top_level(role)
    return _badge(profiles.type_label(profile, kind, as_person) or "Unknown", fg, bg)


def text(html_text: str, *styles: str) -> str:
    """Wrap HTML in the text styles above: text("Found today", "muted") -> a grey span."""
    classes = " ".join(f"gtm-{s}" for s in styles)
    return f'<span class="{classes}">{html_text}</span>'


def counter_banner(html_text: str, level: str) -> None:
    """The connection counter as a coloured band: level 'normal', 'amber' or 'red'."""
    st.markdown(f'<div class="gtm-counter gtm-counter-{level}">{html_text}</div>', unsafe_allow_html=True)


def status_badge(status: str | None) -> str:
    fg, bg = STATUS_BADGES.get(status or "", GREY_BADGE)
    return _badge(status or "To connect", fg, bg)


def confidence_badge(confidence: str | None) -> str:
    fg, bg = CONFIDENCE_BADGES.get(confidence or "", GREY_BADGE)
    return _badge(confidence or "unchecked", fg, bg)


def striped(df: pd.DataFrame):
    """Light stripes on alternate rows for st.dataframe (the header tint comes from config.toml).
    Use: st.dataframe(striped(df), ...)"""
    def stripe(row):
        colour = STRIPE if row.name % 2 else "#FFFFFF"
        return [f"background-color: {colour}"] * len(row)
    return df.reset_index(drop=True).style.apply(stripe, axis=1)


def icebreaker_button(key, label: str = "▶", help: str = "Generate ice breakers") -> bool:
    """The teal ▶ button. Its key starts with 'ib_', which the CSS above colours teal."""
    return st.button(label, key=f"ib_{key}", help=help)


def card(key: str):
    """A white card you can put any Streamlit widgets in:  with card("x"): ..."""
    return st.container(key=f"card_{key}")
