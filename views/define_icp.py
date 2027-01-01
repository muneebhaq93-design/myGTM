"""Define ICP: a standard filter panel (like Sales Navigator) for ANY user, any goal.

  1. Pick a profile to edit, or start a new one from a goal preset (Custom = from scratch).
  2. Optionally describe your ICP in plain English and let Claude fill in the filters.
  3. Adjust the filters by hand: company filters for each kind of company you target, and
     person filters (seniority, function), signals and sources. Signals and sources come from
     the signal library (gtm/signal_library.yaml); Claude ranks them for your ICP with a reason
     each and ticks the best ones, and you can change every tick.
  4. Save, and make it the active profile (the one the engine and the pages use).

How the form works: the profile being edited (the "draft") lives in st.session_state. Every
widget's key includes a version number; when the draft changes from outside the widgets
(another profile chosen, Claude filled it in, a company type added), the version goes up, so
every widget starts again from the draft. collect() reads the widgets back into a profile.
"""
import copy
from html import escape

import pandas as pd
import streamlit as st

from gtm import about_me, claude, clean, env, icp_ai, library, profiles
from gtm.ui import apply_theme, card, page_header, text, getting_started

apply_theme()
saved = profiles.list_profiles()
active_file = profiles.active_file()
NEW = "new"
TEMPLATE = "template"   # "+ New profile" started from a copy of the shipped example

page_header("Define ICP", "Who you want to meet: the same standard filters for everyone, "
            "whatever your goal. The engine, the score and every page follow the active profile.")
getting_started("define_icp")   # for a new user: which of the four first steps they are on
if not saved:
    st.info("Welcome to My GTM. Start by describing who you want to meet: pick a goal, "
            "describe your ICP or fill in the filters, then save.")

# ---- The draft ----------------------------------------------------------------------------

def start_draft(choice: str, goal: str = "job_seeker") -> None:
    """Load a saved profile, or a new one from a goal preset, into the form."""
    if choice == NEW and goal == TEMPLATE:
        draft = profiles.from_template()
    elif choice == NEW:
        draft = profiles.new_profile(goal, "")
        draft["company_types"] = [profiles.new_company_type("type1", "Company", "Decision maker")]
    else:
        draft = profiles.load(choice)
    st.session_state["icp_draft"] = draft
    st.session_state["icp_start"] = goal if choice == NEW else None
    st.session_state["icp_v"] = st.session_state.get("icp_v", 0) + 1


if "icp_draft" not in st.session_state:
    start_draft(active_file or NEW)
draft = st.session_state["icp_draft"]
v = st.session_state["icp_v"]


def k(name: str) -> str:
    """A widget key for this version of the form."""
    return f"icp_{v}_{name}"


def collect() -> dict:
    """Read every widget back into one profile (widgets not drawn keep the draft's value)."""
    ss = st.session_state
    p = copy.deepcopy(draft)
    get = lambda name, default: ss.get(k(name), default)
    p["name"] = get("name", p["name"]).strip()
    p["description"] = get("description", p.get("description") or "")
    short = (get("short_name", p.get("short_name") or "") or "").strip()
    if short:
        p["short_name"] = short
    else:
        p.pop("short_name", None)
    p["about_me"] = about_me.normalize({f: get(f"me_{f}", (p.get("about_me") or {}).get(f)) for f in about_me.FIELDS})
    p["seniority"] = get("seniority", p["seniority"])
    p["functions"] = get("functions", p["functions"])
    p["decision_maker_titles"] = [str(x).strip() for x in get("extra_titles", p.get("decision_maker_titles") or [])
                                  if str(x).strip()]
    p["hiring_keywords"] = get("hiring", p["hiring_keywords"])
    p["exclusions"] = get("exclusions", p["exclusions"])
    p["web_phrases"] = get("phrases", p.get("web_phrases") or [])
    p["people_per_run"] = int(get("per_run", p.get("people_per_run") or profiles.PEOPLE_PER_RUN))
    p["max_people_per_company"] = int(get("per_company", p.get("max_people_per_company") or 2))
    for i, t in enumerate(p["company_types"]):
        t["label"] = get(f"t{i}_label", t["label"]).strip()
        t["person_label"] = get(f"t{i}_person", t["person_label"]).strip()
        if k(f"t{i}_label") in ss and not draft.get("file"):
            # A new type's key follows its label: "SaaS company" -> "saas_company".
            t["key"] = "_".join(clean_words(t["label"])) or f"type{i + 1}"
        t["keywords"] = get(f"t{i}_keywords", t["keywords"])
        t["regions"] = get(f"t{i}_regions", t["regions"])
        t["headcount_min"] = whole(get(f"t{i}_min", t["headcount_min"]))
        t["headcount_max"] = whole(get(f"t{i}_max", t["headcount_max"]))
        t["include_unknown_size"] = get(f"t{i}_unknown", t["include_unknown_size"])
        t["include_unknown_country"] = get(f"t{i}_unknown_country", t.get("include_unknown_country", False))
        t["funding_stages"] = get(f"t{i}_funding", t["funding_stages"])
        t["raised_within_months"] = whole(get(f"t{i}_raised", t["raised_within_months"]))
        t["hiring_now"] = get(f"t{i}_hiring", t["hiring_now"])
        t["founded_from"] = whole(get(f"t{i}_from", t["founded_from"]))
        t["founded_to"] = whole(get(f"t{i}_to", t["founded_to"]))
        t["tech_stack"] = get(f"t{i}_tech", t["tech_stack"])
        t["business_type"] = get(f"t{i}_business", t.get("business_type") or "other")
        t["osm_tags"] = get(f"t{i}_osm", t.get("osm_tags") or [])
    table = ss.get(k("signals_table"))
    if isinstance(table, pd.DataFrame):
        for row in table.itertuples():
            p["signals"][row.kind] = {"use": bool(row.use), "fresh_days": int(row.days), "points": int(row.points)}
    table = ss.get(k("sources_table"))
    if isinstance(table, pd.DataFrame):
        for row in table.itertuples():
            p["sources"][row.key] = bool(row.use)
    return p


def clean_words(text: str) -> list[str]:
    import re
    return re.findall(r"[a-z0-9]+", text.lower())


def whole(value):
    return int(value) if value not in (None, "") and int(value) > 0 else None


def redraw(p: dict) -> None:
    """Make p the draft and redraw every widget from it."""
    st.session_state["icp_draft"] = p
    st.session_state["icp_v"] += 1


# ---- 1. Which profile ----------------------------------------------------------------------
names = {p["file"]: p["name"] + ("  (active)" if p["file"] == active_file else "") for p in saved}
choices = [NEW] + list(names)
current = draft.get("file") or NEW
pick, goal_col = st.columns([2, 2], vertical_alignment="bottom")
choice = pick.selectbox("Profile", choices, index=choices.index(current) if current in choices else 0,
                        format_func=lambda f: "＋ New profile" if f == NEW else names[f], key=f"icp_pick_{v}",
                        help="A new profile is its own, empty workspace: its own filters, finders, signals, "
                             "people and Find new people.")
if choice != current:
    start_draft(choice)
    st.rerun()
if choice == NEW:
    goals = list(profiles.PRESETS) + ([TEMPLATE] if profiles.from_template() else [])
    started = st.session_state.get("icp_start") or draft["goal"]
    goal = goal_col.selectbox("Start from", goals, index=goals.index(started) if started in goals else 0,
                              format_func=lambda g: "The example profile (a copy of its filters)" if g == TEMPLATE
                              else profiles.PRESETS[g]["label"] + (" (from scratch)" if g == "custom" else ""),
                              key=f"icp_goal_{v}", help="A goal preset sets the usual signals, seniority and functions; "
                              "the example profile copies its filters, signals and finders. Either way you get a new, "
                              "empty workspace.")
    if goal != started:
        start_draft(NEW, goal)
        st.rerun()
else:
    goal_col.caption(f"Goal: **{profiles.PRESETS[draft['goal']]['label']}**. "
                     f"{profiles.PRESETS[draft['goal']]['help']}")

a, b = st.columns([3, 1.3])
a.text_input("Profile name", value=draft["name"], key=k("name"), placeholder="e.g. SEO clients in the UK")
b.text_input("Short name", value=draft.get("short_name") or "", key=k("short_name"), max_chars=20,
             placeholder="e.g. Clinics", help="Used in the 24-hour connection counter on Today.")

# ---- 2. Plain English -> filters (Claude) ---------------------------------------------------
with card("icp_english"):
    st.markdown("#### Describe your ICP in plain English")
    st.text_area("Who do you want to meet?", value=draft.get("description") or "", key=k("description"),
                 height=100, label_visibility="collapsed",
                 placeholder="e.g. Owners of dental clinics in the UK and Ireland with 5 to 20 staff, "
                             "who are hiring or opened a new clinic recently.")
    if st.button("Fill the filters with Claude", icon=":material/auto_awesome:",
                 help="Uses Claude Code on your own plan (claude -p). You can change everything before saving."):
        p = collect()
        if not p["description"].strip():
            st.warning("Write a description first.")
        else:
            try:
                with st.spinner("Claude is reading your description (up to a minute or two)…"):
                    filters = icp_ai.fill_filters(p["goal"], p["description"])
                redraw(icp_ai.apply(p, filters))
                st.session_state["icp_msg"] = ("Filters filled in, and Claude ranked the signals and sources for "
                                               "this ICP. Check them below, change anything, then save.")
                st.rerun()
            except icp_ai.ClaudeUnavailable as e:
                st.error(str(e))
if st.session_state.get("icp_msg"):
    st.success(st.session_state.pop("icp_msg"))

# ---- About me (for ice breakers) -------------------------------------------------------------
with card("icp_about_me"):
    st.markdown("#### About me (for ice breakers)")
    st.caption("Six short fields so ice breakers sound like you and stay on topics you can follow up on. "
               "Only sent to Claude when you press an ice breaker button.")
    me = about_me.normalize(draft.get("about_me"))
    rough = st.text_area("Describe yourself roughly (optional)", key=k("me_rough"), height=70,
                         placeholder="e.g. Freelance SEO writer, 6 years, mostly dental and health clinics in the UK. "
                                     "Looking for new clients. I don't know the clinical side.")
    if st.button("Fill with Claude", key=k("me_fill"), icon=":material/auto_awesome:",
                 help="One Claude Code call on your own plan. Change anything before saving."):
        if not (rough or "").strip():
            st.warning("Write a rough description first.")
        else:
            try:
                with st.spinner("Claude is reading your description…"):
                    filled = about_me.fill(rough)
                p = collect()
                p["about_me"] = filled
                redraw(p)
                st.session_state["icp_msg"] = "About me filled in. Check the fields, change anything, then save."
                st.rerun()
            except claude.ClaudeUnavailable as e:
                st.error(str(e))
    a, b = st.columns(2)
    for col, f in ((a, "what_i_do"), (b, "what_i_want")):
        col.text_input(about_me.FIELDS[f][0], value=me[f], key=k(f"me_{f}"), max_chars=400 if f == "what_i_do" else 120,
                       placeholder=about_me.FIELDS[f][1])
    a, b, c = st.columns(3)
    for col, f in ((a, "topics"), (b, "stay_away"), (c, "proof")):
        col.multiselect(about_me.FIELDS[f][0], me[f], default=me[f], key=k(f"me_{f}"), accept_new_options=True,
                        max_selections=about_me.MAX_ITEMS, placeholder=about_me.FIELDS[f][1],
                        help={"topics": "The ice breakers' angle comes from these and from what you want.",
                              "stay_away": "Claude is told never to go there; a line that does is removed.",
                              "proof": "Used only when it fits naturally, never as a pitch."}[f])
    tones = about_me.TONES + ([me["tone"]] if me["tone"] not in about_me.TONES else [])
    st.selectbox("Tone", tones, index=tones.index(me["tone"]), key=k("me_tone"), accept_new_options=True)

# ---- 3. Company filters, one card per kind of company --------------------------------------
st.markdown("## Company filters")
stage_labels = profiles.FUNDING_STAGES


def range_picked(i: int) -> None:
    """Quick pick of headcount ranges -> smallest and biggest number."""
    p = collect()
    picked = st.session_state.get(k(f"t{i}_ranges")) or []
    lows, highs = [], []
    for r in picked:
        lo, _, hi = r.replace("+", "-").partition("-")
        lows.append(int(lo))
        highs.append(int(hi) if hi else None)
    if picked:
        p["company_types"][i]["headcount_min"] = min(lows)
        p["company_types"][i]["headcount_max"] = None if None in highs else max(highs)
    redraw(p)


def add_type() -> None:
    p = collect()
    n = len(p["company_types"]) + 1
    p["company_types"].append(profiles.new_company_type(f"type{n}", f"Company type {n}", "Decision maker"))
    redraw(p)


def remove_type(i: int) -> None:
    p = collect()
    p["company_types"].pop(i)
    redraw(p)


for i, t in enumerate(draft["company_types"]):
    with card(f"icp_type_{i}"):
        a, b, bt, c = st.columns([2, 2, 2, 1], vertical_alignment="bottom")
        a.text_input("Kind of company", value=t["label"], key=k(f"t{i}_label"), placeholder="e.g. Dental clinic")
        b.text_input("A person there is called", value=t["person_label"], key=k(f"t{i}_person"),
                     placeholder="e.g. Clinic owner")
        types = list(library.BUSINESS_TYPES)
        bt.selectbox("Business type", types, index=types.index(t.get("business_type") or "other"),
                     key=k(f"t{i}_business"), format_func=lambda b: library.BUSINESS_TYPES[b],
                     help="Which signals and sources suit it (the \"Suits\" column below).")
        c.button("Remove", key=k(f"t{i}_remove"), on_click=remove_type, args=(i,), type="tertiary",
                 icon=":material/delete:", disabled=len(draft["company_types"]) == 1)

        a, b = st.columns(2)
        a.multiselect("Type / industry keywords", t["keywords"], default=t["keywords"], key=k(f"t{i}_keywords"),
                      accept_new_options=True, placeholder="Type a word and press Enter",
                      help="Words a company's description would contain (any of them). E.g. dental clinic, family dentist.")
        b.multiselect("Countries / regions", sorted(set(clean.COMMON_REGIONS) | set(t["regions"])),
                      default=t["regions"], key=k(f"t{i}_regions"), accept_new_options=True,
                      placeholder="Anywhere", help="Empty = anywhere. Nordics, DACH, Benelux and GCC count as their countries.")
        b.checkbox("Include unknown country", value=bool(t.get("include_unknown_country")), key=k(f"t{i}_unknown_country"),
                   help="Keep companies whose country could not be found (not on their directory page, website, "
                        "contact page or phone number). They score 10 points lower than ones in your regions.")

        st.markdown("**Headcount**")
        a, b, c, d = st.columns([3, 1, 1, 1.4], vertical_alignment="bottom")
        a.pills("Quick pick", profiles.HEADCOUNT_RANGES, selection_mode="multi", key=k(f"t{i}_ranges"),
                on_change=range_picked, args=(i,))
        b.number_input("From", value=t["headcount_min"], min_value=1, step=1, key=k(f"t{i}_min"), placeholder="any")
        c.number_input("To", value=t["headcount_max"], min_value=1, step=1, key=k(f"t{i}_max"), placeholder="any")
        d.checkbox("Include unknown size", value=t["include_unknown_size"], key=k(f"t{i}_unknown"),
                   help="Keep companies whose size we could not find (they score a little lower).")

        a, b, c = st.columns([3, 1.2, 1])
        a.multiselect("Funding stage", list(stage_labels), default=t["funding_stages"], key=k(f"t{i}_funding"),
                      format_func=lambda s: stage_labels[s])
        b.number_input("Raised in the last (months)", value=t["raised_within_months"], min_value=1, step=1,
                       key=k(f"t{i}_raised"), placeholder="any time")
        c.toggle("Hiring now", value=t["hiring_now"], key=k(f"t{i}_hiring"),
                 help="Only companies with an open job ad from the last 30 days.")

        a, b, c = st.columns([1, 1, 3])
        a.number_input("Founded from (year)", value=t["founded_from"], min_value=1800, max_value=2100, step=1,
                       key=k(f"t{i}_from"), placeholder="any")
        b.number_input("Founded to (year)", value=t["founded_to"], min_value=1800, max_value=2100, step=1,
                       key=k(f"t{i}_to"), placeholder="any")
        c.multiselect("Tech stack (any of)", sorted(set(["HubSpot", "Salesforce", "Clay", "Marketo", "Intercom",
                                                         "Segment", "Shopify", "WordPress", "Webflow", "Stripe"])
                                                    | set(t["tech_stack"])),
                      default=t["tech_stack"], key=k(f"t{i}_tech"), accept_new_options=True, placeholder="Any tools")
        st.multiselect("OpenStreetMap tags (local businesses)", t.get("osm_tags") or [], default=t.get("osm_tags") or [],
                       key=k(f"t{i}_osm"), accept_new_options=True, placeholder="e.g. amenity=dentist, shop=bakery",
                       help="Only used by the OpenStreetMap source. Without tags it searches place names for "
                            "your keywords. Tags: wiki.openstreetmap.org/wiki/Map_features")

st.button("Add another kind of company", on_click=add_type, icon=":material/add:")

# ---- Person filters --------------------------------------------------------------------------
st.markdown("## Person filters")
with card("icp_person"):
    a, b = st.columns(2)
    a.multiselect("Seniority", list(profiles.SENIORITY), default=draft["seniority"], key=k("seniority"),
                  format_func=lambda s: profiles.SENIORITY[s][0])
    b.multiselect("Function", list(profiles.FUNCTIONS), default=draft["functions"], key=k("functions"),
                  format_func=lambda f: profiles.FUNCTIONS[f][0], placeholder="Any function",
                  help="VP, Head, Director and Manager only count in these functions. "
                       "Owners, founders and C-level always count.")
    titles = draft.get("decision_maker_titles") or []
    st.multiselect("Also counts as a decision maker (job titles)", sorted(set(titles) | set(profiles.SUGGESTED_TITLES)),
                   default=titles, key=k("extra_titles"), accept_new_options=True, placeholder="e.g. Partner, Principal",
                   help="On top of the seniority above, for this profile only. A whole-word match: \"Partner\" "
                        "counts, but not with a junior word in the title (\"Partner Manager\", \"Channel Partner Lead\").")
    a, b = st.columns(2)
    a.multiselect("Job ads that count as a hiring signal", draft["hiring_keywords"], default=draft["hiring_keywords"],
                  key=k("hiring"), accept_new_options=True, placeholder="e.g. office manager, seo, copywriter")
    b.multiselect("Rule out companies that mention", draft["exclusions"], default=draft["exclusions"],
                  key=k("exclusions"), accept_new_options=True, placeholder="e.g. staffing")
    a, b = st.columns(2)
    a.number_input("New people per press of Find new people", min_value=1, max_value=50, step=1,
                   value=int(draft.get("people_per_run") or profiles.PEOPLE_PER_RUN), key=k("per_run"),
                   help="How many new people one press adds to this profile's Today (people_per_run).")
    b.number_input("Decision makers kept per company", min_value=1, max_value=20, step=1,
                   value=int(draft.get("max_people_per_company") or 2), key=k("per_company"),
                   help="Best titles first (max_people_per_company).")

# ---- Signals and sources (from the signal library) -----------------------------------------
st.markdown("## Signals and sources")
st.caption("Only what is ticked is used by the engine and the score. Everything here can really be "
           "fetched (see gtm/signal_library.yaml). \"Suits\" = suits one of your business types.")
notes = draft.get("ai_notes") or {}
your_types = [st.session_state.get(k(f"t{i}_business"), t.get("business_type") or "other")
              for i, t in enumerate(draft["company_types"])]


def ranked(keys: list[str], order: list[str]) -> list[str]:
    """Claude's order first (best first), then the rest in library order."""
    return [x for x in order if x in keys] + [x for x in keys if x not in order]


with card("icp_signals"):
    st.markdown("#### Signals: the reasons to reach out that count")
    rows = pd.DataFrame([{
        "kind": kind, "use": draft["signals"][kind]["use"], "signal": library.SIGNALS[kind]["name"],
        "why": (notes.get("signals") or {}).get(kind) or " ".join(str(library.SIGNALS[kind]["description"]).split()),
        "suits": "✓" if library.fits(library.SIGNALS[kind], your_types) else "",
        "days": draft["signals"][kind]["fresh_days"], "points": draft["signals"][kind]["points"],
        "cost": library.cost(kind)} for kind in ranked(list(draft["signals"]), notes.get("signal_order") or [])])
    edited = st.data_editor(
        rows, hide_index=True, width="stretch", key=f"icp_{v}_signals_editor",
        disabled=["kind", "signal", "why", "suits", "cost"],
        column_order=["use", "signal", "why", "suits", "days", "points", "cost"],
        column_config={"use": st.column_config.CheckboxColumn("Use", width="small"),
                       "signal": st.column_config.TextColumn("Signal", width="medium"),
                       "why": st.column_config.TextColumn("Why (Claude's reason, or what it is)", width="large"),
                       "suits": st.column_config.TextColumn("Suits", width="small"),
                       "days": st.column_config.NumberColumn("Fresh for (days)", min_value=1, step=1, width="small"),
                       "points": st.column_config.NumberColumn("Points (0-60)", min_value=0, max_value=60, step=1,
                                                               width="small"),
                       "cost": st.column_config.TextColumn("Cost", width="medium")})
    st.session_state[k("signals_table")] = edited
    st.caption("A brand-new signal earns its full points, one at the end of its window half. "
               "A source with no real date never makes a signal.")
    st.multiselect("Web mention: phrases a company's own site would say", draft.get("web_phrases") or [],
                   default=draft.get("web_phrases") or [], key=k("phrases"), accept_new_options=True,
                   placeholder='e.g. "now accepting new patients"',
                   help="Used only when the Web mention signal is ticked. Tavily finds pages that say the phrase.")
    phrases = len(st.session_state.get(k("phrases")) or draft.get("web_phrases") or [])
    st.caption(f"Cost: each phrase is 1 Tavily credit per run, so {phrases} phrase{'s' if phrases != 1 else ''} = "
               f"{phrases} credit{'s' if phrases != 1 else ''} per run (inside the run's Tavily cap).")
    ideas = notes.get("ideas") or []
    if ideas:
        st.markdown("**Ideas from Claude (not in the library)**")
        for idea in ideas:
            st.markdown(text(f"💡 {escape(idea['name'])}: idea, not available yet. {escape(idea.get('reason') or '')}",
                             "faint", "small"), unsafe_allow_html=True)

with card("icp_sources"):
    st.markdown("#### Finders (sources): where the engine may look for this profile")
    st.caption("A finder that is not ticked never runs for this profile.")
    src_rows = []
    for key in ranked(list(draft["sources"]), notes.get("source_order") or []):
        entry = library.SOURCES[key]
        needs = entry.get("key") or "none"
        src_rows.append({
            "key": key, "use": draft["sources"][key], "source": entry["name"],
            "why": (notes.get("sources") or {}).get(key) or " ".join(str(entry["description"]).split()),
            "suits": "✓" if library.fits(entry, your_types) else "",
            "needs": "nothing" if needs == "none" else needs + ("" if env.key(needs) else " (missing in .env)"),
            "cost": entry["cost"]})
    edited = st.data_editor(
        pd.DataFrame(src_rows), hide_index=True, width="stretch", key=f"icp_{v}_sources_editor",
        disabled=["key", "source", "why", "suits", "needs", "cost"],
        column_order=["use", "source", "why", "suits", "needs", "cost"],
        column_config={"use": st.column_config.CheckboxColumn("Use", width="small"),
                       "source": st.column_config.TextColumn("Source", width="medium"),
                       "why": st.column_config.TextColumn("Why", width="large"),
                       "suits": st.column_config.TextColumn("Suits", width="small"),
                       "needs": st.column_config.TextColumn("Needs", width="medium"),
                       "cost": st.column_config.TextColumn("Cost", width="medium")})
    st.session_state[k("sources_table")] = edited

# ---- 4. Save ---------------------------------------------------------------------------------
st.markdown("## Save")
profile = collect()
issues = profiles.problems(profile)
clash = (not profile.get("file") and profile["name"]
         and (profiles.PROFILES_DIR / profiles.file_name(profile["name"])).exists())
if clash:
    issues.append("A profile with this name already exists: choose another name.")
for issue in issues:
    st.warning(issue)
a, b, c = st.columns([1.2, 1.4, 3])
make_active = c.checkbox("Make it the active profile", value=True, key=k("make_active"))
if a.button("Save", type="primary", icon=":material/save:", disabled=bool(issues)):
    file = profiles.save(profile)
    if make_active:
        profiles.set_active(file)
    profile["file"] = file
    redraw(profiles.load(file))
    st.session_state["icp_saved"] = f"Saved {profile['name']}" + (" and made it active." if make_active else ".")
    st.rerun()
if draft.get("file") and draft["file"] != active_file:
    if b.button("Make active without changes", icon=":material/check_circle:"):
        profiles.set_active(draft["file"])
        st.rerun()
if st.session_state.get("icp_saved"):
    st.success(st.session_state.pop("icp_saved") + " The engine and every page now follow it. "
               "Scores update the next time you press Find new people (or run python -m gtm rescore).")
