"""Lists "read by Claude": public directories with no built-in reader (found by Discover sources).

1. May it be read? (may_read, plain code, cached a week). All three must hold:
     - robots.txt allows our reader for that page (no robots.txt = allowed)
     - the page is not behind an anti-bot wall (403 / 429 / 503, a "checking your browser" page,
       a captcha) and is not mostly empty (a page built by script)
     - its terms (a Terms / Legal page linked from it) do not forbid automated access, scraping
       or crawling
   Otherwise it stays a paste source, with the reason. LinkedIn, and sites you must never read
   (DO_NOT_READ), are never read.
2. Reading: the list page and its next pages only (at most MAX_PAGES), one request a second,
   each page cached a week; claude -p (your plan) turns each page's text into companies,
   websites, locations and named people with titles. At most `claude_reads_per_run` Claude
   reads per run (config.yaml, engine:).
3. Nothing Claude invents gets in: a company and a person are kept only if their name is in the
   page's text, and a website only if its address is on the page. Then the normal flow runs
   (filters before spending, country and size reading, people rules, no duplicates).
"""
import json
import re
from urllib.parse import urljoin, urlparse

from . import Lead, Person, web
from . import directories
from .. import claude

MAX_PAGES = 5
MAX_TEXT = 15000            # characters of one page's text sent to Claude
# The may-it-be-read check is shared with every built-in reader (gtm/sources/access.py).
from .access import DO_NOT_READ, NO_BOTS, TERMS_LINK, WALL, may_read, never as _never, words_of  # noqa: E402,F401


# ---- Reading a list with Claude -----------------------------------------------------------------

def build_prompt(page_text: str, list_name: str) -> str:
    return f"""Below is the text of one page of a public list ("{list_name}").
List every company (business, clinic, firm, agency...) the page names. For each: its name exactly
as written, its website if the page shows one, its location if the page shows one, one short line
on what it does if the page says, and any people named with their job titles.
Only what the page itself says: never guess or add anything.
Answer with JSON only:
{{"companies": [{{"name": "...", "website": "", "location": "", "about": "",
"people": [{{"name": "...", "title": "..."}}]}}]}}

PAGE TEXT:
{page_text[:MAX_TEXT]}"""


def parse_reply(reply: str, page_text: str, page_html: str, page_url: str) -> list[dict]:
    """Claude's answer -> companies, keeping only what the page really says (names in its text,
    websites in its links or text)."""
    block = claude.json_block(reply)
    try:
        items = (json.loads(block) if block else {}).get("companies") or []
    except ValueError:
        return []
    text, html_low = page_text.lower(), (page_html or "").lower()
    out = []
    for c in items:
        name = str(c.get("name") or "").strip()
        if not name or name.lower() not in text:
            continue                                   # not on the page: Claude made it up
        site = str(c.get("website") or "").strip()
        host = (urlparse(site if "://" in site else f"https://{site}").hostname or "").lower().removeprefix("www.")
        if not host or host not in html_low + text or _never(site):
            site = ""
        from . import site   # the same title rule as for company websites: a short title, never a sentence
        people = [{"name": str(p.get("name") or "").strip(), "title": site.short_title(str(p.get("title") or ""))}
                  for p in c.get("people") or [] if str(p.get("name") or "").strip().lower() in text]
        out.append({"name": name[:120], "website": f"https://{host}" if site else "",
                    "location": str(c.get("location") or "")[:80], "about": str(c.get("about") or "")[:300],
                    "people": [p for p in people if p["title"]], "page": page_url})
    return out


def read_list(conn, http, source: dict, reads_left: list[int]) -> list[dict]:
    """Every company on one list (its pages, from the weekly cache when fresh). reads_left is a
    one-item counter of Claude reads this run may still make."""
    out, url = [], source["url"]
    for _ in range(MAX_PAGES):
        key = f"claude:{url}"
        cached = directories._cached(conn, key)
        if cached is None:
            if reads_left[0] <= 0:
                break                                  # the run's Claude reads are used up
            r = directories._polite_get(http, url)
            if not r.ok:
                break
            text = directories._text(re.sub(r"<(script|style|nav|footer)[^>]*>.*?</\1>", " ", r.text, flags=re.S | re.I))
            reads_left[0] -= 1
            cached = {"companies": parse_reply(claude.ask(build_prompt(text, source["name"])), text, r.text, r.url),
                      "next": directories.next_page(r.text, r.url)}
            directories._store(conn, key, cached)
        out += cached["companies"]
        url = cached.get("next") or ""
        if not url or _never(url):
            break
    return out


def fetch(conn, http, profile: dict, limit: int) -> list[Lead]:
    """Leads from this profile's lists read by Claude (profile["claude_sources"]), at most
    `limit` Claude reads this run. A list Claude cannot read now (no plan left) is skipped."""
    reads_left, leads = [limit], []
    for source in profile.get("claude_sources") or []:
        try:
            found = read_list(conn, http, source, reads_left)
        except claude.ClaudeUnavailable:
            break
        for c in found:
            leads.append(Lead(name=c["name"], source="claude_read", source_url=c["page"], website=c["website"],
                              country=c["location"], what_they_do=c["about"],
                              people=[Person(p["name"], p["title"], c["page"]) for p in c["people"]],
                              extra={"list_name": source["name"]}))
    return leads
