"""OpenStreetMap: local businesses (clinics, shops, offices, trades) from the free Overpass API.
No key, no cost. Please keep it polite: a few queries per run (see MAX_QUERIES).

How it finds places for one kind of company in one country:
  - by its map tags (osm_tags in the profile, e.g. "amenity=dentist", "shop=bicycle"),
    or, without tags, by its keywords in the place's name (slower and less exact)
  - only places with a website (so we can read their team page and never add one twice),
    plus every place with an opening or start date (those can be a "new location" signal)
  - one slice of the alphabet per run (names A-C, then D-F...), so each run brings new places

Signal: "new location or opening" when the map gives a real date: opening_date (opening soon)
or start_date (opened on). A place without a date makes no signal.
"""
import re

from . import Lead, Signal, web
from .. import clean, db

API = "https://overpass-api.de/api/interpreter"
PLACE_URL = "https://www.openstreetmap.org/{kind}/{id}"
MAX_QUERIES = 4          # Overpass queries per run
PER_QUERY = 150          # places per query
# Overpass refuses browser-like User-Agents, so we say plainly who we are.
HEADERS = {"User-Agent": "my-gtm/0.2 (personal research tool)"}
SLICES = ["A-Ca-c", "D-Fd-f", "G-Ig-i", "J-Lj-l", "M-Om-o", "P-Rp-r", "S-Us-u", "V-Zv-z0-9"]


def opening_signal(tags: dict, url: str) -> Signal | None:
    """A dated opening from the map's own tags, or None."""
    for tag, title in (("opening_date", "Opening on {d}"), ("start_date", "Opened on {d}")):
        when = (tags.get(tag) or "").strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", when):   # a full date only: no real date = no signal
            return Signal("new_location", title.format(d=when) + f": {tags.get('name', '')}".rstrip(": "),
                          url, when, detail=_address(tags), confidence="medium")
    return None


def _address(tags: dict) -> str:
    return ", ".join(tags[k] for k in ("addr:street", "addr:city", "addr:postcode") if tags.get(k))


def _filters(t: dict) -> list[str]:
    """Overpass filters for one company type: its map tags, or its keywords in the name."""
    out = []
    for tag in t.get("osm_tags") or []:
        key, _, value = str(tag).partition("=")
        if key and value:
            out.append(f'["{key}"="{value}"]')
    if not out:
        words = [re.sub(r"[^a-z0-9 ]", "", k.lower()).strip() for k in t["keywords"]]
        words = [w for w in words if w]
        if words:
            out.append(f'["name"~"{"|".join(words)}",i]')
    return out


def build_query(t: dict, code: str, slice_: str) -> str | None:
    filters = _filters(t)
    if not filters:
        return None
    parts = []
    for f in filters:
        parts += [f'nwr{f}["name"~"^[{slice_}]"]["website"](area.a);',
                  f'nwr{f}["name"~"^[{slice_}]"]["contact:website"](area.a);',
                  f'nwr{f}["start_date"~"^20"](area.a);',
                  f'nwr{f}["opening_date"](area.a);']
    return (f'[out:json][timeout:60];\narea["ISO3166-1"="{code}"][admin_level=2]->.a;\n'
            f'({" ".join(parts)});\nout tags center {PER_QUERY};')


def parse(data: dict, t: dict, country: str) -> list[Lead]:
    leads = []
    for e in data.get("elements", []):
        tags = e.get("tags") or {}
        name = (tags.get("name") or "").strip()
        if not name:
            continue
        url = PLACE_URL.format(kind=e.get("type", "node"), id=e.get("id"))
        kind = next((f"{k}={tags[k]}" for k in ("amenity", "shop", "office", "craft", "healthcare", "tourism",
                                                 "leisure") if tags.get(k)), "")
        where = ", ".join(x for x in (tags.get("addr:city"), country) if x)
        signal = opening_signal(tags, url)
        leads.append(Lead(
            name=name, source="openstreetmap", source_url=url,
            website=tags.get("website") or tags.get("contact:website") or "",
            country=where or country, company_type=t["key"],
            what_they_do=f"{t['label']} ({kind or 'map place'}) in {where or country}. {_address(tags)}".strip(),
            signals=[signal] if signal else []))
    return leads


def fetch(http, conn, profile: dict, max_queries: int = MAX_QUERIES) -> list[Lead]:
    """Places for every company type and country in the profile (types with no country are
    skipped: the whole world is too big to ask for). Each run asks the next few
    (country, alphabet slice) pairs in turn, so over the month every country is covered."""
    jobs = [(t, country, code, slice_) for slice_ in SLICES for t in profile["company_types"]
            if _filters(t) for region in t["regions"] for country, code in clean.iso_codes(region)]
    if not jobs:
        return []
    start = db.searches_used(conn, "openstreetmap") * max_queries   # where the last run stopped
    leads = []
    for n in range(min(max_queries, len(jobs))):
        t, country, code, slice_ = jobs[(start + n) % len(jobs)]
        r = web.get(http, API, params={"data": build_query(t, code, slice_)}, headers=HEADERS, timeout=90)
        r.raise_for_status()
        leads += parse(r.json(), t, country)
    db.use_search(conn, "openstreetmap")   # counts runs, not credits (OpenStreetMap is free)
    return leads
