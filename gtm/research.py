"""Public information about ONE person, for their ice breakers. Runs only when you press the
ice breaker button (or `python -m gtm icebreaker`), never in bulk.

  1. Free, from what we already have: the company's saved signals (with their sources), and
     the company's own About, Blog and News pages (read once, then saved).
  2. Up to 3 Tavily searches on the person's name and company: recent posts, podcasts,
     interviews and talks. LinkedIn only as SEARCH SNIPPETS: we read the result text and store
     a Google search link, never a linkedin.com page. Public X posts and personal sites are fine.
     The searches go through the same Tavily limits as the engine (the run cap and the month).
  3. Everything found is saved in the research table (fact, source link, date), so pressing
     again or writing new ice breakers costs nothing. refresh=True searches again.
Your pasted text (a LinkedIn post you copied) is added when the ice breakers are written.
"""
import re
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import urljoin, urlparse

from . import clean, db, linkedin, profiles
from .sources import SkipSource, site, tavily, web

MAX_SEARCHES = 3
PAGE_KINDS = {"about": "About page", "blog": "Blog", "news": "News page"}
PAGE_PATHS = {"about": ["/about", "/about-us"], "blog": ["/blog"], "news": ["/news", "/press"]}


@dataclass
class Gathered:
    items: list[dict] = field(default_factory=list)   # every saved fact for this person and company
    credits: int = 0           # Tavily credits this press spent
    searched: bool = False     # True if Tavily was asked this time
    read_pages: bool = False   # True if the company pages were read this time
    notes: list[str] = field(default_factory=list)


def may_spend(conn, person_id: int, tavily_on: bool = True, refresh: bool = False) -> int:
    """How many Tavily credits pressing the button can spend (said BEFORE it runs)."""
    from . import env
    if not tavily_on or not env.key("TAVILY_API_KEY") or not profiles.source_on(profiles.active(), "tavily"):
        return 0
    row = conn.execute("SELECT researched_on FROM people WHERE id = ?", (person_id,)).fetchone()
    return MAX_SEARCHES if refresh or not (row and row["researched_on"]) else 0


def saved(conn, person_id: int) -> list[dict]:
    """Everything saved for this person, and for their company, newest first."""
    return [dict(r) for r in conn.execute(
        "SELECT r.* FROM research r JOIN people p ON p.id = ? WHERE r.person_id = p.id "
        "OR (r.person_id IS NULL AND r.company_id = p.company_id) "
        "ORDER BY COALESCE(r.info_date, r.found_on) DESC, r.id", (person_id,))]


def _add(conn, company_id, person_id, kind, title, detail, url, info_date, source, today) -> None:
    exists = conn.execute("SELECT 1 FROM research WHERE company_id = ? AND COALESCE(person_id, 0) = ? AND url = ? "
                          "AND title = ?", (company_id, person_id or 0, url, title)).fetchone()
    if not exists:
        conn.execute("INSERT INTO research (company_id, person_id, kind, title, detail, url, info_date, source, "
                     "found_on) VALUES (?,?,?,?,?,?,?,?,?)",
                     (company_id, person_id, kind, title[:300], (detail or "")[:600], url, info_date, source, today))


# ---- 1. The company's own pages (free) ---------------------------------------------------------

def _excerpt(page_html: str) -> str:
    """The page's description and its first few real sentences."""
    lines = [re.sub(r"\s+", " ", l).strip() for l in site.text_of(page_html).split("\n")]
    body = [l for l in lines if len(l) > 60][:3]
    return " ".join([site.description(page_html)] + body).strip()[:600]


def _posts(page_html: str, page_url: str) -> list[tuple[str, str, str]]:
    """Blog or news posts linked from a page, with the date their link holds: (title, url, date)."""
    out = []
    for href, label in re.findall(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', page_html or "", re.S | re.I):
        label = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", label)).strip()
        url = urljoin(page_url, href)
        when = clean.date_from_url(url)
        if when and len(when) == 10 and len(label) >= 20 and url not in [o[1] for o in out]:
            out.append((label[:200], url, when))
    return out[:5]


def read_company_pages(conn, http, company: dict, today: str) -> int:
    """Read the company's About, Blog and News pages once and save what they say."""
    if not company["website"]:
        return 0
    home = company["website"] if company["website"].startswith("http") else f"https://{company['website']}"
    try:
        r = web.get(http, home)
    except Exception:
        return 0
    if not r.ok:
        return 0
    links = site.subpages(r.text, r.url)
    links["news"] = links.get("news") or next((u for u in re.findall(r'href=["\']([^"\']+)', r.text)
                                              if re.search(r"/(news|press)(/|$)", urlparse(urljoin(r.url, u)).path)), None)
    added = 0
    for kind, label in PAGE_KINDS.items():
        urls = [urljoin(r.url, links[kind])] if links.get(kind) else [urljoin(r.url, p) for p in PAGE_PATHS[kind]]
        for url in urls:
            try:
                page = web.get(http, url)
            except Exception:
                continue
            if not page.ok or urlparse(page.url).path in ("", "/"):
                continue   # a missing page that sends us back home
            text = _excerpt(page.text)
            if text:
                _add(conn, company["id"], None, "page", f"{company['name']}: {label}", text, page.url,
                     clean.date_from_html(page.text), "company_pages", today)
                added += 1
            for title, post_url, when in _posts(page.text, page.url):
                _add(conn, company["id"], None, "article", title, "", post_url, when, "company_pages", today)
                added += 1
            break
    conn.commit()
    return added


# ---- 2. Tavily: posts, podcasts, interviews, talks ---------------------------------------------

def queries(name: str, company: str) -> list[str]:
    return [f'"{name}" "{company}" podcast OR interview OR episode OR webinar OR talk OR keynote',
            f'"{name}" "{company}" site:linkedin.com/posts OR site:linkedin.com/pulse OR site:x.com OR site:twitter.com',
            f'"{name}" {company} blog OR newsletter OR substack OR article OR wrote']


def kind_of(text: str, url: str) -> str:
    if web.is_linkedin(url) or re.search(r"(^|\.)(x|twitter)\.com$", urlparse(url).hostname or ""):
        return "post"
    for kind, pattern in (("podcast", r"podcast|episode"), ("interview", r"interview|q&a|in conversation"),
                          ("talk", r"keynote|webinar|talk|panel|conference|summit")):
        if re.search(pattern, text, re.I):
            return kind
    return "article"


def parse_results(results: list[dict], name: str) -> list[dict]:
    """Results that really are about this person (their full name, or first + last name, appears)."""
    first, last = name.split()[0].lower(), name.split()[-1].lower()
    out = []
    for r in results:
        title, url = (r.get("title") or "").strip(), r.get("url") or ""
        text = f"{title} {r.get('content', '')}"
        low = text.lower()
        if not title or not (name.lower() in low or (first in low and last in low)):
            continue
        kind = kind_of(text, url)
        if web.is_linkedin(url):   # we read the snippet text; we never keep the linkedin.com link
            url, label = linkedin.snippet_link(title), "linkedin_snippet"
        else:
            label = "tavily"
        out.append({"kind": kind, "title": title, "detail": (r.get("content") or "")[:600], "url": url,
                    "info_date": tavily.result_date(r), "source": label})
    return out


def search_person(conn, http, person: dict, company: dict, today: str) -> int:
    """Up to 3 Tavily searches. Returns the credits spent. Stops at the run cap or the month's limit."""
    from .engine import limits
    lim = limits()
    lim = {**lim, "run_left": min(MAX_SEARCHES, lim["tavily_per_run"]),
           "used_before": db.searches_used(conn, "tavily")}
    for q in queries(person["name"], company["name"]):
        try:
            results = tavily.search(http, conn, q, lim, max_results=6)
        except SkipSource:   # no key, this press's cap, or the month's limit
            break
        for item in parse_results(results, person["name"]):
            _add(conn, company["id"], person["id"], item["kind"], item["title"], item["detail"], item["url"],
                 item["info_date"], item["source"], today)
    conn.commit()
    return db.searches_used(conn, "tavily") - lim["used_before"]


# ---- The whole gathering ------------------------------------------------------------------------

def gather(conn, person_id: int, http=None, tavily_on: bool = True, refresh: bool = False,
           today: str | None = None) -> Gathered:
    """Gather (or reuse) the public information for one person. Saved facts are reused; Tavily
    is only asked the first time, or again with refresh=True."""
    today = today or date.today().isoformat()
    http = http or web.session()
    person = dict(conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone())
    company = dict(conn.execute("SELECT * FROM companies WHERE id = ?", (person["company_id"],)).fetchone())
    out = Gathered()
    has_pages = conn.execute("SELECT 1 FROM research WHERE company_id = ? AND person_id IS NULL "
                             "AND source = 'company_pages'", (company["id"],)).fetchone()
    if refresh:
        conn.execute("DELETE FROM research WHERE person_id = ? AND source IN ('tavily', 'linkedin_snippet')", (person_id,))
        conn.execute("DELETE FROM research WHERE company_id = ? AND person_id IS NULL AND source = 'company_pages'",
                     (company["id"],))
        has_pages = None
    if not has_pages:
        read_company_pages(conn, http, company, today)
        out.read_pages = True
    if may_spend(conn, person_id, tavily_on, refresh):
        out.searched = True
        out.credits = search_person(conn, http, person, company, today)
        conn.execute("UPDATE people SET researched_on = ? WHERE id = ?", (today, person_id))
        conn.commit()
    elif not tavily_on:
        out.notes.append("Tavily searches skipped (No Tavily credits).")
    out.items = saved(conn, person_id)
    return out
