"""One check for every reader: may My GTM read this site itself?

Used by the built-in readers (Clay, Instantly, the job board APIs, SEC, RSS feeds...), by lists
"read by Claude" and before reading any company's own website:

  robots_allows(http, url)    the site's robots.txt allows our reader to fetch this address (no
                              robots.txt = allowed). Read once per site per run; a Crawl-delay it
                              asks for is kept by web.get (web.HOST_DELAYS).
  may_read(conn, http, url)   for a web page: robots.txt, no anti-bot wall, and its terms do not
                              forbid automated access (cached a week)
  source_allowed(...)         for a built-in finder: what its terms say (recorded in the signal
                              library, with the clause) and its robots.txt
LinkedIn, and sites that are paste-only (DO_NOT_READ), are never read.
"""
import re
from urllib import robotparser
from urllib.parse import urljoin, urlparse

from . import web
from . import directories

# Never read by My GTM itself: paste-only sites, and sites whose terms forbid automated reading
# (Smartlead, Apollo, YC's own pages, BetaKit and TechCrunch; see gtm/signal_library.yaml).
DO_NOT_READ = ["linkedin.com", "lnkd.in", "clutch.co", "g2.com", "hubspot.com", "smartlead.ai", "apollo.io",
               "ycombinator.com/companies", "betakit.com", "techcrunch.com", "facebook.com", "instagram.com",
               "x.com", "twitter.com", "crunchbase.com", "zoominfo.com", "apollo.io/people", "google."]
WALL = re.compile(r"just a moment|checking your browser|cf-chl|captcha|access denied|attention required|"
                  r"are you a robot|enable javascript and cookies|ddos protection|request blocked", re.I)
TERMS_LINK = re.compile(r"""href=["']([^"']*(?:terms|tos|legal|conditions|acceptable-use)[^"']*)["']""", re.I)
# Terms that forbid what this reader does.
NO_BOTS = re.compile(r"(?:not|never|prohibit\w*|forbid\w*|may not|must not|shall not|without (?:our )?(?:prior )?"
                     r"(?:written )?(?:consent|permission))[^.]{0,160}(?:scrap\w*|crawl\w*|spider\w*|robots?\b|bots?\b|"
                     r"automated (?:means|access|tools?|systems?|queries)|data mining|harvest\w*)|"
                     r"(?:scrap\w*|crawl\w*|data mining|harvest\w*)[^.]{0,80}(?:is |are )?(?:prohibit\w*|forbidden|not (?:allowed|permitted)|do not authori[sz]e)",
                     re.I)


def never(url: str) -> bool:
    u = (url or "").lower()
    return web.is_linkedin(url) or any(d in u for d in DO_NOT_READ)


def words_of(page_html: str) -> str:
    """The words a person reads on a page: without its scripts and styles (their code says things
    like "crawl" that are not the site's terms)."""
    return directories._text(re.sub(r"<(script|style|noscript|template)[^>]*>.*?</\1>", " ", page_html or "", flags=re.S | re.I))


def may_read(conn, http, url: str) -> tuple[bool, str]:
    """(True, why) when My GTM may read this page itself; (False, the reason) when it stays paste-only."""
    if never(url):
        return False, "a site My GTM never reads itself (paste it instead)"
    key = f"may_read:{url}"
    cached = directories._cached(conn, key)
    if cached is not None:
        return cached[0], cached[1]
    verdict = _check(http, url)
    directories._store(conn, key, list(verdict))
    return verdict


def _check(http, url: str) -> tuple[bool, str]:
    try:
        if not robots_allows(http, url):
            return False, "its robots.txt does not allow automated reading of this page"
        page = directories._polite_get(http, url)
    except Exception as e:
        return False, f"the page could not be reached ({type(e).__name__})"
    if page.status_code in (401, 403, 429, 503) or WALL.search(page.text[:5000] or ""):
        return False, "it is behind an anti-bot wall or login"
    if not page.ok:
        return False, f"the page answered {page.status_code}"
    if len(words_of(page.text)) < 500:
        return False, "the page is built by script (almost no text without a browser)"
    link = TERMS_LINK.search(page.text)
    if link:
        try:
            terms = directories._polite_get(http, urljoin(page.url, link.group(1)))
            if terms.ok and NO_BOTS.search(words_of(terms.text)):
                return False, "its terms forbid automated access or scraping"
        except Exception:
            pass   # no readable terms page: robots.txt decides
        return True, "robots.txt allows it, no anti-bot wall, its terms do not forbid it"
    return True, "robots.txt allows it and there is no anti-bot wall (no terms page found)"




# ---- robots.txt, for any address ----------------------------------------------------------------

_robots: dict[str, object] = {}   # site -> its rules (None = no robots.txt: everything allowed)


def robots_allows(http, url: str) -> bool:
    """Does the site's robots.txt allow our reader to fetch this address? No robots.txt (or one
    we cannot read) = allowed; a site that answers 5xx for it = not now. Read once per site per
    run. A Crawl-delay it asks for is kept by web.get for that site."""
    parts = urlparse(url if "://" in url else f"https://{url}")
    site = f"{parts.scheme}://{parts.hostname}"
    if site not in _robots:
        rules = None
        try:
            r = web.get(http, site + "/robots.txt", allow_redirects=True)
            if r.ok and "html" not in (getattr(r, "headers", {}) or {}).get("content-type", "") and r.text.strip():
                rules = robotparser.RobotFileParser()
                rules.parse(r.text.splitlines())
                delay = rules.crawl_delay(web.USER_AGENT)
                if delay:
                    web.HOST_DELAYS[parts.hostname] = max(float(delay), web.HOST_DELAYS.get(parts.hostname, 0))
            elif r.status_code >= 500:
                rules = "down"
        except Exception:
            rules = None
        _robots[site] = rules
    rules = _robots[site]
    if rules == "down":
        return False
    return rules is None or rules.can_fetch(web.USER_AGENT, url)


# ---- Built-in finders ----------------------------------------------------------------------------

def source_allowed(http, key: str) -> tuple[bool, str]:
    """May this built-in finder read its site? Its terms, as recorded in the signal library
    ("terms: forbids" with the clause), then its site's robots.txt for the address it reads."""
    from .. import library
    entry = library.SOURCES.get(key) or {}
    if entry.get("terms") == "forbids":
        return False, f"its terms forbid automated reading: “{entry.get('terms_clause', '').strip()}”"
    url = entry.get("check_url")
    if url and not robots_allows(http, url):
        return False, f"its robots.txt does not allow automated reading of {url}"
    return True, entry.get("terms_note") or "allowed"
