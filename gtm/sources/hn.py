"""Hacker News "Ask HN: Who is hiring?": the monthly thread where companies post job ads.
Read through the free HN search API (hn.algolia.com). Each top-level comment is one company;
its first line is usually "Company | Role | Location | ...". The comment date is the signal date.
"""
import html
import re

from . import Lead, Signal, web

SEARCH_URL = "https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring&hitsPerPage=10"
ITEM_URL = "https://hn.algolia.com/api/v1/items/{id}"
COMMENT_URL = "https://news.ycombinator.com/item?id={id}"
JOB_HOSTS = ("greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "ycombinator.com", "news.ycombinator",
             "notion.site", "docs.google", "forms.gle", "linkedin.com", "wellfound.com", "github.com")


def latest_thread_id(search_json: dict) -> str | None:
    for hit in search_json.get("hits", []):
        if (hit.get("title") or "").lower().startswith("ask hn: who is hiring"):
            return hit["objectID"]
    return None


def _plain(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", text or "")).strip()


def parse_comment(c: dict) -> Lead | None:
    raw = c.get("text") or ""
    first = _plain(raw.split("<p>")[0])
    parts = [p.strip() for p in first.split("|") if p.strip()]
    if len(parts) < 2 or len(parts[0]) > 60:
        return None
    name = re.sub(r"\s*\(.*?\)\s*", " ", parts[0]).strip()   # "Shepherd (Series B)" -> "Shepherd"
    links = [html.unescape(u) for u in re.findall(r'href="([^"]+)"', raw)]
    website = next((u for u in links if not any(h in u for h in JOB_HOSTS)), "")
    roles = [p for p in parts[1:] if not re.search(r"remote|onsite|hybrid|full[- ]time|part[- ]time|contract|"
                                                   r"\$|€|£|visa|equity", p, re.I)]
    url = COMMENT_URL.format(id=c["id"])
    lead = Lead(name=name, source="hn_hiring", source_url=url, website=website,
                country=" | ".join(parts[1:]),          # locations are somewhere in the first line
                what_they_do=_plain(raw)[:600])
    funding = re.search(r"\((pre-seed|seed|series [a-z])\)", parts[0], re.I)
    if funding:
        lead.funding_status, lead.last_funding = "funded", funding.group(1).title()
    lead.signals.append(Signal("hiring", f"Hiring: {', '.join(roles) or 'see post'}"[:200], url,
                               (c.get("created_at") or "")[:10], detail=first[:300], confidence="medium"))
    return lead


def parse_thread(item_json: dict) -> list[Lead]:
    return [lead for c in item_json.get("children", []) if (lead := parse_comment(c))]


def fetch(http) -> list[Lead]:
    r = web.get(http, SEARCH_URL)
    r.raise_for_status()
    thread = latest_thread_id(r.json())
    if not thread:
        return []
    r = web.get(http, ITEM_URL.format(id=thread), timeout=60)
    r.raise_for_status()
    return parse_thread(r.json())


def matches_hiring_keywords(lead: Lead, keywords: list[str]) -> bool:
    """Only job ads for the roles in your profile count as a hiring signal."""
    text = f"{lead.signals[0].detail} {lead.what_they_do}".lower() if lead.signals else ""
    return any(k.lower() in text for k in keywords)
