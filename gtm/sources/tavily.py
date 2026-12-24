"""Tavily web search, free plan (TAVILY_API_KEY in .env). Every search is counted in the
database (usage table) so the engine stops before the free monthly limit.

Used for:
  people(company)   decision makers from LinkedIn SEARCH-RESULT SNIPPETS only. The result
                    titles look like "Jane Doe - Founder - Acme | LinkedIn". We read that
                    text; we never open the linkedin.com page and never store its URL.
  news(company)     dated news, interviews, podcasts, launches, client wins
  find(query)       general discovery, e.g. HubSpot partner pages for an agency type
"""
import re

from . import Person, Signal, SkipSource, web
from .. import db, env
from ..linkedin import search_link

API = "https://api.tavily.com/search"


class OutOfSearches(SkipSource):
    pass


def _key() -> str:
    key = env.key("TAVILY_API_KEY")
    if not key:
        raise SkipSource("Tavily skipped: add a free TAVILY_API_KEY to .env")
    return key


def searches_left(conn, monthly_limit: int, keep_spare: int) -> int:
    return max(0, monthly_limit - keep_spare - db.searches_used(conn, "tavily"))


def search(http, conn, query: str, limits: dict, **options) -> list[dict]:
    """One Tavily search (1 credit). Refuses when the month's free searches are used up."""
    key = _key()
    if searches_left(conn, limits["tavily_monthly"], limits["tavily_keep_spare"]) <= 0:
        raise OutOfSearches("Tavily: this month's free searches are used up (kept a few spare)")
    body = {"api_key": key, "query": query, "max_results": options.pop("max_results", 5), **options}
    r = http.post(API, json=body, timeout=web.TIMEOUT)
    db.use_search(conn, "tavily")
    r.raise_for_status()
    return r.json().get("results", [])


# ---- People from LinkedIn search-result snippets ---------------------------------------

SNIPPET_TITLE = re.compile(r"^(?P<name>[^-|–]{3,60}?)\s+[-–]\s+(?P<title>[^|]{2,120}?)(?:\s+[-–]\s+(?P<company>[^|]+?))?"
                           r"\s*(?:\|\s*LinkedIn.*)?$")


def parse_people(results: list[dict], company: str) -> list[Person]:
    """'Jane Doe - Founder & CEO - Acme | LinkedIn' -> Jane Doe, 'Founder & CEO'.
    Kept only if the company name appears in the snippet. The source we store is a Google
    search link for the person (a LinkedIn URL is only ever stored when you paste it)."""
    people = []
    for r in results:
        if not web.is_linkedin(r.get("url") or ""):
            continue
        m = SNIPPET_TITLE.match((r.get("title") or "").strip())
        if not m:
            continue
        name, title = m.group("name").strip(), m.group("title").strip()
        text = f"{r.get('title', '')} {r.get('content', '')}".lower()
        if company.lower() not in text or len(name.split()) < 2:
            continue
        if title.lower() == company.lower() and m.group("company"):
            title = m.group("company").strip()
        people.append(Person(name, title, search_link(name, company)))
    return people


def people(http, conn, company: str, limits: dict) -> list[Person]:
    results = search(http, conn, f'"{company}" founder OR CEO OR owner OR "managing director" site:linkedin.com/in',
                     limits, max_results=8)
    return parse_people(results, company)


# ---- Dated news ------------------------------------------------------------------------

KINDS = [("client_win", r"case study|client win|wins? (?:a |the )?(?:contract|client|account)|partners? with|selected by"),
         ("new_service", r"launch|introduc|unveil|new service|now offers|partner(?:ship)? program|expands? into"),
         ("founder_posts", r"podcast|interview|episode|keynote|webinar|fireside")]


def kind_of(text: str) -> str:
    for kind, pattern in KINDS:
        if re.search(pattern, text, re.I):
            return kind
    return "news"


def parse_news(results: list[dict], company: str) -> list[Signal]:
    """Search results with a real publish date that mention the company, as signals."""
    out = []
    for r in results:
        when = (r.get("published_date") or "")
        m = re.search(r"\d{4}-\d{2}-\d{2}", when)
        if not m:
            from email.utils import parsedate_to_datetime
            try:
                when = parsedate_to_datetime(when).date().isoformat()
            except (TypeError, ValueError):
                continue   # no real date = no signal
        else:
            when = m.group(0)
        text = f"{r.get('title', '')} {r.get('content', '')}"
        if company.lower() not in text.lower() or web.is_linkedin(r.get("url") or ""):
            continue
        out.append(Signal(kind_of(text), (r.get("title") or "")[:200], r.get("url") or "", when,
                          detail=(r.get("content") or "")[:300], confidence="medium"))
    return out


def news(http, conn, company: str, limits: dict, days: int = 60) -> list[Signal]:
    results = search(http, conn, f'"{company}"', limits, topic="news", days=days, max_results=6)
    return parse_news(results, company)


def find(http, conn, query: str, limits: dict, max_results: int = 10) -> list[dict]:
    return search(http, conn, query, limits, max_results=max_results)
