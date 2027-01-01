"""Discover sources: Claude Code (your plan, with web search) suggests public directories and
lists of the companies in a profile's ICP. Only when you press the button on the Sources page.

Claude suggests: name, URL, roughly how many companies, whether it names founders. Plain code
then decides what My GTM can do with each one (never Claude):
  - "finder"  there is a reader for that site (READERS): ticking it switches that finder on
              for this profile
  - "paste"   no reader, or a site My GTM must not read itself (Clutch, G2, HubSpot...):
              saved as a paste source with its link; you copy the page and paste it on Sources
LinkedIn is never suggested, kept or read (any linkedin.com link is dropped).
"""
import json
import re
from datetime import date
from urllib.parse import urlparse

from . import claude, library

# Sites My GTM has a reader for: a URL containing the text -> the finder (a signal library source).
# (Smartlead, Apollo and YC's own pages are not here: their terms forbid automated reading, so a
# suggestion of theirs is a paste source.)
READERS = {"clay.com/experts": "clay_partners", "clay.com/en/experts": "clay_partners",
           "instantly.ai/experts": "instantly_experts", "yc-oss.github.io": "yc"}
NEVER = ("linkedin.com", "lnkd.in")


def finder_for(url: str) -> str:
    """The finder that can read this URL, or '' (then it is a paste source)."""
    u = (url or "").lower()
    return next((key for part, key in READERS.items() if part in u), "")


def build_prompt(profile: dict) -> str:
    types = []
    for t in profile["company_types"]:
        size = f"{t['headcount_min'] or ''}-{t['headcount_max'] or ''} people".strip("-")
        types.append(f"- {t['label']}: {', '.join(t['keywords'][:8])}; regions {', '.join(t['regions']) or 'anywhere'}; {size}")
    return f"""You help one person find the companies they want to network with.
Their ICP ("{profile['name']}"): {(profile.get('description') or '').strip()}
Kinds of company:
{chr(10).join(types)}

Use web search to find 8 to 15 PUBLIC directories or lists of exactly these companies: partner and
certified-expert directories of tools they use, marketplaces, association member lists, award
lists, curated lists. For each: its name, the URL of the list page, roughly how many companies it
lists, and whether it names the founders or owners.
Rules: never LinkedIn. No paid databases, nothing behind a login, no single company's website.
Answer with JSON only:
{{"sources": [{{"name": "...", "url": "https://...", "companies": 120, "names_founders": true,
"note": "one short line: what is listed"}}]}}"""


def parse_reply(text: str) -> list[dict]:
    """Claude's answer -> clean suggestions, each with "how" ('finder' or 'paste') set by code."""
    block = claude.json_block(text)
    try:
        items = (json.loads(block) if block else {}).get("sources") or []
    except ValueError:
        return []
    out, seen = [], set()
    for s in items:
        url = str(s.get("url") or "").strip()
        host = (urlparse(url).hostname or "").lower()
        if not url.startswith("http") or not host or any(n in host for n in NEVER):
            continue
        key = host + urlparse(url).path.rstrip("/")
        if key in seen:
            continue
        seen.add(key)
        count = s.get("companies")
        finder = finder_for(url)
        out.append({"name": str(s.get("name") or host)[:80], "url": url,
                    "companies": int(count) if isinstance(count, (int, float)) or str(count).isdigit() else None,
                    "names_founders": bool(s.get("names_founders")), "note": str(s.get("note") or "")[:160],
                    "how": "finder" if finder else "paste", "finder": finder})
    return out


def discover(profile: dict) -> list[dict]:
    """Ask Claude Code (with web search) for sources for this profile. Uses some of your Claude
    plan's limits; raises claude.ClaudeUnavailable if it cannot answer."""
    return parse_reply(claude.ask(build_prompt(profile), tools=["WebSearch"]))


def keep(profile: dict, picked: list[dict], conn=None, http=None) -> tuple[dict, list[dict]]:
    """The profile with your ticked suggestions, and what happened to each:
      - a site with a built-in reader switches that finder on
      - another list that MAY be read (claude_reader.may_read: robots.txt, no anti-bot wall,
        terms) becomes a list "read by Claude" for this profile
      - the rest become paste sources, with the reason
    Returns (a changed copy of the profile, [{name, how, why}]). Save it with profiles.save."""
    from .sources import claude_reader
    p = {**profile, "sources": dict(profile["sources"]), "paste_sources": list(profile.get("paste_sources") or []),
         "claude_sources": list(profile.get("claude_sources") or [])}
    have = {s["url"] for s in p["paste_sources"] + p["claude_sources"]}
    done = []
    for s in picked:
        entry = {"name": s["name"], "url": s["url"], "companies": s["companies"], "names_founders": s["names_founders"],
                 "note": s["note"], "added_on": date.today().isoformat()}
        if s["how"] == "finder" and s["finder"] in library.SOURCES:
            p["sources"][s["finder"]] = True
            done.append({"name": s["name"], "how": "finder", "why": "My GTM has a reader for it"})
            continue
        if s["url"] in have:
            continue
        ok, why = claude_reader.may_read(conn, http, s["url"]) if conn is not None else (False, "not checked")
        if ok:
            p["claude_sources"].append({**entry, "checked": why})
            p["sources"]["claude_read"] = True
            done.append({"name": s["name"], "how": "read by Claude", "why": why})
        else:
            p["paste_sources"].append({**entry, "why_paste": why})
            done.append({"name": s["name"], "how": "paste", "why": why})
    return p, done
