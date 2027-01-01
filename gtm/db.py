"""SQLite storage for My GTM. One file (data/pipeline.db), no server, free.

Every profile is its own WORKSPACE: companies, people, signals and looked_at carry a
profile_id (the profile's id, see gtm/profiles.py), and every page, query and engine run
works inside one profile. The same company can be in two profiles as two separate rows.
Shared by all profiles: the Tavily usage count (one account), and "never contact twice"
(contacted_anywhere below).

Tables
  companies  one row per company we found (its type comes from your ICP profile)
  people     one row per person we may connect with; each belongs to a company
  signals    dated reasons to reach out now (funding, hiring, posts, news...)
  facts      every enriched fact with its source URL and a confidence label
  history    what happened with a person, one line per action

Nobody is ever removed automatically: a person is only marked Skip.
delete_person() exists so you can remove someone on request (GDPR).
"""
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

from . import clean, library
from .config import DEMO, DEMO_RUN, ROOT

# Your real database, or the made-up one in demo mode (see gtm/demo.py).
DB_PATH = DEMO_RUN / "demo.db" if DEMO else ROOT / "data" / "pipeline.db"

# Company and person TYPES are not listed here: they come from your ICP profile
# (gtm/profiles.py), so nothing about one person's ICP is built into the code.
FUNDING_STATUSES = ["funded", "bootstrapped", "unknown"]
# One-click reasons for "Not a fit" (saved with the person, shown on the People page).
SKIP_REASONS = ["Wrong size", "Wrong region", "Wrong kind of company", "Inactive", "Other"]
STATUSES = ["To connect", "Request sent", "Connected", "Engaging",
            "Follow up", "In conversation", "Skip"]

# Signal kinds and their labels come from the signal library (gtm/signal_library.yaml),
# strongest first. Which ones count, and how fresh they must be, is set in your ICP profile.
SIGNAL_KINDS = {k: v["name"] for k, v in library.SIGNALS.items()}

COMPANIES_TABLE = """
CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY,
    profile_id TEXT NOT NULL DEFAULT '',   -- the profile (workspace) this company belongs to
    name TEXT NOT NULL COLLATE NOCASE,
    website TEXT,
    domain TEXT,                  -- 'acme.com', from the website: the same domain is never added twice
    company_type TEXT,            -- a company type key from your ICP profile, e.g. 'agency'
    country TEXT,
    headcount TEXT,               -- a number ("12") or a range ("11-50"); see clean.normalize_headcount
    founded_year INTEGER,
    funding_status TEXT DEFAULT 'unknown',   -- 'funded' | 'bootstrapped' | 'unknown'
    last_funding TEXT,            -- e.g. "$4M seed (Dec 2026)"
    tech_stack TEXT,              -- comma list, e.g. "HubSpot, Clay"
    what_they_do TEXT,
    research_notes TEXT,          -- your own notes / angles about the company
    score INTEGER,                -- 0-100, set by code
    boards_checked_on TEXT,       -- last time we looked for its Greenhouse / Lever / Ashby board
    site_checked_on TEXT,         -- last time we re-read its home page for new tools (website change)
    date_found TEXT,
    UNIQUE(profile_id, name)      -- one company per name in each profile
);
"""

SCHEMA = COMPANIES_TABLE + """
CREATE TABLE IF NOT EXISTS people (
    id INTEGER PRIMARY KEY,
    profile_id TEXT NOT NULL DEFAULT '',   -- always the same as their company's
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    name TEXT NOT NULL COLLATE NOCASE,
    person_type TEXT,             -- the same key as their company's type (labels come from the profile)
    role TEXT,
    linkedin_url TEXT,            -- only a URL YOU pasted; otherwise we show a Google search link
    why_now TEXT,                 -- one line from the company's top signal (no AI)
    why_now_url TEXT,             -- the source of that signal
    date_added TEXT,              -- the day this person joined your Today list (empty = found,
                                  -- waiting for a free slot on a later day; see Engine rules)
    request_sent INTEGER DEFAULT 0,           -- 1 = you sent a connection request
    request_sent_on TEXT,
    request_sent_at TEXT,         -- the exact moment you switched Request sent on, in UTC (for the
                                  -- 24-hour counter); empty for requests marked before it existed
    status TEXT DEFAULT 'To connect',
    skip_reason TEXT,             -- why you marked them "Not a fit" (status Skip)
    next_follow_up TEXT,
    notes TEXT,
    pasted_linkedin_text TEXT,    -- posts or "about" text you paste in by hand
    icebreakers TEXT,             -- empty until you press the ice breaker button
    icebreakers_on TEXT,
    researched_on TEXT,           -- last time public info was gathered for ice breakers
    UNIQUE(company_id, name)      -- never add the same person twice
);
CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY,
    profile_id TEXT NOT NULL DEFAULT '',   -- always the same as their company's
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    person_id INTEGER REFERENCES people(id) ON DELETE CASCADE,  -- e.g. for founder posts
    kind TEXT NOT NULL,           -- a key of SIGNAL_KINDS
    title TEXT NOT NULL,
    detail TEXT, url TEXT, signal_date TEXT, source TEXT,
    source_date TEXT,             -- the publish date found on the source page
    confidence TEXT,              -- 'medium' if the dates match, 'low' if not (see clean.check_signal_date)
    date_check TEXT,              -- a short note explaining the confidence
    UNIQUE(company_id, kind, title, url)
);
CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    person_id INTEGER REFERENCES people(id) ON DELETE CASCADE,  -- empty = about the company
    field TEXT NOT NULL,          -- e.g. 'headcount', 'country', 'role'
    value TEXT NOT NULL,
    source_url TEXT NOT NULL DEFAULT '',
    inferred INTEGER DEFAULT 0,   -- 1 = worked out by us, not stated by the source
    confidence TEXT,              -- 'high' | 'medium' | 'low', set by code (see confidence())
    found_on TEXT
);
-- Public information found for ice breakers (Step 5). Saved, so pressing again costs nothing.
-- person_id empty = about the company (its About / Blog / News pages).
CREATE TABLE IF NOT EXISTS research (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    person_id INTEGER REFERENCES people(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,           -- post, podcast, interview, talk, article, page, signal, pasted
    title TEXT NOT NULL,
    detail TEXT,                  -- the snippet or a short excerpt
    url TEXT NOT NULL DEFAULT '', -- its source (a LinkedIn snippet keeps a Google search link instead)
    info_date TEXT,               -- the date the source gives, if any
    source TEXT,                  -- tavily, company_pages, signal, pasted
    found_on TEXT NOT NULL
);
-- Ice breakers Claude wrote, one row per line. kind: cares_about (a "what they care about"
-- bullet), comment, connection_note, question, or thin (a note that the facts were thin).
CREATE TABLE IF NOT EXISTS icebreakers (
    id INTEGER PRIMARY KEY,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    fact TEXT,                    -- the one real fact it uses
    source_url TEXT,              -- where that fact came from ('' = a saved signal without a link)
    source_label TEXT,            -- e.g. "Podcast (Tavily search)", "Saved signal", "Pasted by you"
    used INTEGER DEFAULT 0,       -- you ticked "Used"
    written_on TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    happened_on TEXT NOT NULL,
    action TEXT NOT NULL,
    note TEXT
);
"""

LOOKED_AT_TABLE = """
CREATE TABLE IF NOT EXISTS looked_at (  -- companies the engine checked for a profile and did not add
    profile_id TEXT NOT NULL DEFAULT '',
    key TEXT NOT NULL,                 -- domain, or the name in lower case
    name TEXT, reason TEXT,
    kind TEXT DEFAULT 'not_fit',       -- 'not_fit', or 'wrong_group' (e.g. a SaaS company in an agency profile)
    checked_on TEXT,                   -- looked at again after engine.recheck_after_days
    PRIMARY KEY (profile_id, key)
);
"""
SCHEMA += LOOKED_AT_TABLE + """
CREATE TABLE IF NOT EXISTS pasted_leads (  -- companies from a directory page YOU pasted (Today), waiting
    profile_id TEXT NOT NULL,              -- for the engine (gtm/sources/pasted.py); the page is never fetched
    key TEXT NOT NULL,                     -- the website's domain
    name TEXT NOT NULL, website TEXT, about TEXT, pasted_on TEXT,
    PRIMARY KEY (profile_id, key)
);
-- Agency directories (gtm/sources/directories.py): what a list or partner page gave, kept a
-- week so the directory is read at most once a week.
CREATE TABLE IF NOT EXISTS directory_cache (
    key TEXT PRIMARY KEY,                   -- "list:<source>" or "page:<url>"
    fetched_on TEXT NOT NULL,
    data TEXT NOT NULL                      -- JSON
);
-- What a company's own website said (gtm/sources/site.py read), kept a week so a re-check or a
-- second run never reads the same site again.
CREATE TABLE IF NOT EXISTS site_cache (
    key TEXT PRIMARY KEY,                   -- the website (and the profile's extra titles)
    fetched_on TEXT NOT NULL,
    data TEXT NOT NULL                      -- JSON
);
-- The run log: one row per engine run, one step per company it looked at (credits and why).
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    profile_id TEXT NOT NULL,
    kind TEXT DEFAULT 'find',               -- find (Find new people / discover) | re-check | paste
    started_at TEXT, finished_at TEXT,      -- UTC
    looked_at INTEGER DEFAULT 0, kept INTEGER DEFAULT 0, rejected INTEGER DEFAULT 0,
    credits INTEGER DEFAULT 0, new_people INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS run_steps (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    company TEXT NOT NULL,
    credits INTEGER DEFAULT 0,
    spent_on TEXT,                          -- e.g. "founder search: 1 credit, 0 found; news search: 1 credit, 2 found"
    outcome TEXT,                           -- kept | rejected | rejected before spending | wrong group | finders
    reason TEXT
);
CREATE TABLE IF NOT EXISTS usage (     -- how many searches a free source used each month
    month TEXT NOT NULL,               -- '2026-12'
    source TEXT NOT NULL,              -- e.g. 'tavily'
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (month, source)
);
"""


def connect(path: Path | str = DB_PATH) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    # One-time upgrade of a database made by the old job-hunt version.
    from . import migrate
    if migrate.needs_migration(conn):
        migrate.run(conn, path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    migrate.update_columns(conn, path)  # small column changes made after the first version
    return conn


def _today() -> str:
    return date.today().isoformat()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def utc_now() -> str:
    """The moment now in UTC, e.g. '2026-12-30T18:45:05+00:00' (shown in your local time)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---- Companies -----------------------------------------------------------------

def find_company(conn, profile_id: str, name: str = "", website: str | None = None):
    """The company in this profile with this website's domain, else with this name (any case).
    None if it is new to this profile."""
    dom = clean.domain(website)
    row = conn.execute("SELECT * FROM companies WHERE profile_id = ? AND domain = ?",
                       (profile_id, dom)).fetchone() if dom else None
    return row or conn.execute("SELECT * FROM companies WHERE profile_id = ? AND name = ?",
                               (profile_id, name.strip())).fetchone()


def upsert_company(conn, name: str, *, profile_id: str, **fields) -> int:
    """Create the company in this profile if new; otherwise fill in only fields that are still
    empty. "Same company" = same domain (acme.com = www.acme.com/about) or same name, inside
    the same profile."""
    name = name.strip()
    fields = {k: v for k, v in fields.items() if v not in (None, "")}
    if clean.domain(fields.get("website")):
        fields["domain"] = clean.domain(fields["website"])
    row = find_company(conn, profile_id, name, fields.get("website"))
    if row is None:
        fields.setdefault("date_found", _today())
        cols = ["profile_id", "name", *fields]
        cur = conn.execute(
            f"INSERT INTO companies ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
            [profile_id, name, *fields.values()])
        conn.commit()
        return cur.lastrowid
    empty = {k: v for k, v in fields.items() if not row[k] or row[k] == "unknown"}
    if empty:
        update_company(conn, row["id"], **empty)
    return row["id"]


def use_search(conn, source: str, n: int = 1) -> None:
    """Count searches used this month (free tiers have a monthly limit)."""
    month = _today()[:7]
    conn.execute("INSERT INTO usage (month, source, count) VALUES (?, ?, ?) "
                 "ON CONFLICT(month, source) DO UPDATE SET count = count + ?", (month, source, n, n))
    conn.commit()


def searches_used(conn, source: str) -> int:
    row = conn.execute("SELECT count FROM usage WHERE month = ? AND source = ?",
                       (_today()[:7], source)).fetchone()
    return row["count"] if row else 0


def update_company(conn, company_id: int, **fields) -> None:
    if fields:
        sets = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(f"UPDATE companies SET {sets} WHERE id = ?", [*fields.values(), company_id])
        conn.commit()


# ---- Signals and "why now" -------------------------------------------------------

def add_signal(conn, company_id: int, kind: str, title: str, detail: str = "", url: str = "",
               signal_date: str = "", source: str = "", person_id: int | None = None) -> bool:
    """Save a signal (skipped if we already have it). Returns True if it was new."""
    if kind not in SIGNAL_KINDS:
        raise ValueError(f"Unknown signal kind {kind!r}; use one of {list(SIGNAL_KINDS)}")
    # The signal belongs to the same profile as its company.
    cur = conn.execute(
        "INSERT OR IGNORE INTO signals (profile_id, company_id, person_id, kind, title, detail, url, signal_date, "
        "source) VALUES ((SELECT profile_id FROM companies WHERE id = ?),?,?,?,?,?,?,?,?)",
        (company_id, company_id, person_id, kind, title, detail, url, signal_date, source))
    conn.commit()
    if cur.rowcount:
        refresh_why_now(conn, company_id)
    return cur.rowcount > 0


def save_date_check(conn, signal_id: int, source_date: str | None, confidence: str, note: str) -> None:
    """Store the result of the signal date check. If the signal had no exact date,
    use the source's date (when the source looks right)."""
    conn.execute(
        "UPDATE signals SET source_date = ?, confidence = ?, date_check = ?, "
        "signal_date = CASE WHEN COALESCE(signal_date, '') = '' AND ? = 'medium' THEN ? ELSE signal_date END "
        "WHERE id = ?", (source_date, confidence, note, confidence, source_date, signal_id))
    conn.commit()


def top_signal(signals: list) -> dict | None:
    """The strongest signal: by kind (see SIGNAL_KINDS order), then the most recent."""
    if not signals:
        return None
    order = list(SIGNAL_KINDS)
    # Sort twice: first newest date first, then by kind. Python's sort keeps the
    # earlier order for ties, so within each kind the newest stays on top.
    sigs = sorted((dict(s) for s in signals), key=lambda s: s["signal_date"] or "", reverse=True)
    sigs.sort(key=lambda s: order.index(s["kind"]) if s["kind"] in order else 99)
    return sigs[0]


def why_now_text(signal: dict | None) -> str:
    """Turn a signal into one plain line, e.g. 'Raised $4M seed (Dec 2026)'. No AI."""
    if not signal:
        return ""
    title = signal["title"].strip()
    lead = {"funding": "Raised", "hiring": "Hiring", "news": "In the news:",
            "new_service": "New:", "client_win": "Client win:", "founder_posts": "Posts about"}.get(signal["kind"], "")
    # Do not repeat the word if the title already starts with it ("Hiring Founding GTM Engineer").
    if lead and title.lower().startswith(lead.rstrip(":").lower()):
        return title
    return f"{lead} {title}".strip()


def refresh_why_now(conn, company_id: int) -> None:
    """Rebuild why_now for every person at a company from its top signal."""
    sigs = conn.execute("SELECT * FROM signals WHERE company_id = ?", (company_id,)).fetchall()
    top = top_signal(sigs)
    conn.execute("UPDATE people SET why_now = ?, why_now_url = ? WHERE company_id = ?",
                 (why_now_text(top), (top or {}).get("url") or "", company_id))
    conn.commit()


# ---- Facts (enrichment with sources) ----------------------------------------------

def confidence(sources_agreeing: int, inferred: bool) -> str:
    """The confidence rule, all done by code (no AI):
       high   = 2 or more different sources give the same value
       medium = one source states it
       low    = we worked it out ourselves (inferred), with no second source agreeing
    """
    if sources_agreeing >= 2:
        return "high"
    return "low" if inferred else "medium"


def add_fact(conn, company_id: int, field: str, value, source_url: str = "",
             person_id: int | None = None, inferred: bool = False) -> None:
    """Store one fact with where it came from, then update the confidence labels."""
    value = str(value).strip()
    if not value:
        return
    # Skip if we already have exactly this fact from this source.
    # ("IS ?" also matches an empty person_id, which "= ?" would not.)
    exists = conn.execute(
        "SELECT 1 FROM facts WHERE company_id = ? AND person_id IS ? AND field = ? AND value = ? "
        "AND source_url = ?", (company_id, person_id, field, value, source_url or "")).fetchone()
    if not exists:
        conn.execute(
            "INSERT INTO facts (company_id, person_id, field, value, source_url, inferred, found_on) "
            "VALUES (?,?,?,?,?,?,?)",
            (company_id, person_id, field, value, source_url or "", int(inferred), _today()))
    # Recount: how many different sources agree on each value of this field?
    rows = conn.execute(
        "SELECT value, COUNT(DISTINCT source_url) AS n, MIN(inferred) AS inferred FROM facts "
        "WHERE company_id = ? AND person_id IS ? AND field = ? GROUP BY value",
        (company_id, person_id, field)).fetchall()
    for r in rows:
        conn.execute(
            "UPDATE facts SET confidence = ? WHERE company_id = ? AND person_id IS ? AND field = ? AND value = ?",
            (confidence(r["n"], bool(r["inferred"])), company_id, person_id, field, r["value"]))
    conn.commit()


def facts_for(conn, company_id: int, person_id: int | None = None) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM facts WHERE company_id = ? AND person_id IS ? ORDER BY field, confidence",
        (company_id, person_id)).fetchall()


# ---- People ----------------------------------------------------------------------

def add_person(conn, company_id: int, name: str, role: str = "", person_type: str = "",
               linkedin_url: str = "", **fields) -> tuple[int, bool]:
    """Add a person unless they already exist at this company (so a skipped person is
    never added again). They join today's list unless you pass date_added=None.
    Returns (person_id, True if new)."""
    name = name.strip()
    row = conn.execute("SELECT id FROM people WHERE company_id = ? AND name = ?",
                       (company_id, name)).fetchone()
    if row:
        return row["id"], False
    profile_id = conn.execute("SELECT profile_id FROM companies WHERE id = ?", (company_id,)).fetchone()[0]
    cols = {"profile_id": profile_id, "company_id": company_id, "name": name, "role": role.strip(),
            "person_type": person_type or None, "linkedin_url": linkedin_url.strip() or None,
            "date_added": _today(), **fields}
    cur = conn.execute(
        f"INSERT INTO people ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
        list(cols.values()))
    conn.commit()
    refresh_why_now(conn, company_id)
    return cur.lastrowid, True


# Statuses that mean you already did something with a person (or chose not to).
UNTOUCHED = "To connect"


def contacted_anywhere(conn, name: str, company_name: str = "", website: str | None = None) -> bool:
    """True if this person (same name, same company by domain or name) is in ANY profile as
    someone you contacted (request sent, or any status past To connect) or marked Not a fit.
    Such a person is never added again, in any profile: your LinkedIn account is one."""
    dom = clean.domain(website)
    return conn.execute(
        "SELECT 1 FROM people p JOIN companies c ON c.id = p.company_id "
        "WHERE p.name = ? AND (p.request_sent = 1 OR p.status != ?) "
        "AND (c.name = ? OR (? != '' AND c.domain = ?)) LIMIT 1",
        (name.strip(), UNTOUCHED, company_name.strip(), dom or "", dom or "")).fetchone() is not None


def update_person(conn, person_id: int, **fields) -> None:
    if fields:
        sets = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(f"UPDATE people SET {sets} WHERE id = ?", [*fields.values(), person_id])
        conn.commit()


def log_history(conn, person_id: int, action: str, note: str = "", on: str | None = None) -> None:
    conn.execute("INSERT INTO history (person_id, happened_on, action, note) VALUES (?,?,?,?)",
                 (person_id, on or _today(), action, note))
    conn.commit()


def set_request_sent(conn, person_id: int, sent: bool, at: str | None = None) -> None:
    """The 'Request sent' toggle. On: save today's date and the exact time in UTC (it counts for
    the 24-hour connection counter). Off: undo both, so it no longer counts."""
    p = conn.execute("SELECT status FROM people WHERE id = ?", (person_id,)).fetchone()
    if sent:
        status = "Request sent" if p["status"] == "To connect" else p["status"]
        update_person(conn, person_id, request_sent=1, request_sent_on=_today(),
                      request_sent_at=at or utc_now(), status=status)
        log_history(conn, person_id, "Sent connection request")
    else:
        status = "To connect" if p["status"] == "Request sent" else p["status"]
        update_person(conn, person_id, request_sent=0, request_sent_on=None, request_sent_at=None, status=status)
        log_history(conn, person_id, "Undid 'request sent'")


def set_status(conn, person_id: int, status: str) -> None:
    """Change a person's status and note it in their history."""
    if status not in STATUSES:
        raise ValueError(f"Unknown status {status!r}")
    update_person(conn, person_id, status=status)
    log_history(conn, person_id, f"Status set to {status}")


def set_follow_up(conn, person_id: int, when: str | None) -> None:
    """Set (or clear, with None) the next follow-up date, as 'YYYY-MM-DD'."""
    update_person(conn, person_id, next_follow_up=when)
    log_history(conn, person_id, f"Follow-up set for {when}" if when else "Follow-up cleared")


def mark_not_fit(conn, person_id: int, reason: str = "") -> str:
    """'Not a fit': status Skip plus an optional reason. They stay in the database and the
    engine never suggests them again. Returns their old status, so it can be undone."""
    old = conn.execute("SELECT status FROM people WHERE id = ?", (person_id,)).fetchone()["status"]
    update_person(conn, person_id, status="Skip", skip_reason=reason or None)
    log_history(conn, person_id, f"Not a fit ({reason})" if reason else "Not a fit")
    return old


def restore(conn, person_id: int, status: str = "To connect") -> None:
    """Undo 'Not a fit': give them back a status and clear the reason."""
    update_person(conn, person_id, status=status, skip_reason=None)
    log_history(conn, person_id, f"Restored as {status}")


def delete_person(conn, person_id: int) -> None:
    """Remove a person and everything about them (history, facts, their signals). For GDPR requests."""
    conn.execute("DELETE FROM people WHERE id = ?", (person_id,))
    conn.commit()


def delete_company(conn, company_id: int) -> None:
    """Remove a company with its people, signals and facts (they are deleted with it)."""
    conn.execute("DELETE FROM companies WHERE id = ?", (company_id,))
    conn.commit()


def linkedin_link(person: dict, company_name: str, website: str | None = None) -> str:
    """The pasted LinkedIn URL, or a Google search link for name + company (or its web address)
    + title (gtm/linkedin.py). We never fetch LinkedIn ourselves."""
    from .linkedin import search_link
    return person.get("linkedin_url") or search_link(
        person["name"], company_name, website or person.get("company_website") or "", person.get("role") or "")
