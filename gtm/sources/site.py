"""A company's own website: home, About, Team, Careers and Blog pages (at most 5 pages).

What we read, all with plain rules:
  - what they do       the page's meta description
  - founded year       "founded in 2019", "since 2019", "est. 2019"
  - team size          "team of 12", "12 employees", "12-person team"
  - tech stack         tools whose scripts are on the page (HubSpot, Salesforce, Intercom...)
  - job boards         Greenhouse / Lever / Ashby links on the careers page
  - people             names with a title next to them (team pages, structured data)
  - location           where they are: a schema.org address, a US address ("Boston, MA 02110"),
                       or "based in / headquartered in ..." (so a lead with no country gets one)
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
              "careers": r"careers|jobs|join|hiring", "blog": r"blog|news|insights|press",
              "contact": r"contact|get-in-touch|locations?$|offices?$"}
COMMON_PATHS = {"about": "/about", "team": "/team", "careers": "/careers", "blog": "/blog", "contact": "/contact"}
# Country calling codes, for a phone number on the contact page or in the footer ("+353 1 ...").
PHONE_CODES = {"1": "US or Canada", "44": "UK", "353": "Ireland", "31": "Netherlands", "46": "Sweden", "47": "Norway",
               "45": "Denmark", "358": "Finland", "354": "Iceland", "971": "UAE", "49": "Germany", "33": "France",
               "34": "Spain", "39": "Italy", "48": "Poland", "351": "Portugal", "32": "Belgium", "41": "Switzerland",
               "43": "Austria", "61": "Australia", "64": "New Zealand", "91": "India", "65": "Singapore",
               "63": "Philippines", "55": "Brazil", "52": "Mexico", "27": "South Africa", "359": "Bulgaria",
               "370": "Lithuania", "371": "Latvia", "372": "Estonia", "380": "Ukraine", "40": "Romania", "92": "Pakistan",
               "234": "Nigeria", "20": "Egypt", "966": "Saudi Arabia", "974": "Qatar", "90": "Turkey", "420": "Czechia",
               "36": "Hungary", "30": "Greece", "352": "Luxembourg", "972": "Israel", "81": "Japan", "86": "China"}
TECH = {"HubSpot": r"js\.hs-scripts\.com|hs-analytics|hubspot", "Salesforce": r"salesforce|pardot",
        "Marketo": r"marketo|munchkin", "Intercom": r"intercom", "Segment": r"cdn\.segment",
        "Webflow": r"webflow", "WordPress": r"wp-content", "Shopify": r"cdn\.shopify",
        "Clay": r"clay\.com", "Apollo": r"apollo\.io", "Drift": r"drift\.com", "Stripe": r"js\.stripe\.com",
        # Common on small and local business sites (online booking, shops, chat, email):
        "Calendly": r"assets\.calendly\.com", "WooCommerce": r"woocommerce", "Squarespace": r"static1?\.squarespace",
        "Wix": r"wixstatic\.com|parastorage\.com", "Klaviyo": r"klaviyo", "Mailchimp": r"chimpstatic|list-manage\.com",
        "Zendesk": r"zdassets\.com", "Tidio": r"tidio", "Google Tag Manager": r"googletagmanager\.com"}
# A name: 2-3 capitalised words. A capital inside a word is fine (McKenzie, McKenzie, O'Neill);
# a word in capitals only (CEO) is not a name word.
_NAME_WORD = r"[A-Z][a-zà-ÿ'’-]*(?:[A-Z][a-zà-ÿ'’-]+)*"
NAME = rf"(?=[A-Z][a-zà-ÿ'’-])" + _NAME_WORD + rf"(?: {_NAME_WORD}){{1,2}}"
# Words that make a "name" a job title instead ("Chief Executive Officer", "Head Of Growth").
TITLE_ONLY_WORDS = {"chief", "officer", "executive", "director", "manager", "head", "president", "partner",
                    "founder", "co-founder", "lead", "vice", "senior", "principal", "our", "team", "meet"}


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


# A whole number, with thousands separators allowed ("10,000", "1.200"), never a piece of one.
_COUNT = r"(?<![\d.,])(\d{1,3}(?:[,.]\d{3})+|\d{1,6})(?![\d.,]\d)"


def team_size(text: str) -> str:
    """'A team of 14' -> '14'; '10,000 employees' -> '10000' (never '000'); 0 people -> ''."""
    m = re.search(rf"\bteam of {_COUNT}|{_COUNT}\s*(?:\+\s*)?(?:employees|people strong|-person team|person team)\b",
                  text, re.I)
    if not m:
        return ""
    n = re.sub(r"[,.]", "", m.group(1) or m.group(2))
    return str(int(n)) if int(n) > 0 else ""


def tech_stack(page_html: str) -> list[str]:
    return [tool for tool, pattern in TECH.items() if re.search(pattern, page_html or "", re.I)]


def _own_title(title: str, company: str) -> bool:
    """False for a title that names another company ("Head of Growth at Browserbase",
    "Head of Sales, Superhuman"): that is a client quote, not someone who works here."""
    if company and company.lower() in title.lower():
        return True
    return not re.search(r"\bat\b|@|,|\||\bfor\b", title)


def _a_title(title: str, extra_titles: list[str]) -> bool:
    """A job title: it holds a seniority word (Founder, CEO, Head...), or one of the profile's
    own decision_maker_titles (e.g. Partner, Principal), as a whole word."""
    t = title.lower()
    return bool(match.seniority_of(title)) or any(
        re.search(rf"(?<![a-z]){re.escape(x.strip().lower())}(?![a-z])", t) for x in extra_titles if x.strip())


MAX_TITLE_WORDS = 8


def short_title(text: str) -> str:
    """The job title in a line, or '' if the line is a sentence, not a title.
      'Co-Founder'                                         -> 'Co-Founder'
      'Chief Executive Officer at Brightkeel, he is the founder of …' -> 'Chief Executive Officer at Brightkeel'
      'Hugo is the founder of Lumenfold, a Brightkeel company.' -> ''   (a word inside a sentence)
    A title is short (at most 8 words, 60 characters) and is not a sentence. When a longer line
    STARTS with a short title (up to the first comma, full stop or dash), that start is the title."""
    t = (text or "").strip()
    is_title = lambda x: 2 <= len(x) <= 60 and len(x.split()) <= MAX_TITLE_WORDS and not re.search(r"[.!?;](?:\s|$)", x)
    if is_title(t):
        return t
    first = re.split(r",\s|\.\s|;\s|\s[–—-]\s|\s\|\s", t, maxsplit=1)[0].strip()
    # The start counts only if it reads like a title, not the start of a sentence ("David is ...").
    if first != t and is_title(first) and not re.search(r"\b(?:is|was|are|has|have|joined|leads|led|helps)\b", first, re.I):
        return first
    return ""


def people(page_html: str, page_url: str, company: str = "", extra_titles: list[str] | None = None) -> list[Person]:
    """Names with a job title next to them: from structured data (schema.org Person), or a
    line with a name followed by a line (or ', ' / ' - ') with a title. extra_titles are the
    profile's decision_maker_titles, so a "Partner" on a team page is picked up too.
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
        if not m or TITLE_ONLY_WORDS & set(m.group(1).lower().split()):
            continue
        # The title: on the person's own line ("Jane Doe, Founder") or the next line, and only a
        # short title (short_title), never a word taken from a sentence.
        name, title = m.group(1), short_title(m.group(2) or (lines[i + 1] if i + 1 < len(lines) else ""))
        # "Nadia Okafor Co-founder & CEO" splits at the hyphen: the "Co" belongs to the title.
        if name.endswith(" Co") and m.group(2) and m.group(2).lower().startswith("founder"):
            name, title = name[:-3], "Co-" + m.group(2)
        # The title must hold a seniority word (as a whole word: "Leaders" is not "lead"), or one
        # of the profile's own titles. Whether they count is decided later (is_decision_maker).
        if title and _a_title(title, extra_titles or []):
            found.append(Person(name, title, page_url))
    unique = {}
    for p in (p for p in found if _own_title(p.title, company)):
        unique.setdefault(p.name.lower(), p)
    return list(unique.values())


def location(page_html: str) -> str:
    """Where the company is, from its own page, or ''. Checked in this order:
      1. structured data: a schema.org PostalAddress (locality, region, country)
      2. a US street address: "Boston, MA 02110"
      3. "based in ...", "headquartered in ...", "offices in ..." (up to the end of the phrase)"""
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page_html or "", re.S):
        m = re.search(r'"address"\s*:\s*\{(.*?)\}', block, re.S)
        if m:
            parts = [re.search(rf'"{k}"\s*:\s*"([^"]+)"', m.group(1)) for k in ("addressLocality", "addressRegion", "addressCountry")]
            found = ", ".join(x.group(1) for x in parts if x)
            if found:
                return found
    text = re.sub(r"\s+", " ", text_of(page_html))
    m = re.search(r"\b([A-Z][a-z]+(?: [A-Z][a-z]+)*), ([A-Z]{2}) \d{5}\b", text)
    if m and m.group(2) in clean.US_STATES:
        return f"{m.group(1)}, {m.group(2)}"
    m = re.search(r"\b(?:[Bb]ased|[Hh]eadquartered|[Ll]ocated|[Oo]ffices?) in (?:the )?([A-Z][\w .,'-]{1,40}?)(?:[.;:!?()]| and | with |$)", text)
    return m.group(1).strip() if m else ""


def place_in_text(text: str) -> str:
    """The first country or big city named in a piece of text (a contact page, a footer), or ''.
    'Keizersgracht 1, 1015 Amsterdam, The Netherlands' -> 'The Netherlands'."""
    names = [n for group in clean.COUNTRY_ALIASES for n in group if len(n) > 3]
    names += [n for n in clean.ISO_CODES if len(n) > 3] + [n for c in clean.REGION_GROUPS.values() for n in c]
    names += [city for cities in clean.CITIES.values() for city in cities]
    hits = [(m.start(), n) for n in dict.fromkeys(names)
            for m in [re.search(rf"(?<![A-Za-z]){re.escape(n)}(?![A-Za-z])", text or "")] if m]
    return min(hits)[1] if hits else ""


def phone_country(page_html: str) -> str:
    """The country of the first international phone number on a page ('+353 1 234 5678' -> 'Ireland';
    '+1 ...' -> 'US or Canada'), or ''. The longest matching calling code wins."""
    for raw in re.findall(r'(?:tel:|\+)\s*\+?\s*(\d[\d\s().-]{7,18}\d)', page_html or ""):
        digits = re.sub(r"\D", "", raw)
        if not 8 <= len(digits) <= 15:
            continue
        for n in (3, 2, 1):
            if digits[:n] in PHONE_CODES:
                return PHONE_CODES[digits[:n]]
    return ""


def blog_signals(page_html: str, page_url: str) -> list[Signal]:
    """Blog or news links whose link text says launch / new service / partner / client win /
    a new location, and whose link holds a real date (e.g. /2026/12/08/...)."""
    out = []
    for href, label in re.findall(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', page_html or "", re.S | re.I):
        label = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", label))).strip()
        url = urljoin(page_url, href)
        when = clean.date_from_url(url)
        if not when or len(label) < 12:
            continue
        if re.search(r"case study|client|wins?|selected by|partners? with", label, re.I):
            kind = "client_win"
        elif re.search(clean.NEW_LOCATION, label, re.I):
            kind = "new_location"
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


def read(http, website: str, company: str = "", max_pages: int = 6, extra_titles: list[str] | None = None) -> dict:
    """Read a company's site. Returns what was found (empty values when nothing was).
    extra_titles: the profile's decision_maker_titles (so a "Partner" on a team page counts)."""
    from . import ats
    home = website if website.startswith("http") else f"https://{website}"
    found = {"description": "", "founded_year": None, "headcount": "", "tech_stack": [], "people": [],
             "signals": [], "boards": [], "pages": [], "location": "", "location_from": ""}
    from . import access
    if not access.robots_allows(http, home):   # the site asks automated readers to stay away
        found["blocked"] = "its robots.txt does not allow it"
        return found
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
        if not access.robots_allows(http, url):
            continue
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
        if not found["location"] and location(page_html):
            found["location"], found["location_from"] = location(page_html), "an address or 'based in' on their site"
        if kind in ("about", "team"):   # not the home page: names there are mostly client quotes
            found["people"] += people(page_html, pages[kind], company, extra_titles)
        if kind in ("home", "blog"):
            found["signals"] += blog_signals(page_html, pages[kind])
    # Still no location: the contact page and the home page's footer (the last part of the page),
    # first a country or city named there, then the country code of a phone number.
    if not found["location"]:
        contact, home_text = text_of(htmls.get("contact", "")), text_of(htmls.get("home", ""))
        place = place_in_text(contact) or place_in_text(home_text[-2500:])
        phone = "" if place else phone_country(htmls.get("contact", "")) or phone_country(htmls.get("home", ""))
        if place:
            found["location"], found["location_from"] = place, "their contact page or footer"
        elif phone:
            found["location"], found["location_from"] = phone, "the phone number on their site"
    return found


# ---- Finding a company's website from its name (free, no search) -----------------------------

PARKED = re.compile(r"domain (?:is )?for sale|buy this domain|parked (?:free|domain)|this domain may be for sale", re.I)
NAME_SUFFIXES = {"inc", "llc", "ltd", "limited", "co", "corp", "the", "gmbh", "bv"}


def _letters(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def website_guesses(name: str) -> list[str]:
    """'Brightkeel' -> ['https://brightkeel.com', 'https://brightkeel.io', 'https://brightkeel.co', ...];
    'GTM AI (Lumenfold)' also tries 'lumenfold.com'. At most 6 addresses."""
    bracket = re.findall(r"\(([^)]+)\)", name)
    words = [w for w in re.findall(r"[a-z0-9]+", re.sub(r"\([^)]*\)", " ", name.lower())) if w not in NAME_SUFFIXES]
    bases = [b for b in dict.fromkeys(["".join(words), "-".join(words)] + [_letters(b) for b in bracket]) if len(b) >= 3]
    guesses = [f"https://{b}.{tld}" for b in bases for tld in ("com", "io", "co")]
    return guesses[:6]


def find_website(http, name: str, max_tries: int = 4) -> str:
    """The company's own website, guessed from its name and CHECKED: the page must answer, not be
    a parked domain, and its title (or site name) must contain the company's name. '' if none.
    Never a directory or social site, and never linkedin.com (web.get refuses it)."""
    wanted = {_letters(re.sub(r"\([^)]*\)", " ", name))} | {_letters(b) for b in re.findall(r"\(([^)]+)\)", name)}
    wanted = {w for w in wanted if len(w) >= 3}
    for url in website_guesses(name)[:max_tries]:
        try:
            r = web.get(http, url, allow_redirects=True)
        except Exception:
            continue
        if not r.ok or PARKED.search(r.text[:20000] or ""):
            continue
        m = re.search(r"<title[^>]*>(.*?)</title>", r.text, re.S | re.I)
        site_name = re.search(r'<meta[^>]+property=["\']og:site_name["\'][^>]+content=["\']([^"\']+)', r.text, re.I)
        said = _letters(" ".join(x.group(1) for x in (m, site_name) if x))
        if any(w in said for w in wanted):
            return r.url.rstrip("/")
    return ""
