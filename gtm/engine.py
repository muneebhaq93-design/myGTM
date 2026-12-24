"""The engine: find companies, their decision makers and fresh signals from free sources,
keep only what fits your ACTIVE ICP profile, and score everything. Plain code, no AI.

One run (python -m gtm discover):
  1. Re-check open job ads; a closed one (404 / gone) is deleted.
  2. Ask every source that is ON in your profile for leads (a company plus whatever people and
     dated signals that source gives). A missing free key skips that source with a message.
  3. Leads already in the database only add their new signals and people (never a second copy:
     same domain or same name = same company). Companies you already looked at recently and
     that did not fit are skipped.
  4. The rest are checked against your profile. Unknown country or size is allowed for now.
  5. The best ones (up to enrich_per_run) are looked up further: their own website, their
     YC page, Companies House directors, Tavily (LinkedIn search snippets, dated news).
  6. Then the full check. Fits are saved with every fact's source; people are added only if
     they are decision makers, and they wait (empty date_added) until "Find new people" puts
     them on Today (Part C). Misfits are remembered so they are not looked up again for a while.
  7. Every company is scored again, and each person's "why now" is set from the best signal.
"""
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from . import clean, db, match, profiles
from .config import load_config
from .sources import Lead, SkipSource, ats, clay, companies_house, funding, hn, hubspot, sec, site, tavily, web, yc


@dataclass
class Run:
    """What one run found, for the summary at the end."""
    found: int = 0
    new_companies: int = 0
    new_people: int = 0
    new_signals: int = 0
    closed_jobs: int = 0
    tavily_used: int = 0      # Tavily searches (credits) this run spent
    not_fit: int = 0
    log: list[str] = field(default_factory=list)


def limits(cfg: dict | None = None) -> dict:
    defaults = {"tavily_monthly": 1000, "tavily_keep_spare": 50, "tavily_per_run": 25, "enrich_per_run": 15,
                "sec_filings_per_run": 40, "recheck_after_days": 30}
    return {**defaults, **((cfg or load_config()).get("engine") or {})}


# ---- Small helpers ------------------------------------------------------------------

def _key(name: str, website: str | None) -> str:
    return clean.domain(website) or re.sub(r"\s+", " ", name.strip().lower())


def _signal_dict(s) -> dict:
    return {"kind": s.kind, "title": s.title, "url": s.url, "signal_date": s.date, "confidence": s.confidence}


def save_signal(conn, company_id: int, s, source: str) -> bool:
    """Save one dated signal with its confidence. Returns True if it was new."""
    if not s.date or s.kind not in db.SIGNAL_KINDS:
        return False   # no real date = no signal
    new = db.add_signal(conn, company_id, s.kind, s.title, s.detail, s.url, s.date, source)
    if new:
        conn.execute("UPDATE signals SET confidence = ?, source_date = ?, date_check = ? "
                     "WHERE company_id = ? AND kind = ? AND title = ? AND url = ?",
                     (s.confidence, s.date, f"Date from the source ({source})", company_id, s.kind, s.title, s.url))
        conn.commit()
    return new


def save_people(conn, profile: dict, company_id: int, type_key: str, people) -> int:
    """Add decision makers only (they wait for a Today slot). Returns how many were new.
    Someone already there, including anyone you marked Not a fit, is never added again."""
    added = 0
    for p in people:
        if not match.is_decision_maker(profile, p.title) or not match.looks_like_a_name(p.name):
            continue
        pid, new = db.add_person(conn, company_id, p.name, role=p.title, person_type=type_key, date_added=None)
        if new:
            db.add_fact(conn, company_id, "role", p.title, p.source_url, person_id=pid)
            db.log_history(conn, pid, "Found by the engine", p.source_url)
            added += 1
    return added


def looked_at_recently(conn, key: str, days: int) -> bool:
    row = conn.execute("SELECT checked_on FROM looked_at WHERE key = ?", (key,)).fetchone()
    return bool(row and row["checked_on"] >= (date.today() - timedelta(days=days)).isoformat())


def remember_not_fit(conn, lead: Lead, reasons: list[str]) -> None:
    conn.execute("INSERT OR REPLACE INTO looked_at (key, name, reason, checked_on) VALUES (?, ?, ?, ?)",
                 (_key(lead.name, lead.website), lead.name, "; ".join(reasons)[:300], date.today().isoformat()))
    conn.commit()


# ---- 1. Open job ads: still open? -------------------------------------------------------

def recheck_hiring(conn, http, max_checks: int = 60) -> int:
    """Delete hiring signals whose job page is gone (404 / 410, or a job board's "no longer
    open" redirect). Returns how many were removed."""
    removed = 0
    rows = conn.execute("SELECT id, company_id, url FROM signals WHERE kind = 'hiring' AND url LIKE 'http%' "
                        "ORDER BY signal_date DESC LIMIT ?", (max_checks,)).fetchall()
    for row in rows:
        if web.is_linkedin(row["url"]) or "news.ycombinator.com" in row["url"]:
            continue
        try:
            r = web.get(http, row["url"], allow_redirects=True)
        except Exception:
            continue   # a site that is down is not proof the job closed
        if r.status_code in (404, 410) or "error=true" in r.url:
            conn.execute("DELETE FROM signals WHERE id = ?", (row["id"],))
            conn.commit()
            db.refresh_why_now(conn, row["company_id"])
            removed += 1
    return removed


# ---- 2. Sources ---------------------------------------------------------------------

def _board_leads(http, profile, cfg, conn) -> list[Lead]:
    """Extra job boards you listed yourself in config.yaml (job_boards). The boards of every
    company found or saved are checked by check_boards() below."""
    leads = []
    for src, slugs in (cfg.get("job_boards") or {}).items():
        for slug in slugs or []:
            if not profiles.source_on(profile, src):
                continue
            try:
                jobs = ats.FETCHERS[src](slug, session=http)
            except Exception:
                continue
            sigs = ats.hiring_signals(jobs, profile["hiring_keywords"])
            if sigs:
                leads.append(Lead(name=slug.replace("-", " ").title(), source=src, source_url=sigs[0].url,
                                  signals=sigs, extra={"boards": [(src, slug)]}))
    return leads


def boards_on(profile: dict) -> list[str]:
    return [b for b in ats.FETCHERS if profiles.source_on(profile, b)]


def lead_boards(http, profile: dict, lead: Lead) -> None:
    """Look for the lead's Greenhouse / Lever / Ashby board (the ones its careers page links
    to, then the names its domain and name suggest) and add matching open jobs as signals."""
    wanted = boards_on(profile)
    if not wanted:
        return
    known = [b for b in lead.extra.get("boards") or [] if b[0] in wanted]
    for board, jobs in ats.find_boards(lead.name, lead.website, http, known):
        if board[0] not in wanted:
            continue
        if board not in (lead.extra.get("boards") or []):
            lead.extra.setdefault("boards", []).append(board)
        lead.signals += ats.hiring_signals(jobs, profile["hiring_keywords"])


def check_boards(conn, http, profile: dict, today, out: "Run", recheck_days: int = 30, max_companies: int = 60) -> None:
    """Every saved company's job boards, every run: companies with a known board are read again
    (new jobs become signals); the others are probed once every `recheck_days` days."""
    wanted = boards_on(profile)
    if not wanted:
        out.log.append("- Job boards: off in your profile")
        return
    since = (date.fromisoformat(today) - timedelta(days=recheck_days)).isoformat()
    rows = conn.execute(
        "SELECT c.*, (SELECT GROUP_CONCAT(value, ' ') FROM facts f WHERE f.company_id = c.id "
        "AND f.field = 'job_board') AS boards FROM companies c "
        "WHERE COALESCE(c.score, 0) > 0 AND (boards_checked_on IS NULL OR boards_checked_on < ? OR EXISTS "
        "(SELECT 1 FROM facts f WHERE f.company_id = c.id AND f.field = 'job_board')) "
        "ORDER BY c.score DESC LIMIT ?", (since, max_companies)).fetchall()
    with_board = new = 0
    for c in rows:
        known = [tuple(b.split(":", 1)) for b in (c["boards"] or "").split()]
        found = ats.find_boards(c["name"], c["website"], http, known)
        for (src, slug), jobs in found:
            if src not in wanted:
                continue
            with_board += 1
            db.add_fact(conn, c["id"], "job_board", f"{src}:{slug}", jobs[0].url if jobs else "")
            for s in fresh_signals(profile, ats.hiring_signals(jobs, profile["hiring_keywords"]), today):
                new += save_signal(conn, c["id"], s, src)
        conn.execute("UPDATE companies SET boards_checked_on = ? WHERE id = ?", (today, c["id"]))
    conn.commit()
    out.new_signals += new
    out.log.append(f"- Job boards (Greenhouse, Lever, Ashby): checked {len(rows)} saved companies, "
                   f"{with_board} have a board, {new} new hiring signals")


def gather(conn, http, profile: dict, cfg: dict, lim: dict, only: list[str] | None, out: Run) -> list[Lead]:
    """Ask every source that is on for leads. A source that fails or has no key is skipped."""
    regions = profiles.region_terms(profile)
    uk_wanted = any(not t["regions"] or clean.mentions_region("UK", t["regions"]) for t in profile["company_types"])
    sources = {
        "jobs": lambda: _board_leads(http, profile, cfg, conn),
        "funding_rss": lambda: [funding.to_lead(i, regions) for url in cfg.get("funding_feeds") or []
                                for i in funding.parse_feed(web.get(http, url).text, source=url)],
        "sec_form_d": lambda: sec.fetch(http, lim["sec_filings_per_run"]),
        "yc": lambda: yc.fetch(http),
        "hn_hiring": lambda: [l for l in hn.fetch(http) if hn.matches_hiring_keywords(l, profile["hiring_keywords"])],
        "clay_partners": lambda: clay.fetch(http),
        "hubspot_partners": lambda: hubspot.fetch(http, conn, profile, lim, max_searches=min(4, lim["run_left"])),
        "companies_house": lambda: ([l for t in profile["company_types"] for kw in t["keywords"][:3]
                                     for l in companies_house.search(http, kw)] if uk_wanted else []),
    }
    labels = {"jobs": "Job boards you listed in config.yaml", **profiles.SOURCES}
    leads = []
    for key, fetch in sources.items():
        if only and key not in only:
            continue
        on = (any(profiles.source_on(profile, k) for k in ("greenhouse", "lever", "ashby"))
              if key == "jobs" else profiles.source_on(profile, key))
        if not on:
            out.log.append(f"- {labels[key]}: off in your profile")
            continue
        try:
            got = fetch()
            out.log.append(f"- {labels[key]}: {len(got)} leads")
            leads += got
        except SkipSource as e:
            out.log.append(f"- {e}")
        except Exception as e:   # one broken source never stops the run
            out.log.append(f"- {labels[key]}: failed ({type(e).__name__}: {str(e)[:120]})")
    # The same company from two sources becomes one lead with everything from both.
    merged: dict[str, Lead] = {}
    for lead in leads:
        k = _key(lead.name, lead.website)
        if k in merged:
            m = merged[k]
            for f in ("website", "country", "headcount", "what_they_do", "funding_status", "last_funding", "tech_stack"):
                setattr(m, f, getattr(m, f) or getattr(lead, f))
            m.founded_year = m.founded_year or lead.founded_year
            m.people += lead.people
            m.signals += lead.signals
            m.extra.update(lead.extra)
        else:
            merged[k] = lead
    return list(merged.values())


# ---- 5. Looking further at the best new leads ------------------------------------------

def enrich(conn, http, profile: dict, lim: dict, lead: Lead, searches: dict, out: Run) -> None:
    """Fill in what the first source did not say, from free places."""
    if lead.source == "clay_partners" and not lead.country:
        lead.country = clay.partner_location(http, lead.source_url)
    if lead.website and profiles.source_on(profile, "company_pages"):
        found = site.read(http, lead.website, lead.name)
        lead.what_they_do = lead.what_they_do or found["description"]
        lead.founded_year = lead.founded_year or (found["founded_year"] if (found["founded_year"] or 0) >= 1950 else None)
        if not lead.headcount and found["headcount"]:
            lead.headcount = found["headcount"]
            lead.extra["headcount_guessed"] = True
        lead.tech_stack = lead.tech_stack or ", ".join(found["tech_stack"])
        lead.people += found["people"]
        lead.signals += found["signals"]
        lead.extra["boards"] = (lead.extra.get("boards") or []) + found["boards"]
        lead.extra["site_page"] = found["pages"][0] if found["pages"] else lead.website
    # Every company's job boards: linked from its site, or guessed from its domain and name.
    lead_boards(http, profile, lead)
    lead.extra["boards_checked"] = True
    if lead.extra.get("yc_url"):
        lead.people += yc.founders(http, lead.extra["yc_url"])
    if lead.extra.get("company_number"):
        try:
            lead.people += companies_house.directors(http, lead.extra["company_number"])
        except SkipSource:
            pass
    # Tavily last, because it spends free searches: people first (only if none found), then news.
    if profiles.source_on(profile, "tavily") and searches["left"] > 0:
        try:
            if not any(match.is_decision_maker(profile, p.title) for p in lead.people):
                lead.people += tavily.people(http, conn, lead.name, lim)
                searches["left"] -= 1
            if searches["left"] > 0:
                lead.signals += tavily.news(http, conn, lead.name, lim)
                searches["left"] -= 1
        except SkipSource as e:
            searches["left"] = 0
            if str(e) not in out.log:
                out.log.append(f"- {e}")


# ---- 6. Saving a company that fits -------------------------------------------------------

def save_company(conn, profile: dict, t: dict, lead: Lead, today) -> int:
    # "San Francisco, CA, USA; United States of America" is saved as the region it matched ("US").
    country = (clean.mentions_region(lead.country, t["regions"]) if t["regions"] else "") or lead.country
    cid = db.upsert_company(
        conn, lead.name, website=lead.website or None, company_type=t["key"],
        country=country or None, headcount=clean.normalize_headcount(lead.headcount)[0] or None,
        founded_year=lead.founded_year, funding_status=lead.funding_status or None,
        last_funding=lead.last_funding or None, tech_stack=lead.tech_stack or None,
        what_they_do=(lead.what_they_do or "")[:600] or None)
    src = lead.source_url
    db.add_fact(conn, cid, "company_type", t["label"], src, inferred=True)   # our keyword match
    for field_name, value in (("website", lead.website), ("country", country), ("location", lead.country),
                              ("founded_year", lead.founded_year), ("last_funding", lead.last_funding)):
        if value:
            db.add_fact(conn, cid, field_name, value, src)
    if lead.headcount:
        value, guessed = clean.normalize_headcount(lead.headcount)
        db.add_fact(conn, cid, "headcount", value, lead.extra.get("site_page") or src,
                    inferred=guessed or bool(lead.extra.get("headcount_guessed")))
    if lead.tech_stack:
        db.add_fact(conn, cid, "tech_stack", lead.tech_stack, lead.extra.get("site_page") or src, inferred=True)
    for src_name, slug in lead.extra.get("boards") or []:
        db.add_fact(conn, cid, "job_board", f"{src_name}:{slug}", lead.extra.get("site_page") or src)
    if lead.extra.get("boards_checked"):
        conn.execute("UPDATE companies SET boards_checked_on = ? WHERE id = ?", (today, cid))
    return cid


def fresh_signals(profile: dict, signals, today) -> list:
    """Only signals that count for this profile right now (switched on, real date, fresh)."""
    seen, out = set(), []
    for s in signals:
        if (s.kind, s.title, s.url) not in seen and match.freshness(profile, _signal_dict(s), today):
            seen.add((s.kind, s.title, s.url))
            out.append(s)
    return out


# ---- 7. Scores and "why now" ----------------------------------------------------------------

def rescore(conn, profile: dict | None = None, today=None) -> int:
    """Score every company again from the active profile and set each person's why now.
    Returns how many companies fit (score above 0)."""
    profile = profile or profiles.active()
    fits = 0
    for c in conn.execute("SELECT * FROM companies").fetchall():
        sigs = [dict(s) for s in conn.execute("SELECT * FROM signals WHERE company_id = ?", (c["id"],))]
        value, _ = match.score(profile, dict(c), sigs, today)
        best = match.best_signal(profile, sigs, today)
        conn.execute("UPDATE companies SET score = ? WHERE id = ?", (value, c["id"]))
        if best:
            conn.execute("UPDATE people SET why_now = ?, why_now_url = ? WHERE company_id = ?",
                         (db.why_now_text(best), best["url"] or "", c["id"]))
        fits += value > 0
    conn.commit()
    return fits


# ---- The whole run ----------------------------------------------------------------

def run(conn, profile: dict | None = None, only: list[str] | None = None, cfg: dict | None = None,
        http=None, today=None) -> Run:
    profile = profile or profiles.active()
    cfg = cfg if cfg is not None else load_config()
    lim = limits(cfg)
    http = http or web.session()
    today = today or date.today().isoformat()
    out = Run()

    if any(profiles.source_on(profile, k) for k in ("greenhouse", "lever", "ashby")) and not only:
        out.closed_jobs = recheck_hiring(conn, http)

    # One Tavily budget for the whole run (HubSpot pages, people, news), never past the free limit.
    used_before = db.searches_used(conn, "tavily")
    lim = {**lim, "run_left": min(lim["tavily_per_run"],
                                  tavily.searches_left(conn, lim["tavily_monthly"], lim["tavily_keep_spare"]))}
    leads = gather(conn, http, profile, cfg, lim, only, out)
    out.found = len(leads)

    # 3. Known companies: only their new signals and people.
    candidates = []
    for lead in leads:
        row = db.find_company(conn, lead.name, lead.website)
        if row:
            for s in fresh_signals(profile, lead.signals, today):
                out.new_signals += save_signal(conn, row["id"], s, lead.source)
            t = profiles.company_type(profile, row["company_type"])
            if t:
                out.new_people += save_people(conn, profile, row["id"], t["key"], lead.people)
            continue
        if looked_at_recently(conn, _key(lead.name, lead.website), lim["recheck_after_days"]):
            continue
        # 4. First check (country and size may still be unknown).
        lead.signals = [s for s in lead.signals if s.date]
        value, problems = match.score(profile, lead.as_company(), [_signal_dict(s) for s in lead.signals],
                                      today, lenient=True)
        if value:
            t = match.company_type_for(profile, lead.as_company())
            candidates.append((value, t["key"], lead))
        else:
            out.not_fit += 1

    # 5 + 6. Look further at the best, then the full check. The places are shared between
    # your company types in turn (best of type 1, best of type 2, ...), so one busy source
    # (e.g. thousands of YC startups) never crowds out the others.
    by_type: dict[str, list] = {}
    for value, key, lead in sorted(candidates, key=lambda x: -x[0]):
        by_type.setdefault(key, []).append((value, lead))
    candidates = []
    while any(by_type.values()):
        for key in list(by_type):
            if by_type[key]:
                candidates.append(by_type[key].pop(0))
    searches = {"left": max(0, lim["run_left"] - (db.searches_used(conn, "tavily") - used_before))}
    for _, lead in candidates[:lim["enrich_per_run"]]:
        enrich(conn, http, profile, lim, lead, searches, out)
        company = lead.as_company()
        t = match.company_type_for(profile, company)
        signals = fresh_signals(profile, lead.signals, today)
        value, problems = match.score(profile, company, [_signal_dict(s) for s in signals], today)
        if not value:
            remember_not_fit(conn, lead, problems)
            out.not_fit += 1
            continue
        cid = save_company(conn, profile, t, lead, today)
        out.new_companies += 1
        for s in signals:
            out.new_signals += save_signal(conn, cid, s, lead.source)
        out.new_people += save_people(conn, profile, cid, t["key"], lead.people)

    # Job boards of every saved company (new ones were checked above, so they are skipped).
    if not only or "jobs" in only:
        rescore(conn, profile, today)   # so the newest scores decide who is checked first
        check_boards(conn, http, profile, today, out, lim["recheck_after_days"])

    waiting = max(0, len(candidates) - lim["enrich_per_run"])
    if waiting:
        out.log.append(f"- {waiting} more companies look like a fit; the next runs will look at them")
    rescore(conn, profile, today)
    out.tavily_used = db.searches_used(conn, "tavily") - used_before
    return out
