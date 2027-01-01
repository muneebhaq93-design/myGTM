"""Tavily web search, free plan (TAVILY_API_KEY in .env). Every search is counted in the
database (usage table) so the engine stops before the free monthly limit.

Used for:
  people(company)   decision makers from LinkedIn SEARCH-RESULT SNIPPETS only. The result
                    titles look like "Jane Doe - Founder - Acme | LinkedIn". We read that
                    text; we never open the linkedin.com page and never store its URL.
  news(company)     dated news, interviews, podcasts, launches, client wins, new locations
  job_ads(company)  dated job ads matching your hiring keywords (for companies with no job board)
  mentions(phrase)  companies whose pages say your phrase, e.g. "now accepting new patients"
  find(query)       general discovery, e.g. HubSpot partner pages for an agency type
Each call is ONE search (1 credit).
"""
import re

from urllib.parse import urlparse

from . import Lead, Person, Signal, SkipSource, web
from .. import clean, db, env
from ..linkedin import search_link

API = "https://api.tavily.com/search"


class OutOfSearches(SkipSource):
    pass


class RunCapReached(OutOfSearches):
    """This run has spent its Tavily cap (tavily_per_run in config.yaml)."""


def _key() -> str:
    key = env.key("TAVILY_API_KEY")
    if not key:
        raise SkipSource("Tavily skipped: add a free TAVILY_API_KEY to .env")
    return key


def searches_left(conn, monthly_limit: int, keep_spare: int) -> int:
    return max(0, monthly_limit - keep_spare - db.searches_used(conn, "tavily"))


def search(http, conn, query: str, limits: dict, **options) -> list[dict]:
    """One Tavily search (usually 1 credit). EVERY Tavily use goes through here, so the two
    limits are checked in one place: this run's cap (run_left, set by the engine) and the
    month's free searches. The credits Tavily says it charged are recorded at once."""
    key = _key()
    if "run_left" in limits and db.searches_used(conn, "tavily") - limits.get("used_before", 0) >= limits["run_left"]:
        raise RunCapReached(f"Tavily: this run's cap of {limits['run_left']} credits is used up")
    if searches_left(conn, limits["tavily_monthly"], limits["tavily_keep_spare"]) <= 0:
        raise OutOfSearches("Tavily: this month's free searches are used up (kept a few spare)")
    body = {"api_key": key, "query": query, "max_results": options.pop("max_results", 5),
            "include_usage": True, **options}
    r = http.post(API, json=body, timeout=web.TIMEOUT)
    data = r.json() if r.status_code == 200 else {}
    credits = (data.get("usage") or {}).get("credits", 1) if r.status_code == 200 else 1
    record_credits(conn, int(credits))
    r.raise_for_status()
    return data.get("results", [])


# ---- People from LinkedIn search-result snippets ---------------------------------------

SNIPPET_TITLE = re.compile(r"^(?P<name>[^-|–]{3,60}?)\s+[-–]\s+(?P<title>[^|]{2,120}?)(?:\s+[-–]\s+(?P<company>[^|]+?))?"
                           r"\s*(?:\|\s*LinkedIn.*)?$")


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def names_company(part: str, company: str, website: str = "") -> bool:
    """Does this part of a LinkedIn title ('Founder & CEO - Acme Growth', 'Founder at Acme')
    name the company (its cleaned name, or the word of its web address)?"""
    from ..linkedin import clean_company, domain_word
    said = _squash(part)
    wanted = {w for w in (_squash(clean_company(company)), domain_word(website)) if len(w) >= 3}
    return any(w in said for w in wanted)


def parse_people(results: list[dict], company: str, website: str = "") -> list[Person]:
    """'Jane Doe - Founder & CEO - Acme | LinkedIn' -> Jane Doe, 'Founder & CEO'.
    Kept only if the company (its name or the word of its web address) is in the
    "Name - Title - Company" part itself: in the title or company part, not just somewhere in
    the snippet text (a snippet often names other companies). The source we store is a Google
    search link for the person (a LinkedIn URL is only ever stored when you paste it)."""
    people = []
    for r in results:
        if not web.is_linkedin(r.get("url") or ""):
            continue
        m = SNIPPET_TITLE.match((r.get("title") or "").strip())
        if not m:
            continue
        name, title = m.group("name").strip(), m.group("title").strip()
        if len(name.split()) < 2 or not names_company(f"{title} {m.group('company') or ''}", company, website):
            continue
        if _squash(title) == _squash(company) and m.group("company"):
            title = m.group("company").strip()
        people.append(Person(name, title, search_link(name, company, website, title)))
    return people


def people(http, conn, company: str, limits: dict, website: str = "", titles: list[str] | None = None) -> list[Person]:
    """A LinkedIn search-result search for the company's decision makers, by the profile's titles
    (profiles.search_titles: e.g. owner OR founder OR "Practice Owner")."""
    words = " OR ".join(f'"{t}"' if " " in t else t for t in (titles or ["founder", "CEO", "owner", "managing director"]))
    results = search(http, conn, f'"{company}" {words} site:linkedin.com/in', limits, max_results=8)
    return parse_people(results, company, website)


# ---- Dated news ------------------------------------------------------------------------

KINDS = [("client_win", r"case study|client win|wins? (?:a |the )?(?:contract|client|account)|partners? with|selected by"),
         ("new_location", clean.NEW_LOCATION),
         ("new_service", r"launch|introduc|unveil|new service|now offers|partner(?:ship)? program|expands? into"),
         ("founder_posts", r"podcast|interview|episode|keynote|webinar|fireside")]


def kind_of(text: str) -> str:
    for kind, pattern in KINDS:
        if re.search(pattern, text, re.I):
            return kind
    return "news"


def result_date(r: dict) -> str | None:
    """The publish date Tavily gives for a result (YYYY-MM-DD), or None."""
    when = r.get("published_date") or ""
    m = re.search(r"\d{4}-\d{2}-\d{2}", when)
    if m:
        return m.group(0)
    from email.utils import parsedate_to_datetime
    try:
        return parsedate_to_datetime(when).date().isoformat()
    except (TypeError, ValueError):
        return None


# ---- Real news only ------------------------------------------------------------------
# A news search also returns pages that only LIST or SELL: a directory's profile of the company,
# a review or comparison page, a sales page, or another company's blog post about it. They are
# not news, so they never become signals (and never add points).
DATABASES = ["zoominfo.", "crunchbase.", "agencycluster.", "clutch.co", "g2.com", "capterra.", "goodfirms.",
             "sortlist.", "designrush.", "upwork.", "fiverr.", "tavily.com", "apollo.io", "rocketreach.", "yelp.",
             "trustpilot.", "glassdoor.", "indeed.", "producthunt.com/products", "pitchbook.", "tracxn.",
             "github.com", "gitlab.com", "wikipedia.org", "merriam-webster.", "dictionary.", "timenote."]
LISTING_PATH = re.compile(r"/(?:provider|providers|agency|agencies|company|companies|profile|profiles|vendor|vendors|"
                          r"directory|listing|listings|experts?|partners?|reviews?|alternatives|compare|pricing|"
                          r"network|portfolio|private-raises|knowledge-base)(?:/|$)", re.I)
NOT_NEWS_TITLE = re.compile(r"\breviews?\b|\balternatives?\b|\bvs\.?\s|\bpricing\b|\bwhat does\b.*\bdo\b|"
                            r"\bservices,|\bone[- ]time offer\b|\bbuy now\b|\bdiscount\b|\bcoupon\b|"
                            r"\$\d+(?:\.\d\d)?\s*(?:one[- ]time|/mo|per month|off)\b|\bdefinition\b|\bmeaning\b|"
                            r"\bexplained\b|\bwho runs it\b|\bcompany profile\b", re.I)
# A story ABOUT the company uses business words; a page about a scientist, a colour or a word
# that only shares its name does not.
BUSINESS_WORDS = re.compile(r"\b(?:startup|start-up|company|companies|agency|founder|co-?founder|ceo|raises?|raised|"
                            r"funding|launch(?:es|ed)?|partner(?:s|ship)?|customers?|clients?|platform|software|saas|"
                            r"inc|llc|ltd|yc|seed|series [a-c]|acquires?|acquired|hires?|appoints?|expands?|podcast|"
                            r"interview|webinar|keynote)\b", re.I)
# News and press sites: a "/blog/" page there is still news.
NEWS_SITES = ["techcrunch.", "businesswire.", "prnewswire.", "globenewswire.", "accesswire.", "einpresswire.",
              "forbes.", "venturebeat.", "sifted.", "tech.eu", "betakit.", "wamda.", "reuters.", "bloomberg.",
              "axios.", "inc.com", "fastcompany.", "adweek.", "marketingdive.", "martech.", "news.", "press."]


def not_news_reason(r: dict, website: str = "") -> str:
    """Why a result is not real news about the company ('' = it is). Pages on the company's own
    site (its blog, its news) always count; a list title, a review or sales page, a directory or
    database listing, or a blog post on someone else's site does not."""
    from ..clean import domain
    url, title = r.get("url") or "", r.get("title") or ""
    host, path = (urlparse(url).hostname or "").lower(), urlparse(url).path.lower()
    own = domain(website)
    if LIST_TITLE.search(title):
        return "a list article"          # even on their own blog ("5 Best CRM Services") it is marketing
    if own and (host == own or host.endswith("." + own)):
        return "" if not NOT_NEWS_TITLE.search(title) else "a sales or review page"
    if NOT_NEWS_TITLE.search(title):
        return "a review, comparison or sales page"
    if any(d in host + path for d in DATABASES) or LISTING_PATH.search(path):
        return "a directory or database listing"
    if "/blog" in path and not any(n in host for n in NEWS_SITES):
        return "another company's blog"
    return ""


def about_company(r: dict, company: str, website: str = "") -> bool:
    """The result names the company as a whole word (or its domain) and reads like business
    news, not a page about something else that shares the name."""
    from ..clean import domain
    text = f"{r.get('title') or ''} {r.get('content') or ''}"
    own = domain(website)
    if own and own in (r.get("url") or "").lower() + text.lower():
        return True
    name = re.sub(r"[,.]?\s+(?:inc|llc|ltd|co)\.?$", "", company.strip(), flags=re.I)
    named = re.search(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", text, re.I)
    return bool(named and BUSINESS_WORDS.search(text))


def parse_news(results: list[dict], company: str, website: str = "") -> list[Signal]:
    """Search results with a real publish date that are about the company (about_company) and
    are real news (not_news_reason), as signals."""
    out = []
    for r in results:
        when = result_date(r)
        if not when:
            continue   # no real date = no signal
        text = f"{r.get('title', '')} {r.get('content', '')}"
        if company.lower() not in text.lower() or web.is_linkedin(r.get("url") or ""):
            continue
        if not_news_reason(r, website) or not about_company(r, company, website):
            continue
        # The kind comes from the title: a word like "webinar" deep in the snippet says nothing.
        out.append(Signal(kind_of(r.get("title") or ""), (r.get("title") or "")[:200], r.get("url") or "", when,
                          detail=(r.get("content") or "")[:300], confidence="medium"))
    return out


def news(http, conn, company: str, limits: dict, days: int = 60, website: str = "") -> list[Signal]:
    results = search(http, conn, f'"{company}"', limits, topic="news", days=days, max_results=6)
    return parse_news(results, company, website)


# ---- Job ads found by search (companies with no Greenhouse / Lever / Ashby board) ----------

def parse_job_ads(results: list[dict], company: str, keywords: list[str]) -> list[Signal]:
    """Dated results whose TITLE matches a hiring keyword and that name the company.
    LinkedIn job pages are skipped (we never store a linkedin.com link)."""
    out = []
    for r in results:
        title, url, when = (r.get("title") or "").strip(), r.get("url") or "", result_date(r)
        text = f"{title} {r.get('content', '')}".lower()
        if not when or web.is_linkedin(url) or company.lower() not in text:
            continue
        if any(k.lower() in title.lower() for k in keywords):
            out.append(Signal("job_ad_search", f"Job ad: {title[:180]}", url, when,
                              detail=(r.get("content") or "")[:300], confidence="medium"))
    return out


def job_ads(http, conn, company: str, keywords: list[str], limits: dict) -> list[Signal]:
    words = " OR ".join(f'"{k}"' for k in keywords[:4])
    results = search(http, conn, f'"{company}" hiring ({words})', limits, time_range="month", max_results=6)
    return parse_job_ads(results, company, keywords)


# ---- Web mentions: companies whose own pages say your phrase -----------------------------

# Directories and social sites name many companies, so a mention there is not the company's own page.
NOT_A_COMPANY_SITE = ["facebook.com", "instagram.com", "twitter.com", "x.com", "youtube.com", "tiktok.com",
                      "wikipedia.org", "reddit.com", "yelp.", "tripadvisor.", "indeed.", "glassdoor.",
                      "yell.com", "google.", "amazon.", "medium.com", "trustpilot.", "pinterest.",
                      # company databases and agency directories: they list companies, they are not one
                      "zoominfo.", "crunchbase.", "agencycluster.", "clutch.co", "g2.com", "capterra.",
                      "goodfirms.", "sortlist.", "designrush.", "upwork.", "tavily.com", "apollo.io", "rocketreach."]
# A title that is a list of companies ("Top 10 Best Clay Agencies in Denmark", "8 Best GTM
# Agencies in the Netherlands") is an article about many companies, not one company's own page.
LIST_TITLE = re.compile(r"\b(?:top|best)\s+\d+\b|\b\d+\s+(?:best|top)\b|\bbest\b.*\b(?:agencies|companies|firms|providers)\b",
                        re.I)


def says_phrase(text: str, phrase: str) -> bool:
    """Every word of the phrase is in the text as a whole word (any order, a plural counts):
    "Clay agency" matches "Clay Enrichment Agency" and "agencies that build on Clay"."""
    t = (text or "").lower()
    for word in re.findall(r"[a-z0-9]+", phrase.lower()):
        forms = {word, word + "s", word[:-1] + "ies" if word.endswith("y") else word + "es"}
        if not any(re.search(rf"(?<![a-z0-9]){re.escape(f)}(?![a-z0-9])", t) for f in forms):
            return False
    return True


def _site_name(title: str, host: str, phrase: str) -> str:
    """'New patients | Smile Dental Care' -> 'Smile Dental Care' (site names usually come last)."""
    parts = [p.strip() for p in re.split(r"\s+[|–—-]\s+", title or "") if p.strip()]
    names = [p for p in parts if phrase.lower() not in p.lower() and 2 <= len(p) <= 60]
    if len(parts) >= 2 and names:
        return names[-1]
    label = host.removeprefix("www.").split(".")[0]
    return label.replace("-", " ").title()


def parse_mentions(results: list[dict], phrase: str, regions: list[str] | None = None) -> list[Lead]:
    """One lead per company site that says the phrase. Skipped: social sites, company databases
    and directories, and list articles ("Top 10 Best ... Agencies"). The country comes from the
    result itself when it names one of your regions (else, later, from the company's own site).
    The signal needs the page's real date: from Tavily, or (no date given) the engine reads it
    from the page itself later."""
    from ..clean import mentions_region
    leads = []
    for r in results:
        url = r.get("url") or ""
        host = (urlparse(url).hostname or "").lower()
        text = f"{r.get('title', '')} {r.get('content', '')}"
        if not host or web.is_linkedin(url) or any(d in host for d in NOT_A_COMPANY_SITE):
            continue
        if LIST_TITLE.search(r.get("title") or "") or not says_phrase(text, phrase):
            continue
        when = result_date(r)
        signal = Signal("web_mention", f'Says "{phrase}"', url, when or "", detail=(r.get("content") or "")[:300])
        leads.append(Lead(name=_site_name(r.get("title") or "", host, phrase), source="web_mention",
                          source_url=url, website=f"https://{host}", what_they_do=(r.get("content") or "")[:600],
                          # The title says it best ("... for Norway & the Nordics"), then the snippet.
                          country=(mentions_region(r.get("title") or "", regions)
                                   or mentions_region(r.get("content") or "", regions) or "") if regions else "",
                          signals=[signal] if when else [],
                          extra={} if when else {"undated_mention": (phrase, url)}))
    return leads


def mentions(http, conn, phrase: str, regions: list[str], limits: dict) -> list[Lead]:
    where = " OR ".join(regions[:4])
    results = search(http, conn, f'"{phrase}" {where}'.strip(), limits, max_results=10)
    return parse_mentions(results, phrase, regions)


def find(http, conn, query: str, limits: dict, max_results: int = 10) -> list[dict]:
    return search(http, conn, query, limits, max_results=max_results)


# ---- The real count from your Tavily account (a free call) -------------------------------

USAGE_URL = "https://api.tavily.com/usage"


def account_usage(http) -> tuple[int, int] | None:
    """(searches used, plan limit) from your Tavily account, or None if it cannot be read.
    This call is free: it does not use a search."""
    key = _key()
    r = http.get(USAGE_URL, headers={"Authorization": f"Bearer {key}"}, timeout=web.TIMEOUT)
    if r.status_code != 200:
        return None
    account = r.json().get("account") or {}
    used, limit = account.get("plan_usage"), account.get("plan_limit")
    return (int(used), int(limit)) if used is not None and limit else None


# Tavily's usage number LAGS: a search made now can take a while to show in your account
# (and on your Tavily dashboard). So My GTM keeps two numbers for the month:
#   tavily          our best count: the account's number + what it does not show yet
#   tavily_pending  credits we spent that the account does not show yet
# Each search adds to both. Each reading of the account takes off what the account caught up.

def record_credits(conn, credits: int) -> None:
    db.use_search(conn, "tavily", credits)
    db.use_search(conn, "tavily_pending", credits)


def pending(conn) -> int:
    """Credits My GTM spent this month that your Tavily account does not show yet."""
    return db.searches_used(conn, "tavily_pending")


def _set(conn, source: str, value: int) -> None:
    conn.execute("INSERT INTO usage (month, source, count) VALUES (?, ?, ?) "
                 "ON CONFLICT(month, source) DO UPDATE SET count = ?", (db._today()[:7], source, value, value))


def sync_usage(conn, http) -> tuple[int, int] | None:
    """Read your Tavily account (free) and update our count: (account's number, plan limit),
    or None if the account cannot be read. Our count = the account's number + what we spent
    that it does not show yet, so it is never lower than the truth."""
    try:
        usage = account_usage(http)
    except (SkipSource, Exception):
        return None
    if usage:
        waiting = pending(conn)
        account_before = db.searches_used(conn, "tavily") - waiting   # what the account said last time
        caught_up = max(0, usage[0] - account_before)                   # it has counted this much more since
        waiting = max(0, waiting - caught_up)
        _set(conn, "tavily_pending", waiting)
        _set(conn, "tavily", usage[0] + waiting)
        conn.commit()
    return usage
