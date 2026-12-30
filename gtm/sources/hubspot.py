"""HubSpot solutions partners. The HubSpot directory has no free list to read (its pages are
built by JavaScript, so a partner's page holds no website), so we find directory pages with a
Tavily site search, one search per company type and region, and read the result text:

  - a PARTNER page (.../marketplace/solutions/<partner>): the partner's name from its title
  - a LIST page ("The 23 Best ... Agencies in Utah"): the partner names in its headings
    ("## Quillmark: GTM Engineering on HubSpot" -> "Quillmark")

The directory never gives a website, so each lead's website is found later, for free, by
site.find_website (its name as a web address, kept only if that site names the company), and
its country from the region searched or, later, from its own website (site.location).
"""
import re
from urllib.parse import urlparse

from . import Lead
from . import tavily
from ..clean import mentions_region

DIRECTORY = "ecosystem.hubspot.com/marketplace/solutions"
# Directory URL words that stand for a country (list pages like .../united-states/utah).
URL_COUNTRIES = {"united-states": "US", "canada": "Canada", "ireland": "Ireland", "netherlands": "Netherlands",
                 "united-kingdom": "UK", "united-arab-emirates": "UAE", "sweden": "Sweden", "norway": "Norway",
                 "denmark": "Denmark", "finland": "Finland"}
# Words that show a heading or title is the directory talking, not a partner's name.
NOT_A_NAME = re.compile(r"\bbest\b|\bresults?\b|\bhubspot\b|\bagencies\b|\bservice providers\b|\bsearch\b", re.I)


def _name(text: str) -> str:
    """'Brightkeel: CRM Implementations and GTM engineering' -> 'Brightkeel';
    'GTM AI (Lumenfold) Agency Services & Qualifications' -> 'GTM AI (Lumenfold)'."""
    text = re.split(r"\s+Agency Services\b|\s+[|–—]\s+|:\s", text.strip())[0]
    return re.sub(r"\s*\(\d+\)\s*$", "", text).strip(" #*")


def is_partner_page(url: str) -> bool:
    """.../marketplace/solutions/<partner> (one part after 'solutions', no filters)."""
    path = urlparse(url).path.rstrip("/")
    rest = path.split("/marketplace/solutions")[-1].strip("/")
    return bool(rest) and "/" not in rest and rest not in URL_COUNTRIES and "page" not in rest


def _country(url: str, text: str, region: str) -> str:
    for word, country in URL_COUNTRIES.items():
        if f"/{word}" in url:
            return country
    return region if region and mentions_region(text, [region]) else ""


def parse_results(results: list[dict], region: str) -> list[Lead]:
    leads, seen = [], set()

    def add(name: str, url: str, about: str, country: str) -> None:
        if not name or len(name) > 60 or NOT_A_NAME.search(name) or name.lower() in seen:
            return
        seen.add(name.lower())
        leads.append(Lead(name=name, source="hubspot_partners", source_url=url, country=country,
                          what_they_do=("HubSpot solutions partner. " + about)[:600]))

    for r in results:
        url, title, content = r.get("url") or "", (r.get("title") or "").strip(), r.get("content") or ""
        if DIRECTORY not in url or url.rstrip("/").endswith("solutions"):
            continue
        if is_partner_page(url) and not NOT_A_NAME.search(_name(title)):
            add(_name(title), url, content, _country(url, f"{title} {content}", region))
            continue
        # A list page: every partner heading in it ("## Name: what they do", "#### Name").
        for heading in re.findall(r"(?m)^\s*#{2,4}\s+(.+?)\s*$", content):
            heading = re.sub(r"\s+(?:Elite|Diamond|Platinum|Gold)\s*$", "", heading)
            add(_name(heading), url, heading, _country(url, content, region))
    return leads


def fetch(http, conn, profile: dict, limits: dict, max_searches: int = 4) -> list[Lead]:
    leads, done = [], 0
    for t in profile["company_types"]:
        for region in (t["regions"] or [""]):
            if done >= max_searches:
                return leads
            words = " ".join(t["keywords"][:2])
            try:
                results = tavily.find(http, conn, f"site:{DIRECTORY} {words} {region}".strip(), limits)
            except tavily.OutOfSearches:
                return leads   # the run's Tavily cap is reached: keep what we have
            done += 1
            leads += parse_results(results, region)
    return leads
