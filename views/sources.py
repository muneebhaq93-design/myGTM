"""Sources: where this profile's companies come from.

  1. Paste a directory page: for directories My GTM must not read itself (Clutch, G2, HubSpot...)
  2. Discover sources: Claude Code (your plan, with web search) suggests public directories and
     lists for this profile's ICP; you tick which to keep
  3. This profile's sources: every finder that is on, and every paste source, with how many
     companies and people each has produced
"""
import pandas as pd
import streamlit as st

from gtm import claude, db, discover, engine, library, profiles, queries
from gtm.engine import source_label
from gtm.sources import pasted as pasted_source
from gtm.ui import apply_theme, card, page_header

apply_theme()
conn = db.connect()
profile = profiles.active()
pid = profile["id"]

page_header("Sources", f"{profile['name']}: where this profile's companies come from.")

# ---- 1. Paste a directory page --------------------------------------------------------------
with card("paste_box"):
    st.markdown("#### Paste a directory page")
    st.caption("For directories My GTM must not read itself (Clutch, G2, HubSpot): copy the page, paste it here, "
               "and it picks out the companies into this profile's queue.")
    pasted_text = st.text_area("Pasted text", key="paste_text", height=160, label_visibility="collapsed",
                               placeholder="Acme Growth\nBoston, MA · 12 people\nacmegrowth.com\n...")
    preview = pasted_source.parse(pasted_text) if pasted_text.strip() else []
    if pasted_text.strip():
        st.caption(f"Found {len(preview)} companies: " + ", ".join(
            f"{c['name']} ({c['website'].removeprefix('https://')})" for c in preview[:12]) + (" ..." if len(preview) > 12 else ""))
    use_tavily = st.toggle("Also look up founders with Tavily", value=False, key="paste_tavily",
                           help="Off: only their own websites are read (free). On: a founder search for a company "
                                "whose site names nobody, and news once it has a decision maker.")
    cost = min(engine.limits()["tavily_per_run"], 2 * len(preview)) if use_tavily and engine.may_spend(profile) else 0
    st.caption("Free: only their own websites are read." if not cost else
               f"**This may spend up to {cost} Tavily credits** (founder and news look-ups, 2 per company).")
    if st.button("Add to queue", disabled=not preview, icon=":material/playlist_add:"):
        with st.status("Reading their websites…", expanded=True) as box:
            added = pasted_source.save(conn, pid, preview)
            st.write(f"{added} new companies (the rest are already in this profile or already pasted).")
            run = engine.run(conn, profile, only=["pasted"], tavily_on=use_tavily)
            box.update(label=f"{run.new_companies} companies kept, {run.new_people} people queued", state="complete")
        st.session_state["paste_result"] = {"kept": run.new_companies, "people": run.new_people, "not_fit": run.not_fit,
                                            "wrong_group": run.wrong_group, "credits": run.tavily_used}
        st.session_state.pop("paste_text", None)
        st.rerun()
    if st.session_state.get("paste_result"):
        r = st.session_state["paste_result"]
        st.success(f"{r['kept']} companies kept and {r['people']} decision makers added to the queue; {r['not_fit']} did "
                   f"not fit and {r['wrong_group']} were another group. Tavily credits used: {r['credits']}.")

# ---- 2. Discover sources (Claude Code with web search) ------------------------------------------
with card("discover_box"):
    st.markdown("#### Discover sources")
    st.caption("Claude Code searches the web for public directories and lists of this profile's companies. "
               "Each discovery uses some of your Claude plan's limits (one Claude Code request with web search). "
               "LinkedIn is never suggested or read.")
    if st.button("Discover sources", icon=":material/travel_explore:"):
        try:
            with st.spinner("Claude is searching the web for directories (a minute or two)…"):
                st.session_state[f"found_sources_{pid}"] = discover.discover(profile)
        except claude.ClaudeUnavailable as e:
            st.error(str(e))
    found = st.session_state.get(f"found_sources_{pid}")
    if found is not None:
        if not found:
            st.info("Claude found no usable directories this time.")
        else:
            table = pd.DataFrame([{
                "Keep": False, "Source": s["name"], "Link": s["url"], "Companies (about)": s["companies"],
                "Names founders": s["names_founders"],
                "How": f"My GTM reads it ({source_label(s['finder'])})" if s["how"] == "finder" else "Paste it here",
                "What": s["note"]} for s in found])
            edited = st.data_editor(table, hide_index=True, width="stretch", key=f"discover_table_{pid}",
                                    disabled=["Source", "Link", "Companies (about)", "Names founders", "How", "What"],
                                    column_config={"Keep": st.column_config.CheckboxColumn(width="small"),
                                                   "Link": st.column_config.LinkColumn(display_text="Open")})
            picked = [found[i] for i, keep in enumerate(edited["Keep"]) if keep]
            if st.button(f"Keep {len(picked)} for {profile['name']}", type="primary", disabled=not picked):
                profiles.save(discover.keep(profile, picked))
                st.session_state.pop(f"found_sources_{pid}", None)
                st.toast(f"Saved {len(picked)} sources for {profile['name']}")
                st.rerun()

# ---- Founders for saved companies with nobody yet (Tavily, said before spending) --------------
with card("founders_box"):
    kinds = {t.get("business_type") for t in profile["company_types"]}
    what = "agencies" if kinds == {"agency"} else "companies"
    st.markdown(f"#### Find founders for saved {what} with nobody")
    waiting = engine.nobody_yet(conn, profile)
    unknown = conn.execute("SELECT COUNT(*) FROM companies c WHERE c.profile_id = ? AND COALESCE(c.score, 0) > 0 "
                           "AND COALESCE(c.country, '') = '' AND NOT EXISTS (SELECT 1 FROM people p WHERE "
                           "p.company_id = c.id AND p.status != 'Skip')", (pid,)).fetchone()[0]
    cost = engine.founders_may_spend(conn, profile, 10)
    st.caption(f"{len(waiting)} saved {what} fit this profile but have no decision maker yet (best score first; "
               f"{unknown} with an unknown country are left out). Each press looks up 10 of them: one Tavily "
               f"search of LinkedIn search results each. A company searched in the last 30 days is skipped.")
    st.caption(f"**This press may spend up to {cost} Tavily credits.**" if cost else
               "Nothing to look up, or Tavily is off for this profile / has no key (see Setup).")
    if st.button(f"Find founders for saved {what} with nobody", icon=":material/person_search:", disabled=not cost):
        with st.status("Looking up founders…", expanded=False) as box:
            run = engine.find_founders(conn, profile, 10)
            box.update(label=f"{run.new_people} decision makers added to the queue, {run.tavily_used} credits used",
                       state="complete")
        st.session_state["founders_result"] = (run.new_people, run.tavily_used)
        st.rerun()
    if st.session_state.get("founders_result"):
        n, credits = st.session_state["founders_result"]
        st.success(f"{n} decision makers added to this profile's queue. Tavily credits used: {credits}. "
                   "Find new people on Today adds them.")

# ---- 3. This profile's sources ------------------------------------------------------------------
st.header("This profile's sources")
on = {k: source_label(k) for k, v in profile["sources"].items() if v and k not in ("tavily", "company_pages")}
counts = queries.source_counts(conn, pid, {**on, "pasted": "A page you pasted"})
rows = [{"Source": label, "Kind": "Finder (My GTM reads it)", "Companies": counts[k]["companies"],
         "People": counts[k]["people"], "Link": ""} for k, label in on.items()]
paste_sources = profile.get("paste_sources") or []
rows += [{"Source": s["name"], "Kind": "Paste source", "Companies": None, "People": None, "Link": s["url"]}
         for s in paste_sources]
rows.append({"Source": "Pages you pasted (all)", "Kind": "Paste", "Companies": counts["pasted"]["companies"],
             "People": counts["pasted"]["people"], "Link": ""})
st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
             column_config={"Link": st.column_config.LinkColumn(display_text="Open page")})
helpers = [source_label(k) for k in ("tavily", "company_pages") if profile["sources"].get(k)]
st.caption("Companies = found by that source and fitting this profile; People = decision makers saved at them. "
           f"Also on, to look companies up: {', '.join(helpers) or 'nothing'}. Switch finders on or off on Define ICP. "
           "For a paste source: open its page, copy the list and paste it above.")
