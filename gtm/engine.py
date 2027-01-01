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
     YC page, Companies House (directors, incorporation, director changes), Tavily (LinkedIn
     search snippets, dated news, job ads).
  6. Then the full check. Fits are saved with every fact's source; people are added only if
     they are decision makers, and they wait (empty date_added) until "Find new people" puts
     them on Today (Part C). Misfits are remembered so they are not looked up again for a while.
  7. Every company is scored again, and each person's "why now" is set from the best signal.

Only the signals and sources ticked in the active profile are used (see the signal library,
gtm/signal_library.yaml): a signal that is off is never fetched, and never spends a credit.

Every run works inside ONE profile's workspace (profile["id"]): it only reads, adds and scores
that profile's companies, people and signals. Two things are shared by every profile: the
Tavily budget (one account) and "never contact twice" (db.contacted_anywhere). A lead that
clearly belongs to another group (match.wrong_group) is not added; it goes on the profile's
"skipped: wrong group" list (looked_at, kind 'wrong_group') with the reason.
"""
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from . import clean, db, library, match, profiles
from .config import load_config
from .sources import (Lead, Person, Signal, SkipSource, access, ats, clay, claude_reader, companies_house, directories, funding,
                      hn, hubspot, osm, pages, pasted, sec, site, tavily, web, yc)


@dataclass
class Run:
    """What one run found, for the summary at the end."""
    found: int = 0
    new_companies: int = 0
    new_people: int = 0
    new_signals: int = 0
    closed_jobs: int = 0
    tavily_used: int = 0      # Tavily credits this run spent (as Tavily reported for each search)
    tavily_after: dict | None = None   # the month's count, read again from your account at the end
    not_fit: int = 0
    wrong_group: int = 0      # leads that clearly belong to another group (not added)
    run_id: int | None = None # its row in the run log (tables runs / run_steps)
    log: list[str] = field(default_factory=list)


def limits(cfg: dict | None = None) -> dict:
    defaults = {"tavily_monthly": 1000, "tavily_keep_spare": 50, "tavily_per_run": 25, "enrich_per_run": 15,
                "sec_filings_per_run": 40, "recheck_after_days": 30, "claude_reads_per_run": 3}
    return {**defaults, **((cfg or load_config()).get("engine") or {})}


# ---- Tavily: the real count from your account ---------------------------------------

def tavily_status(conn, http=None, cfg: dict | None = None) -> dict:
    """This month's Tavily searches, read again from your Tavily ACCOUNT (a free call, no
    search used). Tavily's own number lags behind by a while, so searches My GTM made that the
    account does not show yet are added on top ("pending"); the total is never too low.
      account       what your Tavily account (and dashboard) says right now
      pending       credits My GTM spent that the account does not show yet
      used, limit   account + pending, and the plan's monthly limit
      left          what My GTM may still spend (it stops `tavily_keep_spare` short of the limit)
      from_account  False if the account could not be read (no key, offline)"""
    lim = limits(cfg)
    usage = tavily.sync_usage(conn, http or web.session())   # also corrects the count in the database
    waiting = tavily.pending(conn)
    used = db.searches_used(conn, "tavily")
    limit = usage[1] if usage else lim["tavily_monthly"]
    return {"account": usage[0] if usage else None, "pending": waiting, "used": used, "limit": limit,
            "left": max(0, limit - lim["tavily_keep_spare"] - used), "keep_spare": lim["tavily_keep_spare"],
            "from_account": bool(usage)}


def tavily_used_text(status: dict) -> str:
    """'52 + 10 this session = 62' while Tavily's count lags behind, else '62'."""
    if status["from_account"] and status["pending"]:
        return f"{status['account']} + {status['pending']} this session = {status['used']}"
    return str(status["used"])


def tavily_line(status: dict) -> str:
    """'Tavily this month: 52 + 10 this session = 62 of 1000 used (...). 888 left for My GTM.'"""
    if not status["from_account"]:
        return (f"Tavily this month: {status['used']} of {status['limit']} used (My GTM's own count: your Tavily "
                f"account could not be read). {status['left']} left for My GTM.")
    if status["pending"]:
        used = (f"{tavily_used_text(status)} of {status['limit']} used "
                f"(your Tavily account shows {status['account']} so far; its count lags behind)")
    else:
        used = f"{status['used']} of {status['limit']} used (your Tavily account)"
    return f"Tavily this month: {used}. {status['left']} left for My GTM (it stops {status['keep_spare']} early)."


# ---- Small helpers ------------------------------------------------------------------

def signal_on(profile: dict, kind: str) -> bool:
    return bool((profile["signals"].get(kind) or {}).get("use"))


# Signals found in news and blog posts. If the kind is off but "news" is on, it counts as news.
NEWS_KINDS = ["news", "founder_posts", "new_service", "client_win", "new_location"]


def needs_job_boards(profile: dict) -> bool:
    """Job boards are only read when the hiring signal (or a "hiring now" filter) is on."""
    return signal_on(profile, "hiring") or any(t["hiring_now"] for t in profile["company_types"])


def _key(name: str, website: str | None) -> str:
    return clean.domain(website) or re.sub(r"\s+", " ", name.strip().lower())


def _signal_dict(s) -> dict:
    return {"kind": s.kind, "title": s.title, "url": s.url, "signal_date": s.date, "confidence": s.confidence}


def save_signal(conn, company_id: int, s, source: str) -> bool:
    """Save one dated signal with its confidence. Returns True if it was new."""
    if not s.date or s.kind not in db.SIGNAL_KINDS:
        return False   # no real date = no signal
    new = db.add_signal(conn, company_id, s.kind, s.title, s.detail, s.url, s.date, source)
    if not new and (library.SIGNALS.get(s.kind) or {}).get("renews"):
        # A "still listed" signal (e.g. Clay partner): seeing it again moves its date forward.
        conn.execute("UPDATE signals SET signal_date = ?, source_date = ? WHERE company_id = ? AND kind = ? "
                     "AND title = ? AND url = ? AND signal_date < ?",
                     (s.date, s.date, company_id, s.kind, s.title, s.url, s.date))
        conn.commit()
    if new:
        conn.execute("UPDATE signals SET confidence = ?, source_date = ?, date_check = ? "
                     "WHERE company_id = ? AND kind = ? AND title = ? AND url = ?",
                     (s.confidence, s.date, f"Date from the source ({source})", company_id, s.kind, s.title, s.url))
        conn.commit()
    return new


def save_people(conn, profile: dict, company_id: int, type_key: str, people, solo: str = "") -> int:
    """Add decision makers only (they wait for a Today slot), best title first, up to the
    profile's max_people_per_company (people you marked Not a fit do not use a place).
    Returns how many were new. Someone already there, including anyone you marked Not a fit,
    is never added again, and nor is anyone you contacted or marked Not a fit in ANY profile.
    A person needs a title from a source; none is ever assumed."""
    cap = profile.get("max_people_per_company", 2)
    company = conn.execute("SELECT name, website FROM companies WHERE id = ?", (company_id,)).fetchone()
    have = conn.execute("SELECT COUNT(*) FROM people WHERE company_id = ? AND status != 'Skip'",
                        (company_id,)).fetchone()[0]
    keep, seen = [], set()
    for p in sorted(people, key=lambda p: match.title_rank(profile, p.title)):
        # A solo consultant is the decision maker of their own company, whatever their title.
        if ((match.is_decision_maker(profile, p.title) or (solo and p.name == solo)) and match.looks_like_a_name(p.name)
                and p.name.lower() not in seen
                and not db.contacted_anywhere(conn, p.name, company["name"], company["website"])):
            seen.add(p.name.lower())
            keep.append(p)
    added = 0
    for p in keep:
        if have >= cap:
            break
        pid, new = db.add_person(conn, company_id, p.name, role=p.title, person_type=type_key, date_added=None)
        if new:
            db.add_fact(conn, company_id, "role", p.title, p.source_url, person_id=pid)
            db.log_history(conn, pid, "Found by the engine", p.source_url)
            added += 1
            have += 1
    return added


def looked_at_recently(conn, profile_id: str, key: str, days: int) -> bool:
    row = conn.execute("SELECT checked_on FROM looked_at WHERE profile_id = ? AND key = ?",
                       (profile_id, key)).fetchone()
    return bool(row and row["checked_on"] >= (date.today() - timedelta(days=days)).isoformat())


def remember_not_fit(conn, profile_id: str, lead: Lead, reasons: list[str], kind: str = "not_fit") -> None:
    """Remember a lead this profile did not add, so it is not looked up again for a while.
    kind 'wrong_group' = it clearly belongs to another group (shown on the Companies page)."""
    # Remembered under its website's domain AND its name: a directory lead comes back next time
    # without its website (that is only found when it is looked at), so it must be known by name too.
    for key in dict.fromkeys([_key(lead.name, lead.website), _key(lead.name, None)]):
        conn.execute("INSERT OR REPLACE INTO looked_at (profile_id, key, name, reason, kind, checked_on) "
                     "VALUES (?, ?, ?, ?, ?, ?)",
                     (profile_id, key, lead.name, "; ".join(reasons)[:300], kind, date.today().isoformat()))
    conn.commit()


# ---- 1. Open job ads: still open? -------------------------------------------------------

def recheck_hiring(conn, http, max_checks: int = 60, profile_id: str | None = None) -> int:
    """Delete hiring signals whose job page is gone (404 / 410, or a job board's "no longer
    open" redirect), in one profile (or every profile if profile_id is None). Returns how many
    were removed."""
    removed = 0
    rows = conn.execute("SELECT id, company_id, url FROM signals WHERE kind = 'hiring' AND url LIKE 'http%' "
                        "AND (? IS NULL OR profile_id = ?) ORDER BY signal_date DESC LIMIT ?",
                        (profile_id, profile_id, max_checks)).fetchall()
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
                                  signals=sigs, extra={"boards": [(src, slug)], "linked_boards": [(src, slug)]}))
    return leads


def boards_on(profile: dict) -> list[str]:
    return [b for b in ats.FETCHERS if profiles.source_on(profile, b)]


def lead_boards(http, profile: dict, lead: Lead) -> None:
    """Look for the lead's Greenhouse / Lever / Ashby board (the ones its careers page links
    to, then the names its domain and name suggest) and add matching open jobs as signals."""
    wanted = boards_on(profile)
    if not wanted or not needs_job_boards(profile):
        return
    known = [b for b in lead.extra.get("boards") or [] if b[0] in wanted]
    # Boards its own website links to (or you listed in config.yaml) are trusted; guessed ones
    # are kept only if the board names this company or its website.
    trusted = [b for b in known if tuple(b) in {tuple(x) for x in lead.extra.get("linked_boards") or []}]
    for board, jobs in ats.find_boards(lead.name, lead.website, http, known, trusted=trusted):
        if board[0] not in wanted:
            continue
        if board not in (lead.extra.get("boards") or []):
            lead.extra.setdefault("boards", []).append(board)
        lead.signals += ats.hiring_signals(jobs, profile["hiring_keywords"])


def check_boards(conn, http, profile: dict, today, out: "Run", recheck_days: int = 30, max_companies: int = 60) -> None:
    """Every saved company's job boards, every run: companies with a known board are read again
    (new jobs become signals); the others are probed once every `recheck_days` days."""
    wanted = boards_on(profile)
    if not wanted or not needs_job_boards(profile):
        out.log.append("- Job boards: off in your profile")
        return
    since = (date.fromisoformat(today) - timedelta(days=recheck_days)).isoformat()
    rows = conn.execute(
        "SELECT c.*, (SELECT GROUP_CONCAT(value, ' ') FROM facts f WHERE f.company_id = c.id "
        "AND f.field = 'job_board') AS boards FROM companies c "
        "WHERE c.profile_id = ? AND COALESCE(c.score, 0) > 0 AND (boards_checked_on IS NULL OR boards_checked_on < ? "
        "OR EXISTS (SELECT 1 FROM facts f WHERE f.company_id = c.id AND f.field = 'job_board')) "
        "ORDER BY c.score DESC LIMIT ?", (profiles.id_of(profile), since, max_companies)).fetchall()
    with_board = new = dropped = 0
    for c in rows:
        known = [tuple(b.split(":", 1)) for b in (c["boards"] or "").split()]
        rejected = []
        found = ats.find_boards(c["name"], c["website"], http, known, rejected=rejected)
        for src, slug in rejected:   # a board saved earlier that turns out to be someone else's
            if (src, slug) in known:
                conn.execute("DELETE FROM facts WHERE company_id = ? AND field = 'job_board' AND value = ?",
                             (c["id"], f"{src}:{slug}"))
                conn.execute("DELETE FROM signals WHERE company_id = ? AND kind = 'hiring' AND source = ?",
                             (c["id"], src))
                dropped += 1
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
                   f"{with_board} have a board, {new} new hiring signals"
                   + (f", {dropped} wrong boards removed (not theirs)" if dropped else ""))


def gather(conn, http, profile: dict, cfg: dict, lim: dict, only: list[str] | None, out: Run,
           today: str | None = None) -> list[Lead]:
    """Ask every source that is on for leads. A source that fails or has no key is skipped."""
    regions = profiles.region_terms(profile)
    uk_wanted = any(not t["regions"] or clean.mentions_region("UK", t["regions"]) for t in profile["company_types"])
    sources = {
        "jobs": lambda: _board_leads(http, profile, cfg, conn),
        "funding_rss": lambda: [funding.to_lead(i, regions) for url in feeds_on(profile, cfg, http, out)
                                for i in funding.parse_feed(web.get(http, url).text, source=url)],
        "sec_form_d": lambda: sec.fetch(http, lim["sec_filings_per_run"]),
        "yc": lambda: yc.fetch(http),
        "hn_hiring": lambda: [l for l in hn.fetch(http) if hn.matches_hiring_keywords(l, profile["hiring_keywords"])],
        "clay_partners": lambda: clay.fetch(http, today),
        "smartlead_partners": lambda: directories.fetch_smartlead(http, conn),
        "instantly_experts": lambda: directories.fetch_instantly(http, conn),
        "apollo_partners": lambda: directories.fetch_apollo(http, conn),
        "claude_read": lambda: claude_reader.fetch(conn, http, profile, lim["claude_reads_per_run"]),
        "hubspot_partners": lambda: hubspot.fetch(http, conn, profile, lim, max_searches=min(4, tavily_left(conn, lim))),
        "companies_house": lambda: ([l for t in profile["company_types"] for kw in t["keywords"][:3]
                                     for l in companies_house.search(http, kw)] if uk_wanted else []),
        "openstreetmap": lambda: osm.fetch(http, conn, profile),
        "web_mention": lambda: web_mentions(http, conn, profile, lim),
        # Your own input, not a finder: companies from a directory page you pasted on Today.
        "pasted": lambda: pasted.leads(conn, profiles.id_of(profile), profile),
    }
    labels = {"jobs": "Job boards you listed in config.yaml", "web_mention": "Web mentions of your phrases",
              "pasted": "Companies from a page you pasted", **profiles.SOURCES}
    leads = []
    for key, fetch in sources.items():
        if only and key not in only:
            continue
        if key == "jobs":
            on = any(profiles.source_on(profile, k) for k in ("greenhouse", "lever", "ashby"))
        elif key == "claude_read" and not profile.get("claude_sources"):
            continue                 # no list to read for this profile
        elif key == "pasted":        # used whenever you pasted something for this profile
            if not pasted.waiting(conn, profiles.id_of(profile)):
                continue
            on = True
        elif key == "web_mention":   # a signal that uses Tavily, not a source of its own
            on = signal_on(profile, "web_mention") and profiles.source_on(profile, "tavily")
            if not on:
                continue
        else:
            on = profiles.source_on(profile, key)
        if not on:
            out.log.append(f"- {labels[key]}: off in your profile")
            continue
        allowed, why = access.source_allowed(http, key)
        if not allowed:   # its site does not allow automated reading: never read, say so
            out.log.append(f"- {labels[key]}: not read, because {why}. Paste its page on Sources instead.")
            continue
        try:
            got = fetch()
            out.log.append(f"- {labels[key]}: {len(got)} leads")
            leads += got
        except SkipSource as e:
            out.log.append(f"- {e}")
        except Exception as e:   # one broken source never stops the run
            out.log.append(f"- {labels[key]}: failed ({type(e).__name__}: {str(e)[:120]})")
    # The same company from two sources becomes one lead with everything from both: the same
    # domain, or (when a directory gave no website yet) the same name, letters only.
    merged: dict[str, Lead] = {}
    by_name: dict[str, str] = {}
    squash = lambda n: re.sub(r"[^a-z0-9]", "", (n or "").lower())
    for lead in leads:
        lead.extra.setdefault("listed_in", [(lead.source, lead.source_url)])
        k = _key(lead.name, lead.website)
        if k not in merged and squash(lead.name) in by_name:
            k = by_name[squash(lead.name)]
        if k in merged:
            m = merged[k]
            for f in ("website", "country", "headcount", "what_they_do", "funding_status", "last_funding", "tech_stack"):
                setattr(m, f, getattr(m, f) or getattr(lead, f))
            m.founded_year = m.founded_year or lead.founded_year
            m.company_type = m.company_type or lead.company_type
            m.people += lead.people
            m.signals += lead.signals
            listed = m.extra.get("listed_in", []) + [x for x in lead.extra["listed_in"] if x not in m.extra.get("listed_in", [])]
            m.extra.update({k2: v for k2, v in lead.extra.items() if k2 not in m.extra or k2 == "listed_in"})
            m.extra["listed_in"] = listed
        else:
            merged[k] = lead
            by_name.setdefault(squash(lead.name), k)
    # A directory that only lists one kind of business (an agency directory) gives that type when
    # the profile has exactly one company type of that kind: its cards rarely use your keywords.
    for lead in merged.values():
        if not lead.company_type and lead.source == "claude_read":   # a list you chose for this profile
            lead.company_type = profiles.guess_company_type(profile, lead.what_they_do) or ""
        if not lead.company_type:
            fits = (library.SOURCES.get(lead.source) or {}).get("fits") or []
            mine = [t for t in profile["company_types"] if t.get("business_type") in fits]
            if len(fits) == 1 and len(mine) == 1:
                lead.company_type = mine[0]["key"]
    return list(merged.values())


def feeds(cfg: dict | None = None) -> list[dict]:
    """The funding RSS feeds in config.yaml, each {url, on, note} (config.yaml says "read: false"; a
    key called "on" would be read by YAML as true). A plain address counts as on."""
    out = []
    for f in (cfg if cfg is not None else load_config()).get("funding_feeds") or []:
        out.append({"url": f, "on": True, "note": ""} if isinstance(f, str) else
                   {"url": f["url"], "on": bool(f.get("read", True)), "note": f.get("note") or ""})
    return out


def feeds_on(profile: dict, cfg: dict, http, out: "Run") -> list[str]:
    """The feeds this profile reads: config.yaml's choice, unless the profile switched one on or
    off (profile["feeds"], the Sources page), and only where the feed's robots.txt allows it."""
    chosen = profile.get("feeds") or {}
    urls = []
    for f in feeds(cfg):
        if not chosen.get(f["url"], f["on"]):
            continue
        if not access.robots_allows(http, f["url"]):
            out.log.append(f"- Funding feed {f['url']}: not read, its robots.txt does not allow it")
            continue
        urls.append(f["url"])
    return urls


def tavily_left(conn, lim: dict) -> int:
    """Tavily searches this run may still spend (one cap for the whole run)."""
    return max(0, lim["run_left"] - (db.searches_used(conn, "tavily") - lim.get("used_before", 0)))


def web_mentions(http, conn, profile: dict, lim: dict) -> list[Lead]:
    """The "web mention" signal: one Tavily search per phrase you chose (1 credit each)."""
    regions = [r for t in profile["company_types"] for r in t["regions"]]
    leads = []
    for phrase in profile.get("web_phrases") or []:
        try:
            leads += tavily.mentions(http, conn, phrase, list(dict.fromkeys(regions)), lim)
        except tavily.OutOfSearches:
            break   # this run's cap (or the month's) is reached: keep what we have
    return leads


def _plain_name(name: str) -> str:
    """'Smile Dental Care Ltd.' -> 'smile dental care' (to match a Companies House name)."""
    words = re.findall(r"[a-z0-9]+", name.lower())
    return " ".join(w for w in words if w not in ("ltd", "limited", "llp", "plc", "the"))


def companies_house_match(http, lead: Lead) -> None:
    """A UK lead without a Companies House number: look its name up (free key) and keep the
    record only if the name is the same. Gives directors and dated signals."""
    try:
        found = companies_house.search(http, lead.name, limit=5)
    except SkipSource:
        return
    for c in found:
        if _plain_name(c.name) == _plain_name(lead.name):
            lead.extra["company_number"] = c.extra["company_number"]
            lead.founded_year = lead.founded_year or c.founded_year
            lead.signals += c.signals
            return


# ---- 5. Looking further at the best new leads ------------------------------------------

SITE_CACHE_DAYS = 7


def read_site(conn, http, website: str, company: str, extra_titles: list[str] | None) -> dict:
    """site.read, kept a week (site_cache): a second run or a re-check never reads the site again."""
    import json
    from dataclasses import asdict
    key = f"{clean.domain(website) or website}|{','.join(sorted(extra_titles or []))}"
    row = conn.execute("SELECT fetched_on, data FROM site_cache WHERE key = ?", (key,)).fetchone()
    if row and row[0] >= (date.today() - timedelta(days=SITE_CACHE_DAYS)).isoformat():
        found = json.loads(row[1])
        found["people"] = [Person(**p) for p in found["people"]]
        found["signals"] = [Signal(**s) for s in found["signals"]]
        found["boards"] = [tuple(b) for b in found["boards"]]
        return found
    found = site.read(http, website, company, extra_titles=extra_titles)
    if found["pages"]:   # a site that answered (an unreachable one is tried again next time)
        data = {**found, "people": [asdict(p) for p in found["people"]], "signals": [asdict(s) for s in found["signals"]]}
        conn.execute("INSERT OR REPLACE INTO site_cache (key, fetched_on, data) VALUES (?, ?, ?)",
                     (key, date.today().isoformat(), json.dumps(data)))
        conn.commit()
    return found


def free_check(profile: dict, lead: Lead, today) -> list[str]:
    """Why a lead fails the profile, using only what the free steps found (directory page,
    website, job boards...). Only problems that no Tavily search could fix count: Tavily looks
    up people and news, which never change a country, a size, a funding stage or an exclusion.
    (A "hiring now" filter could still be met by a Tavily job-ad search, if that signal is on.)
    An empty list = go ahead and spend."""
    company = lead.as_company()
    why = match.wrong_group(profile, company, lead.source)
    if why:
        return [why]
    signals = [_signal_dict(s) for s in fresh_signals(profile, list(lead.signals), today)]
    value, problems = match.score(profile, company, signals, today)
    if value:
        return []
    fixable = {"not hiring now"} if signal_on(profile, "job_ad_search") else set()
    return [p for p in problems if p not in fixable]


def _spend(conn, lead: Lead, what: str, search) -> list:
    """Run one Tavily look-up for a lead and note what it cost (for the run log)."""
    before = db.searches_used(conn, "tavily")
    found = search()
    lead.extra.setdefault("spent", []).append((what, db.searches_used(conn, "tavily") - before, len(found)))
    return found


def enrich(conn, http, profile: dict, lim: dict, lead: Lead, searches: dict, out: Run, today=None) -> None:
    """Fill in what the first source did not say: first from free places (its directory page, its
    own website, job boards, Companies House), then a FREE check of every filter Tavily could not
    change. Only a company that passes it gets Tavily look-ups: a founder search (only if no
    decision maker was found for free), then news (only once it has a decision maker)."""
    if lead.source == "clay_partners" and not lead.country:
        lead.country = clay.partner_location(http, lead.source_url)
    # A partner directory's own page about the agency: its website, and a country if it says one.
    for src, url in lead.extra.get("listed_in") or []:
        if src in directories.DIRECTORIES and (not lead.website or not lead.country):
            found = directories.partner_page(conn, http, url)
            lead.website = lead.website or found["website"]
            lead.country = lead.country or found["location"]
    # Leads that came without a website (the HubSpot directory, a pasted page): find it from the
    # name, for free, and keep it only if that site names the company (site.find_website).
    if not lead.website and profiles.source_on(profile, "company_pages"):
        lead.website = site.find_website(http, lead.name)
        lead.extra["website_guessed"] = bool(lead.website)   # our own find: low confidence
    if lead.website and profiles.source_on(profile, "company_pages"):
        found = read_site(conn, http, lead.website, lead.name, profile.get("decision_maker_titles"))
        lead.what_they_do = lead.what_they_do or found["description"]
        if not lead.country and found["location"]:   # e.g. a directory lead with no country
            lead.country = found["location"]
            lead.extra["location_from"] = found.get("location_from") or "their website"
        lead.founded_year = lead.founded_year or (found["founded_year"] if (found["founded_year"] or 0) >= 1950 else None)
        if not lead.headcount and found["headcount"]:
            lead.headcount = found["headcount"]
            lead.extra["headcount_guessed"] = True
        lead.tech_stack = lead.tech_stack or ", ".join(found["tech_stack"])
        lead.people += found["people"]
        lead.signals += found["signals"]
        lead.extra["boards"] = (lead.extra.get("boards") or []) + found["boards"]
        lead.extra["linked_boards"] = (lead.extra.get("linked_boards") or []) + found["boards"]
        lead.extra["site_page"] = found["pages"][0] if found["pages"] else lead.website
    # Every company's job boards: linked from its site, or guessed from its domain and name.
    lead_boards(http, profile, lead)
    lead.extra["boards_checked"] = True
    # YC's own company pages are never read for founders: YC's terms forbid scraping its site.
    # A page that said your phrase but Tavily gave no date: read the date from the page itself.
    if lead.extra.get("undated_mention"):
        phrase, url = lead.extra.pop("undated_mention")
        when, _ = pages.source_date(url, session=http)
        if when and len(when) == 10:
            lead.signals.append(Signal("web_mention", f'Says "{phrase}"', url, when))
    # UK companies: Companies House (directors, incorporation date, director changes).
    if profiles.source_on(profile, "companies_house"):
        if not lead.extra.get("company_number") and clean.mentions_region(lead.country, ["UK"]):
            companies_house_match(http, lead)
        if lead.extra.get("company_number"):
            try:
                people, signals = companies_house.officers(http, lead.extra["company_number"])
                lead.people += people
                lead.signals += signals
            except SkipSource:
                pass
    # A solo consultant listed under their own name: they are this company's decision maker. Their
    # title only if the directory text or their site says it (Founder / Consultant), else "unknown".
    solo = match.solo_person(lead.name, lead.what_they_do, profiles.keyword_words(profile))
    if solo and not any(p.name == solo for p in lead.people):
        lead.people.append(Person(solo, match.solo_title(lead.what_they_do), lead.source_url))
        lead.extra["solo"] = solo
    # The free check: a company that cannot fit gets no Tavily search at all (it costs 0 credits).
    blocked = free_check(profile, lead, today or date.today().isoformat())
    if blocked:
        lead.extra["blocked_before_spending"] = blocked
        return
    # Tavily last, because it spends credits: people first (only if none found for free), then
    # job ads (only with no job board ad), then news (only once it has a decision maker, so a
    # credit is never spent on news about a company with nobody to contact).
    if profiles.source_on(profile, "tavily") and searches["left"] > 0:
        has_person = lambda: any(match.is_decision_maker(profile, p.title) or p.name == lead.extra.get("solo")
                                 for p in lead.people)
        try:
            if not has_person():
                lead.people += _spend(conn, lead, "founder search",
                                      lambda: tavily.people(http, conn, lead.name, lim, website=lead.website,
                                                            titles=profiles.search_titles(profile)))
                searches["left"] -= 1
            if (searches["left"] > 0 and signal_on(profile, "job_ad_search") and profile["hiring_keywords"]
                    and not any(s.kind == "hiring" for s in lead.signals)):
                lead.signals += _spend(conn, lead, "job-ad search",
                                       lambda: tavily.job_ads(http, conn, lead.name, profile["hiring_keywords"], lim))
                searches["left"] -= 1
            if searches["left"] > 0 and any(signal_on(profile, k) for k in NEWS_KINDS):
                if has_person():
                    lead.signals += _spend(conn, lead, "news search",
                                           lambda: tavily.news(http, conn, lead.name, lim, website=lead.website))
                    searches["left"] -= 1
                else:
                    lead.extra.setdefault("spent", []).append(("news search skipped: no decision maker", 0, 0))
        except SkipSource as e:
            searches["left"] = 0
            if str(e) not in out.log:
                out.log.append(f"- {e}")


# ---- Saved "news" that is not news (clean-up) ------------------------------------------------

def not_news_signals(conn, profile_id: str | None = None) -> list[dict]:
    """Saved news-type signals that the real-news rule (tavily.not_news_reason) rejects: a
    directory listing, a review or sales page, another company's blog... Changes nothing."""
    out = []
    for s in conn.execute("SELECT s.*, c.name AS company, c.website FROM signals s JOIN companies c ON c.id = s.company_id "
                          f"WHERE s.kind IN ({','.join('?' * len(NEWS_KINDS))}) AND (? IS NULL OR s.profile_id = ?)",
                          (*NEWS_KINDS, profile_id, profile_id)).fetchall():
        r = {"url": s["url"], "title": s["title"], "content": s["detail"] or ""}
        why = tavily.not_news_reason(r, s["website"] or "")
        if not why and not tavily.about_company(r, s["company"], s["website"] or ""):
            why = "about something else with the same name"
        if why:
            out.append({**dict(s), "why": why})
    return out


def remove_signals(conn, rows: list[dict]) -> None:
    for r in rows:
        conn.execute("DELETE FROM signals WHERE id = ?", (r["id"],))
    conn.commit()
    for company_id in {r["company_id"] for r in rows}:
        db.refresh_why_now(conn, company_id)


# ---- The run log ---------------------------------------------------------------------------

def _log_start(conn, profile_id: str, kind: str = "find") -> int:
    cur = conn.execute("INSERT INTO runs (profile_id, kind, started_at) VALUES (?, ?, ?)",
                       (profile_id, kind, db.utc_now()))
    conn.commit()
    return cur.lastrowid


def _log_step(conn, run_id: int, company: str, outcome: str, reason: str = "", spent=None, credits: int | None = None):
    """One line of the run log: a company looked at, what Tavily look-ups cost on it, and the result."""
    spent = spent or []
    total = credits if credits is not None else sum(c for _, c, _ in spent)
    words = "; ".join(f"{what}: {c} credit{'s' if c != 1 else ''}, {n} found" if c else what for what, c, n in spent)
    conn.execute("INSERT INTO run_steps (run_id, company, credits, spent_on, outcome, reason) VALUES (?,?,?,?,?,?)",
                 (run_id, company, total, words or "no Tavily look-ups", outcome, reason[:300]))
    conn.commit()


def _log_end(conn, run_id: int, out: "Run") -> None:
    looked = conn.execute("SELECT COUNT(*) FROM run_steps WHERE run_id = ? AND outcome != 'finders'", (run_id,)).fetchone()[0]
    conn.execute("UPDATE runs SET finished_at = ?, looked_at = ?, kept = ?, rejected = ?, credits = ?, new_people = ? "
                 "WHERE id = ?", (db.utc_now(), looked, out.new_companies, out.not_fit + out.wrong_group,
                                  out.tavily_used, out.new_people, run_id))
    conn.commit()


# ---- 6. Saving a company that fits -------------------------------------------------------

def source_label(source: str) -> str:
    """'smartlead_partners' -> 'Smartlead certified partners'; 'pasted' -> 'A page you pasted'."""
    return {"pasted": "A page you pasted", "web_mention": "Web mentions of your phrases",
            "jobs": "Job boards you listed in config.yaml"}.get(source) or (library.SOURCES.get(source) or {}).get("name") or source


def save_listings(conn, company_id: int, lead: Lead) -> None:
    """Every directory a company is listed in, as a fact with its page (Clay, Smartlead...)."""
    for src, url in lead.extra.get("listed_in") or []:
        if src in library.SOURCES and (library.SOURCES[src].get("fits") or []) == ["agency"]:
            db.add_fact(conn, company_id, "listed_in", library.SOURCES[src]["name"], url)


def save_company(conn, profile: dict, t: dict, lead: Lead, today) -> int:
    # "San Francisco, CA, USA; United States of America" is saved as the region it matched ("US").
    country = (clean.mentions_region(lead.country, t["regions"]) if t["regions"] else "") or lead.country
    cid = db.upsert_company(
        conn, lead.name, profile_id=profiles.id_of(profile), website=lead.website or None, company_type=t["key"],
        country=country or None, headcount=clean.normalize_headcount(lead.headcount)[0] or None,
        founded_year=lead.founded_year, funding_status=lead.funding_status or None,
        last_funding=lead.last_funding or None, tech_stack=lead.tech_stack or None,
        what_they_do=(lead.what_they_do or "")[:600] or None)
    src = lead.source_url
    db.add_fact(conn, cid, "company_type", t["label"], src, inferred=True)   # our keyword match
    label = f"Read by Claude: {lead.extra['list_name']}" if lead.extra.get("list_name") else source_label(lead.source)
    db.add_fact(conn, cid, "found_by", label, src)                            # for the Sources page counts
    save_listings(conn, cid, lead)
    for field_name, value in (("website", lead.website), ("country", country), ("location", lead.country),
                              ("founded_year", lead.founded_year), ("last_funding", lead.last_funding)):
        if value:
            guessed = field_name == "website" and bool(lead.extra.get("website_guessed"))
            db.add_fact(conn, cid, field_name, value, lead.website if guessed else src, inferred=guessed)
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
        if s.kind in NEWS_KINDS and not signal_on(profile, s.kind) and signal_on(profile, "news"):
            s.kind = "news"   # e.g. a launch story still counts as news if "new service" is off
        if (s.kind, s.title, s.url) not in seen and match.freshness(profile, _signal_dict(s), today):
            seen.add((s.kind, s.title, s.url))
            out.append(s)
    return out


# ---- Website or tech change (saved companies, every 30 days) --------------------------------

def check_websites(conn, http, profile: dict, today, out: Run, every_days: int = 30, max_companies: int = 20) -> None:
    """Re-read the home page of saved companies (one page each, at most every `every_days`
    days). A tool that was not there at the last look (e.g. online booking, a shop, a chat)
    becomes a "website or tech change" signal, dated the day we first saw it."""
    if not (signal_on(profile, "website_change") and profiles.source_on(profile, "company_pages")):
        return
    since = (date.fromisoformat(today) - timedelta(days=every_days)).isoformat()
    rows = conn.execute(
        "SELECT * FROM companies WHERE profile_id = ? AND website IS NOT NULL AND website != '' "
        "AND COALESCE(score, 0) > 0 AND COALESCE(site_checked_on, date_found, '') < ? ORDER BY score DESC LIMIT ?",
        (profiles.id_of(profile), since, max_companies)).fetchall()
    new = 0
    for c in rows:
        home = c["website"] if c["website"].startswith("http") else f"https://{c['website']}"
        try:
            r = web.get(http, home)
        except Exception:
            continue
        if not r.ok:
            continue
        before = [t.strip() for t in (c["tech_stack"] or "").split(",") if t.strip()]
        now = site.tech_stack(r.text)
        added = [t for t in now if t not in before]
        last_look = c["site_checked_on"] or c["date_found"]
        if added and last_look:   # we looked before, so these are new since then
            for tool in added:
                s = Signal("website_change", f"Added {tool} to their website", r.url, today,
                                  detail=f"Not on their site when we looked on {last_look[:10]}")
                new += save_signal(conn, c["id"], s, "company_pages")
        conn.execute("UPDATE companies SET site_checked_on = ?, tech_stack = ? WHERE id = ?",
                     (today, ", ".join(before + added) or None, c["id"]))
    conn.commit()
    out.new_signals += new
    out.log.append(f"- Websites: re-read {len(rows)} saved companies, {new} new tool changes")


# ---- Tidy saved people: decision makers by title, at most N per company (clean-up) ----------

def _touched(conn, p) -> bool:
    """You already worked with this person: never removed by a clean-up."""
    has_ib = conn.execute("SELECT 1 FROM icebreakers WHERE person_id = ?", (p["id"],)).fetchone()
    return bool(p["request_sent"] or p["status"] not in ("To connect", "Skip") or p["notes"]
                or p["pasted_linkedin_text"] or p["next_follow_up"] or p["linkedin_url"] or has_ib)


def tidy_people(conn, profile: dict | None = None) -> list[dict]:
    """What a clean-up would do, per person (nothing is changed here):
      remove   a duplicate or broken name, a title that is not a decision maker for your
               profile, or over max_people_per_company (best titles are kept)
      keep     you already worked with them (request sent, status, notes, ice breakers...):
               never removed, even if they would be
      retag    kept, and their badge changes: the person label ('Agency owner') only for an
               owner, founder or CEO title; anyone else shows the company type ('Agency')
    People you marked Not a fit are never touched (they are what stops them coming back)."""
    profile = profile or profiles.active()
    cap = profile.get("max_people_per_company", 2)
    out = []
    for c in conn.execute("SELECT id, name FROM companies WHERE profile_id = ? ORDER BY name",
                          (profiles.id_of(profile),)).fetchall():
        people = [dict(r) for r in conn.execute("SELECT * FROM people WHERE company_id = ? AND status != 'Skip' "
                                                "ORDER BY id", (c["id"],))]
        names = [p["name"].lower() for p in people]
        ranked = []
        for p in people:
            why = None
            if not match.looks_like_a_name(p["name"]) or any(
                    p["name"].lower().startswith(n + " ") for n in names if n != p["name"].lower()):
                why = "duplicate or broken name"
            elif not match.is_decision_maker(profile, p["role"]):
                why = f"title '{p['role'] or 'none'}' is not a decision maker for your profile"
            if why:
                out.append({"action": "keep" if _touched(conn, p) else "remove", "why": why, **p, "company": c["name"]})
            else:
                ranked.append(p)
        # Already-worked-with people keep their place first, then the best titles.
        ranked.sort(key=lambda p: (not _touched(conn, p), match.title_rank(profile, p["role"]), p["id"]))
        for i, p in enumerate(ranked):
            if i >= cap:
                out.append({"action": "keep" if _touched(conn, p) else "remove",
                            "why": f"over the limit of {cap} per company", **p, "company": c["name"]})
            elif not match.is_top_level(p["role"]):
                label = profiles.type_label(profile, p["person_type"], person=True)
                out.append({"action": "retag", "why": f"badge '{label}' -> '{profiles.type_label(profile, p['person_type'])}'",
                            **p, "company": c["name"]})
    return out


# ---- Funds and property companies from SEC Form D (clean-up) -------------------------------

def non_operating_companies(conn, profile_id: str | None = None) -> list[dict]:
    """Saved companies from SEC Form D that are funds, banks, insurers or property companies
    (by the industry group we saved from the filing, or by their name), in one profile (or
    every profile if profile_id is None)."""
    out = []
    for c in conn.execute("SELECT id, name, what_they_do FROM companies WHERE (? IS NULL OR profile_id = ?) AND "
                          "(what_they_do LIKE 'Industry (SEC Form D):%' "
                          "OR id IN (SELECT company_id FROM signals WHERE source = 'sec_form_d'))",
                          (profile_id, profile_id)).fetchall():
        industry = (c["what_they_do"] or "").removeprefix("Industry (SEC Form D):").strip()
        if not sec.is_operating_company(industry, c["name"]):
            people = conn.execute("SELECT COUNT(*) FROM people WHERE company_id = ?", (c["id"],)).fetchone()[0]
            out.append({"id": c["id"], "name": c["name"], "industry": industry, "people": people})
    return out


# ---- 7. Scores and "why now" ----------------------------------------------------------------

def rescore(conn, profile: dict | None = None, today=None) -> int:
    """Score every company IN THIS PROFILE again and set each person's why now.
    Returns how many companies fit (score above 0)."""
    profile = profile or profiles.active()
    fits = 0
    for c in conn.execute("SELECT * FROM companies WHERE profile_id = ?", (profiles.id_of(profile),)).fetchall():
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

def may_spend(profile: dict | None = None, cfg: dict | None = None, tavily_on: bool = True) -> int:
    """The most Tavily credits one run could spend (0 = it is free): the per-run cap if Tavily is
    on in the profile and its key is set. Commands and buttons say this BEFORE they run."""
    from . import env
    profile = profile or profiles.active()
    if not tavily_on or not profiles.source_on(profile, "tavily") or not env.key("TAVILY_API_KEY"):
        return 0
    return limits(cfg)["tavily_per_run"]


def without_tavily(profile: dict) -> dict:
    """A copy of the profile with every Tavily use switched off (Tavily itself, the HubSpot
    directory search and web mentions), for a run that must spend no credits."""
    p = {**profile, "sources": {**profile["sources"], "tavily": False, "hubspot_partners": False}}
    return p


def run(conn, profile: dict | None = None, only: list[str] | None = None, cfg: dict | None = None,
        http=None, today=None, tavily_on: bool = True, recheck: set[str] | None = None) -> Run:
    """One engine run. tavily_on=False (discover --no-search) spends no Tavily credits.
    recheck = a set of company keys (domain or name): only those NEW companies are looked at,
    even if they were looked at recently (see recheck_rejected). Saved companies still get
    their new signals, as in every run."""
    profile = profile or profiles.active()
    if not tavily_on:
        profile = without_tavily(profile)
    cfg = cfg if cfg is not None else load_config()
    lim = limits(cfg)
    http = http or web.session()
    today = today or date.today().isoformat()
    out = Run()

    pid = profiles.id_of(profile)   # this run's workspace
    if any(profiles.source_on(profile, k) for k in ("greenhouse", "lever", "ashby")) and not only:
        out.closed_jobs = recheck_hiring(conn, http, profile_id=pid)

    # One Tavily budget for the whole run (HubSpot pages, people, news), never past the free limit.
    # It starts from the real count in your Tavily account (a free call).
    if profiles.source_on(profile, "tavily"):
        usage = tavily.sync_usage(conn, http)
        if usage:
            lim = {**lim, "tavily_monthly": usage[1]}
    used_before = db.searches_used(conn, "tavily")
    lim = {**lim, "used_before": used_before,
           "run_left": min(lim["tavily_per_run"],
                           tavily.searches_left(conn, lim["tavily_monthly"], lim["tavily_keep_spare"]))}
    kind = "re-check" if recheck is not None else "paste" if only == ["pasted"] else "find"
    out.run_id = run_id = _log_start(conn, pid, kind)
    leads = gather(conn, http, profile, cfg, lim, only, out, today)
    out.found = len(leads)
    finder_credits = db.searches_used(conn, "tavily") - used_before
    if finder_credits:   # e.g. the HubSpot directory search, web mentions of your phrases
        _log_step(conn, run_id, "(finders)", "finders", "searches made by the finders themselves", credits=finder_credits)

    # 3. Known companies: only their new signals and people.
    candidates = []
    for lead in leads:
        row = db.find_company(conn, pid, lead.name, lead.website)
        if row:
            save_listings(conn, row["id"], lead)   # e.g. a Clay agency that is also an Apollo partner
            for s in fresh_signals(profile, lead.signals, today):
                out.new_signals += save_signal(conn, row["id"], s, lead.source)
            t = profiles.company_type(profile, row["company_type"])
            if t:
                out.new_people += save_people(conn, profile, row["id"], t["key"], lead.people)
            continue
        if recheck is not None:
            if _key(lead.name, lead.website) not in recheck:
                continue   # a re-check only looks at the companies it was asked to
        elif looked_at_recently(conn, pid, _key(lead.name, lead.website), lim["recheck_after_days"]):
            continue
        # Wrong group: e.g. a SaaS company in an agency profile is not added at all.
        why = match.wrong_group(profile, lead.as_company(), lead.source)
        if why:
            remember_not_fit(conn, pid, lead, [why], kind="wrong_group")
            out.wrong_group += 1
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
    searches = {"left": tavily_left(conn, lim)}
    for _, lead in candidates[:lim["enrich_per_run"]]:
        enrich(conn, http, profile, lim, lead, searches, out, today)
        company = lead.as_company()
        why = match.wrong_group(profile, company, lead.source)   # its own website may say more
        spent = lead.extra.get("spent")
        if why:
            remember_not_fit(conn, pid, lead, [why], kind="wrong_group")
            out.wrong_group += 1
            _log_step(conn, run_id, lead.name, "wrong group", why, spent)
            continue
        t = match.company_type_for(profile, company)
        signals = fresh_signals(profile, lead.signals, today)
        value, problems = match.score(profile, company, [_signal_dict(s) for s in signals], today)
        if not value:
            remember_not_fit(conn, pid, lead, problems)
            out.not_fit += 1
            before = "rejected before spending" if lead.extra.get("blocked_before_spending") else "rejected"
            _log_step(conn, run_id, lead.name, before, "; ".join(problems), spent)
            continue
        cid = save_company(conn, profile, t, lead, today)
        out.new_companies += 1
        for s in signals:
            out.new_signals += save_signal(conn, cid, s, lead.source)
        added = save_people(conn, profile, cid, t["key"], lead.people, solo=lead.extra.get("solo", ""))
        out.new_people += added
        _log_step(conn, run_id, lead.name, "kept", f"{added} decision maker{'s' if added != 1 else ''} added", spent)

    # Job boards of every saved company (new ones were checked above, so they are skipped).
    if not only or "jobs" in only:
        rescore(conn, profile, today)   # so the newest scores decide who is checked first
        check_boards(conn, http, profile, today, out, lim["recheck_after_days"])
    if not only:
        check_websites(conn, http, profile, today, out, lim["recheck_after_days"])

    if out.wrong_group:
        out.log.append(f"- {out.wrong_group} companies are another kind of business than this profile is for "
                       f"and were not added: see Companies > Skipped: wrong group")
    waiting = max(0, len(candidates) - lim["enrich_per_run"])
    if waiting:
        out.log.append(f"- {waiting} more companies look like a fit; the next runs will look at them")
    rescore(conn, profile, today)
    pasted.done(conn, pid)   # pasted companies that are now saved or on the didn't-fit list
    out.tavily_used = db.searches_used(conn, "tavily") - used_before
    _log_end(conn, run_id, out)
    out.tavily_used = db.searches_used(conn, "tavily") - used_before   # every search is counted as it is made
    if out.tavily_used or profiles.source_on(profile, "tavily"):
        out.tavily_after = tavily_status(conn, http, cfg)   # read the account again at the end
    return out


def recheck_rejected(conn, profile: dict, word: str = "country", http=None, cfg: dict | None = None,
                     today=None) -> dict:
    """Look again at the companies this profile rejected for a reason containing `word` (e.g.
    after the country rule learnt US states and big cities). FREE: Tavily is off, so only the
    finders' own lists and the companies' websites are read. Each one is checked with today's
    rules: it is saved if it fits now, or stays on the didn't-fit list with its new reason.
    Returns {"checked": [...names], "kept": [...], "still_rejected": {name: reason}, "not_found": [...]}"""
    pid = profiles.id_of(profile)
    rows = [dict(r) for r in conn.execute("SELECT * FROM looked_at WHERE profile_id = ? AND kind = 'not_fit' "
                                          "AND reason LIKE ?", (pid, f"%{word}%"))]
    keys = {r["key"] for r in rows}
    result = run(conn, profile, cfg=cfg, http=http, today=today, tavily_on=False, recheck=keys)
    # A company is remembered under its website AND its name: each one is counted once.
    out = {"checked": list(dict.fromkeys(r["name"] for r in rows)), "kept": [], "still_rejected": {}, "not_found": [],
           "run": result}
    # What happened to each one is in this run's log (one step per company looked at).
    steps = {s["company"].lower(): s for s in conn.execute("SELECT * FROM run_steps WHERE run_id = ?", (result.run_id,))}
    for r in rows:
        company = db.find_company(conn, pid, r["name"], r["key"] if "." in r["key"] else None)
        step = steps.get(r["name"].lower())
        if company:
            conn.execute("DELETE FROM looked_at WHERE profile_id = ? AND key = ?", (pid, r["key"]))
            if r["name"] not in out["kept"]:
                out["kept"].append(r["name"])
        elif step:
            out["still_rejected"][r["name"]] = step["reason"]
        elif r["name"] not in out["not_found"]:
            out["not_found"].append(r["name"])   # no finder that is on lists it any more
    conn.commit()
    return out


# ---- Founders for saved companies with nobody (the button on Sources) ---------------------

FOUNDER_SEARCH_AGAIN_DAYS = 30


def nobody_yet(conn, profile: dict, limit: int | None = None) -> list[dict]:
    """Saved companies in this profile that fit, have no decision maker yet and a KNOWN country,
    best score first, leaving out any whose founder search ran in the last 30 days."""
    since = (date.today() - timedelta(days=FOUNDER_SEARCH_AGAIN_DAYS)).isoformat()
    rows = [dict(r) for r in conn.execute(
        "SELECT c.* FROM companies c WHERE c.profile_id = ? AND COALESCE(c.score, 0) > 0 "
        "AND COALESCE(c.country, '') != '' "
        "AND NOT EXISTS (SELECT 1 FROM people p WHERE p.company_id = c.id AND p.status != 'Skip') "
        "AND NOT EXISTS (SELECT 1 FROM facts f WHERE f.company_id = c.id AND f.field = 'founder_search' AND f.found_on >= ?) "
        "ORDER BY c.score DESC, c.date_found DESC, c.id", (profiles.id_of(profile), since))]
    return rows[:limit] if limit else rows


def founders_may_spend(conn, profile: dict, limit: int = 10, cfg: dict | None = None) -> int:
    """The most credits one press can spend: 1 per company, at most `limit` (0 = free / not possible)."""
    return min(limit, len(nobody_yet(conn, profile)), limits(cfg)["tavily_per_run"]) if may_spend(profile, cfg) else 0


def find_founders(conn, profile: dict, limit: int = 10, http=None, cfg: dict | None = None) -> Run:
    """One Tavily founder search (LinkedIn search snippets, 1 credit) for each of up to `limit`
    saved companies with nobody yet (nobody_yet), best score first. Decision makers found join
    the profile's queue, as from any run. Every search is noted on the company (a founder_search
    fact), so the same company is not searched again for 30 days. Logged in the run log."""
    http = http or web.session()
    lim = limits(cfg)
    pid = profiles.id_of(profile)
    out = Run()
    out.run_id = run_id = _log_start(conn, pid, "founders")
    used_before = db.searches_used(conn, "tavily")
    lim = {**lim, "used_before": used_before,
           "run_left": min(limit, lim["tavily_per_run"], tavily.searches_left(conn, lim["tavily_monthly"], lim["tavily_keep_spare"]))}
    for c in nobody_yet(conn, profile, limit):
        t = profiles.company_type(profile, c["company_type"])
        if not t:
            continue
        lead = Lead(name=c["name"], source="tavily", source_url="", website=c["website"] or "")
        try:
            found = _spend(conn, lead, "founder search",
                           lambda: tavily.people(http, conn, c["name"], lim, website=c["website"] or "",
                                                 titles=profiles.search_titles(profile)))
        except (SkipSource, tavily.OutOfSearches) as e:
            out.log.append(f"- {e}")
            break
        added = save_people(conn, profile, c["id"], t["key"], found)
        db.add_fact(conn, c["id"], "founder_search", f"{len(found)} found, {added} added", "", inferred=True)
        out.new_people += added
        _log_step(conn, run_id, c["name"], "kept", f"{added} decision maker{'s' if added != 1 else ''} added",
                  lead.extra.get("spent"))
    out.tavily_used = db.searches_used(conn, "tavily") - used_before
    _log_end(conn, run_id, out)
    return out


# ---- "Find new people" (the button on Today, or python -m gtm add-daily) -----------------

@dataclass
class Added:
    people: list[dict] = field(default_factory=list)   # who joined Today, best first
    from_waiting: int = 0      # taken from people found earlier (no searches spent)
    searched: bool = False     # True if the engine had to run to find more
    run: Run | None = None


def waiting_people(conn, profile_id: str) -> list[dict]:
    """This profile's queue: people found but not on Today yet, best company score first.
    Never anyone marked Not a fit, never anyone at a company that does not fit the profile
    (score 0), and never anyone you contacted or marked Not a fit in ANOTHER profile."""
    rows = [dict(r) for r in conn.execute(
        "SELECT p.id, p.name, p.role, c.name AS company, c.website, c.score FROM people p "
        "JOIN companies c ON c.id = p.company_id "
        "WHERE p.profile_id = ? AND p.date_added IS NULL AND p.status != 'Skip' AND COALESCE(c.score, 0) > 0 "
        "ORDER BY c.score DESC, c.date_found DESC, p.id", (profile_id,))]
    return [p for p in rows if not db.contacted_anywhere(conn, p["name"], p["company"], p["website"])]


def _put_on_today(conn, people: list[dict], today: str) -> None:
    for p in people:
        db.update_person(conn, p["id"], date_added=today)
        db.log_history(conn, p["id"], "Joined Today", on=today)


def find_new_people(conn, profile: dict | None = None, limit: int | None = None, search: bool = True,
                    today=None, **run_options) -> Added:
    """Add up to `limit` (default: the profile's people_per_run) new, unique people to this
    profile's Today, best score first.
    1. People found earlier and still waiting in this profile's queue come first: no searches.
    2. Only if that is not enough, the engine runs (free sources; Tavily stops before its
       free limit) and the best of what it found fill the rest.
    It can be pressed any number of times a day; each press adds up to `limit` NEW people.
    A place freed by "Not a fit" is never refilled, because only new people are added."""
    profile = profile or profiles.active()
    limit = limit or profile.get("people_per_run") or profiles.PEOPLE_PER_RUN
    pid = profiles.id_of(profile)
    today = today or date.today().isoformat()
    rescore(conn, profile, today)   # scores follow this profile
    result = Added()
    first = waiting_people(conn, pid)[:limit]
    _put_on_today(conn, first, today)
    result.people, result.from_waiting = first, len(first)
    if len(first) < limit and search:
        result.searched = True
        result.run = run(conn, profile, today=today, **run_options)
        more = waiting_people(conn, pid)[:limit - len(first)]
        _put_on_today(conn, more, today)
        result.people += more
    return result
