"""Public, no-login job board APIs from Greenhouse, Lever and Ashby.

These are the same JSON feeds the companies' own careers pages use, so reading them
is low risk. We only read job titles and locations."""
from dataclasses import dataclass

import requests

TIMEOUT = 20
HEADERS = {"User-Agent": "gtm-signal-dashboard/0.1 (personal job search)"}


@dataclass
class Job:
    company_slug: str
    title: str
    location: str
    url: str
    posted: str
    source: str


def fetch_greenhouse(slug: str, session=requests) -> list[Job]:
    r = session.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
                    timeout=TIMEOUT, headers=HEADERS)
    r.raise_for_status()
    return parse_greenhouse(slug, r.json())


def parse_greenhouse(slug: str, data: dict) -> list[Job]:
    return [
        Job(slug, j.get("title", ""), (j.get("location") or {}).get("name", ""),
            j.get("absolute_url", ""), (j.get("updated_at") or "")[:10], "greenhouse")
        for j in data.get("jobs", [])
    ]


def fetch_lever(slug: str, session=requests) -> list[Job]:
    r = session.get(f"https://api.lever.co/v0/postings/{slug}?mode=json",
                    timeout=TIMEOUT, headers=HEADERS)
    r.raise_for_status()
    return parse_lever(slug, r.json())


def parse_lever(slug: str, data: list) -> list[Job]:
    from datetime import datetime, timezone
    jobs = []
    for j in data:
        cats = j.get("categories") or {}
        loc = cats.get("location") or ", ".join(cats.get("allLocations") or [])
        if j.get("workplaceType"):
            loc = f"{loc} ({j['workplaceType']})".strip()
        created = j.get("createdAt")
        posted = (datetime.fromtimestamp(created / 1000, tz=timezone.utc).date().isoformat()
                  if isinstance(created, (int, float)) else "")
        jobs.append(Job(slug, j.get("text", ""), loc, j.get("hostedUrl", ""), posted, "lever"))
    return jobs


def fetch_ashby(slug: str, session=requests) -> list[Job]:
    r = session.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}",
                    timeout=TIMEOUT, headers=HEADERS)
    r.raise_for_status()
    return parse_ashby(slug, r.json())


def parse_ashby(slug: str, data: dict) -> list[Job]:
    jobs = []
    for j in data.get("jobs", []):
        loc = j.get("location") or ""
        if j.get("isRemote"):
            loc = f"{loc} (Remote)".strip()
        secondary = [s.get("location", "") for s in j.get("secondaryLocations") or []]
        if secondary:
            loc = f"{loc}; {', '.join(secondary)}"
        jobs.append(Job(slug, j.get("title", ""), loc, j.get("jobUrl", ""),
                        (j.get("publishedAt") or "")[:10], "ashby"))
    return jobs


FETCHERS = {"greenhouse": fetch_greenhouse, "lever": fetch_lever, "ashby": fetch_ashby}


def matches_role(title: str, keywords: list[str]) -> bool:
    t = title.lower()
    return any(k.lower() in t for k in keywords)


def remote_fit(location: str, anywhere_kw: list[str], remote_kw: list[str]) -> str:
    loc = location.lower()
    if any(k.lower() in loc for k in anywhere_kw) and any(k.lower() in loc for k in remote_kw + ["anywhere", "worldwide"]):
        return "Remote, open internationally"
    if any(k.lower() in loc for k in remote_kw):
        return "Remote (check country limits)"
    return "On-site or hybrid"
