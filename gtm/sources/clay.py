"""The Clay solutions partner directory (clay.com/experts): agencies that build on Clay.

Each directory page holds its data as JSON inside the page (a "__NUXT_DATA__" block): a
flat list where objects point to other items by their position. We read each partner's
name, website, location and description. The directory gives no dates, so its one signal,
"Clay solutions partner", is dated the day we saw them listed (see partner_signal)."""
import json
import re
from datetime import date

from . import Lead, Signal, web

LIST_URL = "https://www.clay.com/en/experts?page={page}"
PARTNER_URL = "https://www.clay.com/en/experts/partner/{slug}"
MAX_PAGES = 12   # about 30 partners per page


def _resolve(data: list, value, depth: int = 0):
    """Follow the position pointers of the page data and return plain Python values."""
    if depth > 6:
        return None
    if isinstance(value, bool) or value is None or isinstance(value, (str, float)):
        return value
    if isinstance(value, int):
        if not 0 <= value < len(data):
            return None
        item = data[value]
        if isinstance(item, dict):
            return {k: _resolve(data, v, depth + 1) for k, v in item.items()}
        if isinstance(item, list):
            if item and item[0] in ("Reactive", "ShallowReactive", "Ref", "ShallowRef"):
                return _resolve(data, item[1], depth + 1)
            return [_resolve(data, v, depth + 1) for v in item]
        return item
    return value


def _text(html_text: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html_text or "")).strip()


def parse_page(page_html: str) -> list[Lead]:
    m = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', page_html, re.S)
    if not m:
        return []
    data = json.loads(m.group(1))
    leads = []
    for item in data:
        if not (isinstance(item, dict) and "website" in item and "slug" in item and "title" in item):
            continue
        entry = {k: _resolve(data, item.get(k)) for k in ("title", "slug", "website", "location", "description")}
        if not entry["title"] or not entry["slug"]:
            continue
        location = entry["location"]
        if isinstance(location, list):
            location = ", ".join(str(x.get("name", x)) if isinstance(x, dict) else str(x) for x in location)
        leads.append(Lead(
            name=re.sub(r"[^\w\s&.,'()-]", "", entry["title"]).strip(),   # drop emoji from names
            source="clay_partners", source_url=PARTNER_URL.format(slug=entry["slug"]),
            website=entry["website"] or "", country=str(location or ""),
            what_they_do=("Clay solutions partner. " + _text(entry["description"]))[:600],
        ))
    return leads


def partner_signal(partner_url: str, seen_on: str) -> Signal:
    """'Listed as a Clay solutions partner', dated the day we saw the listing (renewed each run)."""
    return Signal("clay_partner", "Listed as a Clay solutions partner", partner_url, seen_on,
                  detail=f"Seen in the Clay partner directory on {seen_on}", confidence="medium")


def fetch(http, today: str | None = None) -> list[Lead]:
    """Every partner in the directory, each with its "Clay solutions partner" signal."""
    seen_on = today or date.today().isoformat()
    leads, seen = [], set()
    for page in range(1, MAX_PAGES + 1):
        r = web.get(http, LIST_URL.format(page=page))
        if not r.ok:
            break
        new = [l for l in parse_page(r.text) if l.source_url not in seen]
        if not new:
            break   # past the last page
        seen.update(l.source_url for l in new)
        for lead in new:
            lead.signals.append(partner_signal(lead.source_url, seen_on))
        leads += new
    return leads


def partner_location(http, partner_url: str) -> str:
    """A partner's country/location from its own directory page (e.g. 'US'). '' if not shown."""
    r = web.get(http, partner_url)
    if not r.ok:
        return ""
    m = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', r.text, re.S)
    if not m:
        return ""
    data = json.loads(m.group(1))
    for item in data:
        if isinstance(item, dict) and "website" in item and "location" in item:
            location = _resolve(data, item["location"])
            if isinstance(location, list):
                location = ", ".join(str(x.get("name", x)) if isinstance(x, dict) else str(x) for x in location)
            return str(location or "")
    return ""
