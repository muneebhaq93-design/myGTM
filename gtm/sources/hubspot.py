"""HubSpot solutions partners. The HubSpot directory has no free list to read (its pages
are built by JavaScript), so we find partner pages with a Tavily site search, one search per
company type and region, and read each result's title and snippet."""
import re

from . import Lead
from . import tavily
from ..clean import mentions_region

DIRECTORY = "ecosystem.hubspot.com/marketplace/solutions"


def parse_results(results: list[dict], region: str) -> list[Lead]:
    leads = []
    for r in results:
        url = r.get("url") or ""
        if DIRECTORY not in url or url.rstrip("/").endswith("solutions"):
            continue
        name = re.split(r"\s+[|–-]\s+", (r.get("title") or "").strip())[0].strip()
        if not name or "hubspot" in name.lower():
            continue
        text = f"{r.get('title', '')} {r.get('content', '')}"
        leads.append(Lead(name=name, source="hubspot_partners", source_url=url,
                          country=region if region and mentions_region(text, [region]) else "",
                          what_they_do=("HubSpot solutions partner. " + (r.get("content") or ""))[:600]))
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
