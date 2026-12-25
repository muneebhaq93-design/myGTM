"""Pieces of the detail panels shared by the People and Companies pages, so a company
looks the same wherever you open it."""
from html import escape

import streamlit as st

from . import db, queries
from .ui import confidence_badge, text, type_badge


def website_link(website: str | None) -> str:
    """'kettlebrook.example' -> a clickable link. Text that is not a web address stays plain."""
    site = (website or "").strip()
    if not site or " " in site:
        return escape(site)
    url = site if site.startswith(("http://", "https://")) else f"https://{site}"
    return f'<a href="{escape(url)}" target="_blank">{escape(site)}</a>'


def company_facts(company: dict) -> None:
    """Type, country, size, founded, funding, tech stack, website; then what they do and your notes."""
    facts = [("Type", type_badge(company["company_type"])),
             ("Country", escape(company["country"] or "")),
             ("Headcount", escape(company["headcount"] or "")),
             ("Founded", company["founded_year"] or ""),
             ("Funding", escape(company["last_funding"] or company["funding_status"] or "")),
             ("Tech stack", escape(company["tech_stack"] or "")),
             ("Website", website_link(company["website"]))]
    unknown = text("unknown", "faint")
    # One compact block, one fact per line.
    st.markdown("<br>".join(f"<b>{label}:</b> {value or unknown}" for label, value in facts),
                unsafe_allow_html=True)
    if company["what_they_do"]:
        st.write(company["what_they_do"])
    if company["research_notes"]:
        with st.expander("Your research notes"):
            st.write(company["research_notes"])


def sources(conn, company_id: int, person_id: int | None = None) -> None:
    """Every enriched fact with its confidence label and 🔗 source link (company facts,
    plus the person's own facts if a person is given)."""
    facts = db.facts_for(conn, company_id)
    if person_id:
        facts += db.facts_for(conn, company_id, person_id)
    if not facts:
        st.caption("No enriched facts yet.")
        return
    lines = []
    for f in facts:
        src = f' <a href="{escape(f["source_url"])}" target="_blank">🔗</a>' if f["source_url"] else ""
        lines.append(f"<div class='gtm-line'>{confidence_badge(f['confidence'])} &nbsp;"
                     f"<b>{escape(f['field'].replace('_', ' '))}:</b> {escape(f['value'])}{src}</div>")
    st.markdown("".join(lines), unsafe_allow_html=True)


def signals(conn, company_id: int) -> None:
    """A company's signals, newest first, with confidence and (if low) the reason in red."""
    sigs = queries.company_signals(conn, company_id)
    if not sigs:
        st.caption("No signals yet.")
        return
    for s in sigs:
        link = f' <a href="{escape(s["url"])}" target="_blank">🔗</a>' if s["url"] else ""
        note = ("<br>" + text(escape(s["date_check"] or ""), "warn")
                if s["confidence"] == "low" else "")
        when = f" · {s['signal_date']}" if s["signal_date"] else ""
        st.markdown(f"{confidence_badge(s['confidence'])} &nbsp;<b>{db.SIGNAL_KINDS.get(s['kind'], s['kind'])}</b>"
                    f"{when}<br>{escape(s['title'])}{link}{note}", unsafe_allow_html=True)


# ---- Ice breakers (Step 5): the same panel on Today (in a pop-up) and on People ----------------

def _source_link(url: str, label: str) -> str:
    """A source as a small link (or just its label when there is no link)."""
    label = escape(label or "source")
    return f'<a href="{escape(url)}" target="_blank">{label}</a>' if url else label


def icebreaker_panel(person_id: int, key: str) -> None:
    """Gather public facts (saved, so pressing again is free), write ice breakers with Claude,
    and show them with a Copy button, a "Used" tick, their fact and its source."""
    from . import claude, icebreakers, research
    conn = db.connect()
    person = conn.execute("SELECT name, icebreakers_on, researched_on FROM people WHERE id = ?", (person_id,)).fetchone()
    lines = icebreakers.saved(conn, person_id)

    # --- Before pressing: say what it will cost.
    a, b = st.columns(2)
    no_credits = a.toggle("No Tavily credits", key=f"ibfree_{key}", help="Use only free and saved facts.")
    refresh = b.checkbox("Refresh: search again", key=f"ibrefresh_{key}", disabled=not person["researched_on"],
                         help="Read their company pages and do the Tavily searches again (new facts).")
    spend = research.may_spend(conn, person_id, not no_credits, refresh)
    st.caption(f"**May spend up to {spend} Tavily credits** (searches on {escape(person['name'])}: posts, podcasts, "
               f"interviews, talks)." if spend else
               "No Tavily credits: uses the facts already saved" + (" (searched on " + person["researched_on"] + ")."
                                                                   if person["researched_on"] and not no_credits else "."))
    if st.button("Write new ice breakers" if lines else "Write ice breakers", key=f"ibgo_{key}", type="primary",
                 icon=":material/edit_note:", help="One Claude Code call on your own plan."):
        try:
            with st.spinner("Gathering public facts and asking Claude (up to a minute or two)…"):
                written, gathered = icebreakers.write(conn, person_id, tavily_on=not no_credits, refresh=refresh)
            st.session_state[f"ibmsg_{key}"] = (
                f"Written {len(written.icebreakers)} ice breakers. Tavily credits used: {gathered.credits}."
                + (f" Plain code removed {len(written.dropped)} that broke the rules." if written.dropped else ""))
            st.session_state.pop("tavily_status", None)   # Today reads the real count again
            st.rerun()
        except claude.ClaudeUnavailable as e:
            st.error(str(e))
    if st.session_state.get(f"ibmsg_{key}"):
        st.success(st.session_state.pop(f"ibmsg_{key}"))

    if not lines:
        st.caption("No ice breakers yet. Writing them gathers public facts first (saved for next time).")
        return

    # --- What they care about, then the ice breakers.
    st.caption(f"Written {lines[0]['written_on']} · facts from: {escape(icebreakers.sources_summary(conn, person_id))}")
    cares = [l for l in lines if l["kind"] == "cares_about"]
    if cares:
        st.markdown("**What they care about**")
        st.markdown("\n".join(f"- {escape(c['text'])} ({_source_link(c['source_url'], c['source_label'])})"
                              for c in cares), unsafe_allow_html=True)
    for l in lines:
        if l["kind"] == "thin":
            st.info(l["text"])
    st.markdown("**Ice breakers**")

    def on_used(ib_id: int) -> None:
        icebreakers.set_used(db.connect(), ib_id, st.session_state[f"ibused_{key}_{ib_id}"])

    for l in (l for l in lines if l["kind"] in icebreakers.KINDS):
        with st.container(border=True):
            head, used = st.columns([4, 1], vertical_alignment="center")
            size = f" · {len(l['text'])}/300 characters" if l["kind"] == "connection_note" else ""
            head.markdown(text(icebreakers.KINDS[l["kind"]] + size, "muted", "small"), unsafe_allow_html=True)
            st.session_state[f"ibused_{key}_{l['id']}"] = bool(l["used"])
            used.checkbox("Used", key=f"ibused_{key}_{l['id']}", on_change=on_used, args=(l["id"],))
            st.code(l["text"], language=None, wrap_lines=True)   # the copy button is at its top right
            st.markdown(text(f"Fact: {escape((l['fact'] or '')[:220])} · "
                             f"{_source_link(l['source_url'], l['source_label'])}", "muted", "small"),
                        unsafe_allow_html=True)
    found = research.saved(conn, person_id)
    with st.expander(f"Facts we found ({len(found)})"):
        for r in found:
            when = f" · {r['info_date']}" if r["info_date"] else ""
            st.markdown(f"- {_source_link(r['url'], r['title'][:120])} "
                        f"{text(escape(r['kind']) + when, 'muted', 'small')}", unsafe_allow_html=True)
        if not found:
            st.caption("Only saved signals were used.")
