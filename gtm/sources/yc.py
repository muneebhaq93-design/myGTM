"""Y Combinator companies, from the free public YC company list (yc-oss mirror of
ycombinator.com/companies), and founders from each company's public YC page.

One download gives every active YC company with its website, team size, locations and
batch. A YC investment counts as a funding signal dated to the start of its batch."""
import html
import json
import re

from . import Lead, Person, Signal, web

LIST_URL = "https://yc-oss.github.io/api/companies/all.json"
BATCH_MONTHS = {"winter": "01", "spring": "04", "summer": "06", "fall": "09", "autumn": "09"}


def batch_date(batch: str | None) -> str:
    """'Winter 2026' -> '2026-01-01'. '' if the batch name has no season and year."""
    m = re.fullmatch(r"(winter|spring|summer|fall|autumn)\s+(\d{4})", (batch or "").strip().lower())
    return f"{m.group(2)}-{BATCH_MONTHS[m.group(1)]}-01" if m else ""


def parse_list(companies: list[dict]) -> list[Lead]:
    leads = []
    for c in companies:
        if c.get("status") != "Active" or not c.get("name"):
            continue
        batch = c.get("batch") or ""
        lead = Lead(
            name=c["name"], source="yc", source_url=c.get("url") or "",
            website=c.get("website") or "",
            # Locations and regions as one text, e.g. "San Francisco, CA, USA; United States of America"
            country="; ".join(x for x in [c.get("all_locations") or "", *(c.get("regions") or [])] if x),
            headcount=str(c["team_size"]) if c.get("team_size") else "",
            what_they_do=" ".join(x for x in [c.get("one_liner") or "", " ".join(c.get("industries") or []),
                                              " ".join(c.get("tags") or [])] if x),
            funding_status="funded",
            last_funding=f"Y Combinator seed ({batch})" if batch else "Y Combinator seed",
            extra={"yc_url": c.get("url") or ""},
        )
        when = batch_date(batch)
        if when:
            lead.signals.append(Signal("funding", f"Raised from Y Combinator ({batch} batch)", c.get("url") or "",
                                       when, confidence="high"))
        leads.append(lead)
    return leads


def fetch(http) -> list[Lead]:
    r = web.get(http, LIST_URL, timeout=60)
    r.raise_for_status()
    return parse_list(r.json())


def parse_founders(page_html: str, page_url: str) -> list[Person]:
    """Founders from a ycombinator.com/companies/<slug> page (its embedded data).
    Their LinkedIn links on that page are NOT kept: we only store LinkedIn URLs you paste."""
    m = re.search(r'data-page="([^"]+)"', page_html)
    if not m:
        return []
    try:
        data = json.loads(html.unescape(m.group(1)))
    except ValueError:
        return []
    founders = ((data.get("props") or {}).get("company") or {}).get("founders") or []
    return [Person(f["full_name"].strip(), re.sub(r"\s*·\s*LinkedIn\s*$", "", f.get("title") or "Founder").strip(), page_url)
            for f in founders if f.get("full_name")]


def founders(http, yc_url: str) -> list[Person]:
    r = web.get(http, yc_url)
    return parse_founders(r.text, yc_url) if r.ok else []
