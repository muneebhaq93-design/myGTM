"""Agency partner directories of outbound tools: free lists of agencies, read lightly.

  smartlead_partners   smartlead.ai/certified-partners   cards name the FOUNDER and title
                                                         ("Alexander Example - Founder, AcmeGrowth")
  instantly_experts    instantly.ai/experts              experts (agencies or solo consultants)
  apollo_partners      apollo.io/certified-partners      certified agency partners

Polite reading:
  - a directory's list pages are read at most once a week (cached in directory_cache), following
    its "next page" links until a page shows no new partners (at most MAX_PAGES)
  - a partner's own directory page is read only when the engine looks closely at that agency
    (at most enrich_per_run per run), and is also cached for a week
  - at least DELAY_SECONDS between two requests to the same directory
The partner page gives the agency's WEBSITE (the link that is not the directory's own, a social
site or a booking tool); its country comes from that page when it says one, else from the
agency's own website (site.location), as for any lead.
"""
import html
import json
import re
import time
from datetime import date, timedelta
from urllib.parse import urljoin, urlparse

from . import Lead, Person, web

DIRECTORIES = {
    # The page shows 15 cards and loads the rest by script while you scroll, so every partner page
    # is taken from the site's sitemap (one request) and read once a week for its name and title.
    "smartlead_partners": {"list": "https://www.smartlead.ai/certified-partners", "label": "Smartlead certified partner",
                           "sitemap": "https://www.smartlead.ai/sitemap.xml",
                           "sitemap_pages": r"https://www\.smartlead\.ai/partner/[a-z0-9-]+"},
    "instantly_experts": {"list": "https://instantly.ai/experts", "label": "Instantly expert"},
    # The list comes back in a different order on every visit (and says how many there are), so it
    # is read up to `passes` times, until that total is reached or a pass finds nobody new.
    "apollo_partners": {"list": "https://www.apollo.io/certified-partners", "label": "Apollo certified partner",
                        "passes": 4},
}
MAX_PAGES = 15
CACHE_DAYS = 7
DELAY_SECONDS = 1.0
# Links on a partner page that are never the agency's own website.
NOT_THEIR_SITE = ["smartlead.ai", "instantly.ai", "apollo.io", "partnerpage.io", "webflow", "website-files", "linkedin",
                  "lnkd.in", "twitter.com", "x.com", "facebook.com", "instagram.com", "youtube.com", "tiktok.com",
                  "calendly.com", "cal.com", "hubspot.com/meetings", "apple.com", "google.", "googleapis", "gstatic",
                  "cloudflare", "jsdelivr", "jquery", "unpkg", "typeform", "gravatar", "wistia", "vimeo", "loom.com",
                  "send.io", "w3.org", "schema.org", "cookiebot", "onetrust", "five2one.com.au"]
_last_request: dict[str, float] = {}


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment or ""))).strip(" ‎")


def _polite_get(http, url: str):
    """A directory request: never one its robots.txt disallows, at most one a second per site."""
    from . import access
    if not access.robots_allows(http, url):
        raise PermissionError(f"robots.txt does not allow {url}")
    host = urlparse(url).hostname or ""
    wait = DELAY_SECONDS - (time.monotonic() - _last_request.get(host, -1e9))
    if wait > 0:
        time.sleep(wait)
    _last_request[host] = time.monotonic()
    return web.get(http, url, allow_redirects=True)


def _cached(conn, key: str, days: int = CACHE_DAYS):
    row = conn.execute("SELECT fetched_on, data FROM directory_cache WHERE key = ?", (key,)).fetchone()
    if row and row[0] >= (date.today() - timedelta(days=days)).isoformat():
        return json.loads(row[1])
    return None


def _store(conn, key: str, data) -> None:
    conn.execute("INSERT OR REPLACE INTO directory_cache (key, fetched_on, data) VALUES (?, ?, ?)",
                 (key, date.today().isoformat(), json.dumps(data)))
    conn.commit()


# ---- List pages: one card per partner -----------------------------------------------------------

def parse_smartlead(page: str, base: str) -> list[dict]:
    """<a href="/partner/x"><div fs-cmsfilter-field="name">Person</div></a><p>Founder, Company</p>"""
    out = []
    for href, name, line in re.findall(r'href="(/partner/[^"]+)"[^>]*>\s*<div[^>]*fs-cmsfilter-field="name"[^>]*>(.*?)</div>'
                                       r'\s*</a>\s*<p[^>]*>(.*?)</p>', page, re.S):
        person, line = _text(name), _text(line)
        title, _, company = line.rpartition(",") if "," in line else (line, "", "")
        out.append({"url": urljoin(base, href), "name": company.strip() or person, "person": person,
                    "title": title.strip(), "about": line})
    return out


def parse_instantly(page: str, base: str) -> list[dict]:
    """<h4 fs-list-field="name">Name</h4> ... <p fs-list-field="title">what they do</p> ... href="/experts/x" """
    out = []
    for m in re.finditer(r'<h4[^>]*fs-list-field="name"[^>]*>(.*?)</h4>', page, re.S):
        rest = page[m.end():]
        link = re.search(r'href="(/experts/[^"/?#]+)"', rest)
        if not link:
            continue
        about = re.search(r'<p[^>]*fs-list-field="title"[^>]*>(.*?)</p>', rest[:link.start()], re.S)
        out.append({"url": urljoin(base, link.group(1)), "name": _text(m.group(1)), "about": _text(about.group(1) if about else "")})
    return out


def parse_apollo(page: str, base: str) -> list[dict]:
    """<a href="/certified-partners/partner/x" data-test-entry-card> ... data-test-title>Name ... data-test-body>..."""
    out = []
    for href, body in re.findall(r'<a href="(/certified-partners/partner/[^"]+)"[^>]*data-test-entry-card[^>]*>(.*?)</a>',
                                 page, re.S):
        name = re.search(r"data-test-title[^>]*>(.*?)</", body, re.S)
        about = re.search(r"data-test-body[^>]*>(.*?)</(?:div|p)>", body, re.S)
        if name and _text(name.group(1)):
            out.append({"url": urljoin(base, href), "name": _text(name.group(1)), "about": _text(about.group(1) if about else "")[:500]})
    return out


PARSERS = {"smartlead_partners": parse_smartlead, "instantly_experts": parse_instantly, "apollo_partners": parse_apollo}


def parse_smartlead_partner(page: str, url: str) -> dict:
    """A Smartlead partner page: <h1>Person</h1> then "Founder, Company", and a "Visit Website" link."""
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", page or "", re.S)
    if not h1:
        return {}
    person = _text(h1.group(1))
    after = re.search(r"<(?:p|div)[^>]*>([^<]{3,120})</(?:p|div)>", page[h1.end():h1.end() + 3000])
    line = _text(after.group(1)) if after else ""
    title, _, company = line.rpartition(",") if "," in line else (line, "", "")
    visit = re.search(r'<a[^>]+href="(https?://[^"]+)"[^>]*>\s*(?:<[^>]+>\s*)*Visit Website', page, re.I)
    website = visit.group(1) if visit and not any(d in visit.group(1) for d in NOT_THEIR_SITE) else \
        parse_partner_page(page)["website"]
    return {"url": url, "name": company.strip() or person, "person": person, "title": title.strip(), "about": line,
            "website": website}


def _total(page: str) -> int:
    """The number of partners a list page says it has ("48 partners"), or 0."""
    m = re.search(r"(\d+)\s+(?:partners|results|agencies)\b", _text(re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", page, flags=re.S)))
    return int(m.group(1)) if m else 0


def next_page(page: str, url: str) -> str:
    """The list's next page ('?page=2', '?6053ed9d_page=2'), or ''."""
    now = int((re.search(r"page=(\d+)", url) or [None, 1])[1])
    for href in re.findall(r"""href=["']([^"']*[?&][\w-]*page=(\d+)[^"']*)["']""", page):
        if int(href[1]) == now + 1:
            return urljoin(url, html.unescape(href[0]))
    return ""


def partners(conn, http, source: str) -> list[dict]:
    """Every partner card in one directory (from the weekly cache when it is fresh)."""
    key = f"list:{source}"
    cached = _cached(conn, key)
    if cached is not None:
        return cached
    d = DIRECTORIES[source]
    cards, seen, total = [], set(), 0
    for _ in range(d.get("passes", 1)):
        url, found_new = d["list"], False
        for _ in range(MAX_PAGES):
            r = _polite_get(http, url)
            if not r.ok:
                break
            total = total or _total(r.text)
            page_cards = PARSERS[source](r.text, r.url)
            new = [c for c in page_cards if c["url"] not in seen]
            seen.update(c["url"] for c in new)
            cards += new
            found_new = found_new or bool(new)
            url = next_page(r.text, r.url)
            if not url or not page_cards:
                break
        # Read again only for a list that says how many it has and has not shown them all yet.
        if not found_new or not total or len(cards) >= total:
            break
    # Partners the list page does not show (loaded by script): every partner page in the sitemap.
    if d.get("sitemap"):
        try:
            sm = _polite_get(http, d["sitemap"])
            for url in dict.fromkeys(re.findall(d["sitemap_pages"], sm.text if sm.ok else "")):
                if url not in seen:
                    seen.add(url)
                    card = _partner_card(conn, http, url)
                    if card.get("name"):
                        cards.append(card)
        except Exception:
            pass   # the sitemap is a bonus: the cards on the list page still count
    _store(conn, key, cards)
    return cards


def _partner_card(conn, http, url: str) -> dict:
    """A Smartlead partner page read as a card (cached for a week, like any partner page)."""
    key = f"card:{url}"
    cached = _cached(conn, key)
    if cached is not None:
        return cached
    try:
        r = _polite_get(http, url)
        card = parse_smartlead_partner(r.text, url) if r.ok else {}
    except Exception:
        return {}
    _store(conn, key, card)
    if card.get("website"):   # the engine needs no second read of this page for the website
        _store(conn, f"page:{url}", {"website": card["website"], "location": ""})
    return card


def leads(conn, http, source: str) -> list[Lead]:
    """The directory's partners as leads. Smartlead cards name the founder: they come as people
    (their title and the card as the source)."""
    label = DIRECTORIES[source]["label"]
    out = []
    for c in partners(conn, http, source):
        people = [Person(c["person"], c["title"], c["url"])] if c.get("person") and c.get("title") else []
        out.append(Lead(name=c["name"], source=source, source_url=c["url"],
                        what_they_do=f"{label}. {c.get('about') or ''}".strip()[:600], people=people,
                        extra={"directory_page": c["url"]}))
    return out


# ---- A partner's own page: their website (and a country, if it says one) -----------------------

def parse_partner_page(page: str) -> dict:
    """{"website": "https://acme.example", "location": "..."}: the most linked outside site that is
    not the directory's, a social site or a booking tool; a "Country:" / "Location:" / "Based in"
    line when the page has one."""
    hosts: dict[str, int] = {}
    for href in re.findall(r'href="(https?://[^"]+)"', page or ""):
        host = (urlparse(href).hostname or "").lower().removeprefix("www.")
        if host and not any(d in host or d in href for d in NOT_THEIR_SITE):
            hosts[host] = hosts.get(host, 0) + 1
    website = f"https://{max(hosts, key=hosts.get)}" if hosts else ""
    text = _text(re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", page or "", flags=re.S))
    m = re.search(r"\b(?:Country|Location|Headquarters|HQ|Based in)\s*:?\s+([A-Z][A-Za-z .,'-]{2,40}?)(?=\s+[A-Z][a-z]+\s|\s*$|\s+\|)", text)
    location = m.group(1).strip() if m and "world" not in m.group(1).lower() else ""
    return {"website": website, "location": location}


def partner_page(conn, http, url: str) -> dict:
    key = f"page:{url}"
    cached = _cached(conn, key)
    if cached is not None:
        return cached
    try:
        r = _polite_get(http, url)
        found = parse_partner_page(r.text) if r.ok else {"website": "", "location": ""}
    except Exception:
        return {"website": "", "location": ""}
    _store(conn, key, found)
    return found


def fetch_smartlead(http, conn) -> list[Lead]:
    return leads(conn, http, "smartlead_partners")


def fetch_instantly(http, conn) -> list[Lead]:
    return leads(conn, http, "instantly_experts")


def fetch_apollo(http, conn) -> list[Lead]:
    return leads(conn, http, "apollo_partners")
