"""A company's own website: home, About, Team, Careers and Blog pages (at most 5 pages).

What we read, all with plain rules:
  - what they do       the page's meta description
  - founded year       "founded in 2019", "since 2019", "est. 2019"
  - team size          "team of 12", "12 employees", "12-person team"
  - tech stack         tools whose scripts are on the page (HubSpot, Salesforce, Intercom...)
  - job boards         Greenhouse / Lever / Ashby links on the careers page
  - people             names with a title next to them (team pages, structured data)
  - blog signals       posts with a real date (in the link or the page) about a launch,
                       new service, partner badge or client win
Never used for linkedin.com (web.get refuses it).
"""
import html
import json
import re
from urllib.parse import urljoin, urlparse

from . import Person, Signal, web
from .. import clean, match

PAGE_WORDS = {"about": r"about|company$|who-we-are|our-story|story", "team": r"team|people|leadership|founders",
              "careers": r"careers|jobs|join|hiring", "blog": r"blog|news|insights|press"}
COMMON_PATHS = {"about": "/about", "team": "/team", "careers": "/careers", "blog": "/blog"}
TECH = {"HubSpot": r"js\.hs-scripts\.com|hs-analytics|hubspot", "Salesforce": r"salesforce|pardot",
        "Marketo": r"marketo|munchkin", "Intercom": r"intercom", "Segment": r"cdn\.segment",
        "Webflow": r"webflow", "WordPress": r"wp-content", "Shopify": r"cdn\.shopify",
        "Clay": r"clay\.com", "Apollo": r"apollo\.io", "Drift": r"drift\.com", "Stripe": r"js\.stripe\.com",
        # Common on small and local business sites (online booking, shops, chat, email):
        "Calendly": r"assets\.calendly\.com", "WooCommerce": r"woocommerce", "Squarespace": r"static1?\.squarespace",
        "Wix": r"wixstatic\.com|parastorage\.com", "Klaviyo": r"klaviyo", "Mailchimp": r"chimpstatic|list-manage\.com",
        "Zendesk": r"zdassets\.com", "Tidio": r"tidio", "Google Tag Manager": r"googletagmanager\.com"}
NAME = r"[A-Z][a-zà-ÿ'’-]+(?: [A-Z][a-zà-ÿ'’-]+){1,2}"


def text_of(page_html: str) -> str:
    t = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", page_html or "", flags=re.S | re.I)
    t = re.sub(r"<(br|/p|/div|/h\d|/li|/span|/a)[^>]*>", "\n", t, flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", " ", t))


def description(page_html: str) -> str:
    m = re.search(r'<meta[^>]+(?:name|property)=["\'](?:og:)?description["\'][^>]+content=["\']([^"\']+)', page_html or "", re.I)
    return html.unescape(m.group(1)).strip() if m else ""


def founded_year(text: str) -> int | None:
    m = re.search(r"\b(?:founded|established|est\.|since)\s+(?:in\s+)?((?:19|20)\d{2})\b", text, re.I)
    return int(m.group(1)) if m else None


def team_size(text: str) -> str:
    m = re.search(r"\bteam of (\d{1,4})\b|\b(\d{1,4})\s*(?:\+\s*)?(?:employees|people strong|-person team|person team)\b",
                  text, re.I)
    return (m.group(1) or m.group(2)) if m else ""


def tech_stack(page_html: str) -> list[str]:
    return [tool for tool, pattern in TECH.items() if re.search(pattern, page_html or "", re.I)]


def _own_title(title: str, company: str) -> bool:
    """False for a title that names another company ("Head of Growth at Browserbase",
    "Head of Sales, Superhuman"): that is a client quote, not someone who works here."""
    if company and company.lower() in title.lower():
        return True
    return not re.search(r"\bat\b|@|,|\||\bfor\b", title)


def people(page_html: str, page_url: str, company: str = "") -> list[Person]:
    """Names with a job title next to them: from structured data (schema.org Person), or a
    line with a name followed by a line (or ', ' / ' - ') with a title.
    Titles that name another company are left out (testimonials)."""
    found = []
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page_html or "", re.S):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for item in data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []:
            if isinstance(item, dict) and item.get("@type") == "Person" and item.get("name") and item.get("jobTitle"):
                found.append(Person(item["name"].strip(), str(item["jobTitle"]).strip(), page_url))
    lines = [re.sub(r"\s+", " ", l).strip() for l in text_of(page_html).split("\n")]
    lines = [l for l in lines if l]
    for i, line in enumerate(lines):
        m = re.fullmatch(rf"({NAME})\s*(?:[,–—|-]\s*(.{{3,80}}))?", line)
        if not m:
            continue
        name, title = m.group(1), m.group(2) or (lines[i + 1] if i + 1 < len(lines) else "")
        # "Nadia Okafor Co-founder & CEO" splits at the hyphen: the "Co" belongs to the title.
        if name.endswith(" Co") and m.group(2) and m.group(2).lower().startswith("founder"):
            name, title = name[:-3], "Co-" + m.group(2)
        # The title must hold a seniority word (as a whole word: "Leaders" is not "lead").
        if 3 <= len(title) <= 80 and match.seniority_of(title):
            found.append(Person(name, title, page_url))
    unique = {}
    for p in (p for p in found if _own_title(p.title, company)):
        unique.setdefault(p.name.lower(), p)
    return list(unique.values())


def blog_signals(page_html: str, page_url: str) -> list[Signal]:
    """Blog or news links whose link text says launch / new service / partner / client win,
    and whose link holds a real date (e.g. /2026/12/08/...)."""
    out = []
    for href, label in re.findall(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', page_html or "", re.S | re.I):
        label = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", label))).strip()
        url = urljoin(page_url, href)
        when = clean.date_from_url(url)
        if not when or len(label) < 12:
            continue
        if re.search(r"case study|client|wins?|selected by|partners? with", label, re.I):
            kind = "client_win"
        elif re.search(r"launch|introduc|new service|now offer|partner|badge|certified|expand", label, re.I):
            kind = "new_service"
        else:
            continue
        out.append(Signal(kind, label[:200], url, when, confidence="medium"))
    return out


def subpages(home_html: str, home_url: str) -> dict[str, str]:
    """Links on the home page to its About / Team / Careers / Blog pages (same site only)."""
    host = urlparse(home_url).hostname
    pages = {}
    for href in re.findall(r'<a[^>]+href=["\']([^"\'#]+)', home_html or "", re.I):
        url = urljoin(home_url, href)
        if urlparse(url).hostname != host:
            continue
        path = urlparse(url).path.lower()
        for kind, pattern in PAGE_WORDS.items():
            if kind not in pages and re.search(rf"/(?:{pattern})", path):
                pages[kind] = url
    return pages


def read(http, website: str, company: str = "", max_pages: int = 5) -> dict:
    """Read a company's site. Returns what was found (empty values when nothing was)."""
    from . import ats
    home = website if website.startswith("http") else f"https://{website}"
    found = {"description": "", "founded_year": None, "headcount": "", "tech_stack": [], "people": [],
             "signals": [], "boards": [], "pages": []}
    try:
        r = web.get(http, home)
    except Exception:
        return found
    if not r.ok:
        return found
    # Linked pages first; for missing ones try the usual address (/about, /team...).
    pages = {"home": r.url, **{k: urljoin(r.url, v) for k, v in COMMON_PATHS.items()},
             **subpages(r.text, r.url)}
    htmls = {"home": r.text}
    for kind, url in list(pages.items())[1:max_pages]:
        try:
            sub = web.get(http, url)
            if sub.ok:
                htmls[kind] = sub.text
        except Exception:
            continue
    for kind, page_html in htmls.items():
        text = text_of(page_html)
        found["pages"].append(pages[kind])
        found["description"] = found["description"] or description(page_html)
        found["founded_year"] = found["founded_year"] or founded_year(text)
        found["headcount"] = found["headcount"] or team_size(text)
        found["tech_stack"] += [t for t in tech_stack(page_html) if t not in found["tech_stack"]]
        found["boards"] += [b for b in ats.boards_in(page_html) if b not in found["boards"]]
        if kind in ("about", "team"):   # not the home page: names there are mostly client quotes
            found["people"] += people(page_html, pages[kind], company)
        if kind in ("home", "blog"):
            found["signals"] += blog_signals(page_html, pages[kind])
    return found
