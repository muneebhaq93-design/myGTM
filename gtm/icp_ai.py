"""The Define ICP page's plain-English box: Claude Code (`claude -p`, on your own plan, no
API key) turns a description like "UK dental clinics with 5-20 staff" into the standard
profile filters. You check and adjust them before saving; nothing is saved automatically.

Claude also ranks every signal and source in the signal library (gtm/signal_library.yaml)
for this ICP, with a one-line reason each, and ticks the best ones. It may suggest signals that
are not in the library: those are kept as "ideas" and shown greyed out, never used.

Only the filters come from Claude. The answer is checked by plain code: unknown values are
dropped, and the usual profile check (profiles.problems) runs before you can save."""
import copy
import json
import re
import shutil
import subprocess

from . import library, profiles

TIMEOUT = 240   # seconds
LIMIT_WORDS = re.compile(r"usage limit|limit reached|rate limit|quota|too many requests|try again later", re.I)


class ClaudeUnavailable(Exception):
    """Plain message for the page: not installed, usage limit reached, or no usable answer."""


def _menu(entries: dict) -> str:
    """The library as a list for the prompt: key: name. description (suits: ...). cost."""
    return "\n".join(f"- {k}: {e['name']}. {' '.join(str(e['description']).split())} "
                     f"(suits: {', '.join(e['fits'])}; cost: {library.cost(k)})" for k, e in entries.items())


def build_prompt(goal: str, description: str) -> str:
    stages = ", ".join(profiles.FUNDING_STAGES)
    seniority = ", ".join(profiles.SENIORITY)
    functions = ", ".join(profiles.FUNCTIONS)
    business = ", ".join(library.BUSINESS_TYPES)
    return f"""You turn a person's description of who they want to network with into search filters.
Goal: {profiles.PRESETS[goal]['label']}.
Their description: \"\"\"{description.strip()}\"\"\"

Reply with ONLY one JSON object, no other text, in exactly this shape:
{{
  "company_types": [            // 1 to 3 kinds of company they described
    {{
      "key": "short_lowercase_key",
      "label": "Short label, e.g. Agency",
      "business_type": "one of: {business}",
      "person_label": "What a person there is called, e.g. Agency owner",
      "keywords": ["3 to 12 words or short phrases a company description would contain"],
      "regions": ["countries or regions, e.g. US, UK, Germany, Nordics; [] = anywhere"],
      "headcount_min": null or a whole number,
      "headcount_max": null or a whole number,
      "include_unknown_size": true or false,
      "funding_stages": ["any of: {stages}"],
      "raised_within_months": null or a whole number,
      "hiring_now": true or false,
      "founded_from": null or a year,
      "founded_to": null or a year,
      "tech_stack": ["tools they must use, or []"],
      "osm_tags": ["OpenStreetMap tags for a local business, e.g. amenity=dentist, shop=bakery; [] otherwise"]
    }}
  ],
  "seniority": ["any of: {seniority}"],
  "functions": ["any of: {functions}"],
  "hiring_keywords": ["job titles or words that make a job ad relevant to this person"],
  "exclusions": ["words that rule a company out"],
  "signals": [                  // EVERY signal below, best for this ICP first
    {{"key": "signal key", "use": true or false, "reason": "one short line: why it fits or not"}}
  ],
  "sources": [                  // EVERY source below, best for this ICP first
    {{"key": "source key", "use": true or false, "reason": "one short line"}}
  ],
  "web_phrases": ["only if you tick web_mention: 1-3 short phrases their own website would say"],
  "ideas": [                    // 0-3 signals that would help but are NOT in the list below
    {{"name": "short name", "reason": "one short line"}}
  ]
}}

Signals we can fetch:
{_menu(library.SIGNALS)}

Sources we can use:
{_menu(library.SOURCES)}

Tick (use: true) only signals and sources that suit these kinds of company; untick the rest.
Use only the allowed values. Leave a filter empty (null or []) when the description does not say it."""


def _whole(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def parse_reply(text: str) -> dict:
    """Claude's JSON answer -> clean filter values (unknown values dropped)."""
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ClaudeUnavailable("Claude did not answer with filters. Try again, or fill them in by hand.")
    try:
        # Drop "// comments" if Claude copied them from the example (not the // in "https://").
        data = json.loads(re.sub(r"(?<!:)//[^\n]*", "", m.group(0)))
    except ValueError:
        raise ClaudeUnavailable("Claude's answer could not be read. Try again, or fill the filters in by hand.")
    words = lambda v: [str(x).strip() for x in v if str(x).strip()] if isinstance(v, list) else []
    types = []
    for i, t in enumerate(data.get("company_types") or []):
        if not isinstance(t, dict):
            continue
        key = re.sub(r"[^a-z0-9_]+", "_", str(t.get("key") or t.get("label") or f"type{i + 1}").lower()).strip("_")
        base = profiles.new_company_type(key or f"type{i + 1}", str(t.get("label") or key).strip(),
                                         str(t.get("person_label") or "").strip())
        base.update({
            "keywords": words(t.get("keywords")), "regions": words(t.get("regions")),
            "headcount_min": _whole(t.get("headcount_min")), "headcount_max": _whole(t.get("headcount_max")),
            "include_unknown_size": bool(t.get("include_unknown_size", True)),
            "funding_stages": [s for s in words(t.get("funding_stages")) if s in profiles.FUNDING_STAGES]
            or list(profiles.FUNDING_STAGES),
            "raised_within_months": _whole(t.get("raised_within_months")),
            "hiring_now": bool(t.get("hiring_now", False)),
            "founded_from": _whole(t.get("founded_from")), "founded_to": _whole(t.get("founded_to")),
            "tech_stack": words(t.get("tech_stack")),
            "business_type": t.get("business_type") if t.get("business_type") in library.BUSINESS_TYPES else "other",
            "osm_tags": [x.lower() for x in words(t.get("osm_tags")) if re.fullmatch(r"[a-zA-Z_:]+=[a-zA-Z0-9_;:-]+", x)],
        })
        types.append(base)
    return {
        "company_types": types,
        "seniority": [s for s in words(data.get("seniority")) if s in profiles.SENIORITY],
        "functions": [f for f in words(data.get("functions")) if f in profiles.FUNCTIONS],
        "hiring_keywords": words(data.get("hiring_keywords")),
        "exclusions": words(data.get("exclusions")),
        "signals": _ranked(data.get("signals"), library.SIGNALS),
        "sources": _ranked(data.get("sources"), library.SOURCES),
        "web_phrases": words(data.get("web_phrases"))[:3],
        "ideas": [{"name": str(i.get("name")).strip()[:80], "reason": str(i.get("reason") or "").strip()[:200]}
                  for i in data.get("ideas") or [] if isinstance(i, dict) and i.get("name")
                  and str(i.get("name")).strip().lower() not in _library_words()][:3],
    }


def _ranked(items, known: dict) -> list[dict]:
    """Claude's ranking -> [{key, use, reason}], best first, known keys only, each once."""
    out, seen = [], set()
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and item.get("key") in known and item["key"] not in seen:
            seen.add(item["key"])
            out.append({"key": item["key"], "use": item.get("use") is True,
                        "reason": " ".join(str(item.get("reason") or "").split())[:200]})
    return out


def _library_words() -> set[str]:
    """Names and keys already in the library (an "idea" with one of these is not new)."""
    return {n.lower() for e in (library.SIGNALS, library.SOURCES) for k, v in e.items() for n in (k, v["name"])}


def apply(profile: dict, filters: dict) -> dict:
    """Claude's answer -> a new draft profile. Filters Claude left empty keep their value.
    Signals and sources Claude ranked are ticked as it says; ones it left out are unticked.
    The reasons, the order and the ideas are kept in ai_notes for the Define ICP page."""
    p = copy.deepcopy(profile)
    for key in ("company_types", "seniority", "functions", "hiring_keywords", "exclusions"):
        if filters.get(key):
            p[key] = filters[key]
    if filters.get("web_phrases"):
        p["web_phrases"] = filters["web_phrases"]
    notes = {"signals": {}, "sources": {}, "ideas": filters.get("ideas") or [],
             "signal_order": [], "source_order": []}
    if filters.get("signals"):
        for kind in p["signals"]:
            p["signals"][kind]["use"] = False
        for item in filters["signals"]:
            p["signals"][item["key"]]["use"] = item["use"]
            notes["signals"][item["key"]] = item["reason"]
            notes["signal_order"].append(item["key"])
        if not p.get("web_phrases"):
            p["signals"]["web_mention"]["use"] = False   # it needs a phrase to look for
    if filters.get("sources"):
        p["sources"] = {k: False for k in p["sources"]}
        for item in filters["sources"]:
            p["sources"][item["key"]] = item["use"]
            notes["sources"][item["key"]] = item["reason"]
            notes["source_order"].append(item["key"])
    p["ai_notes"] = notes
    return p


def fill_filters(goal: str, description: str) -> dict:
    """Ask Claude Code for the filters. Raises ClaudeUnavailable with a plain message."""
    exe = shutil.which("claude")
    if not exe:
        raise ClaudeUnavailable("Claude Code is not installed on this computer, so fill the filters in by hand.")
    try:
        out = subprocess.run([exe, "-p", "--output-format", "text"], input=build_prompt(goal, description),
                             capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise ClaudeUnavailable("Claude took too long. Try again later.")
    reply = (out.stdout or "") + (out.stderr or "")
    if LIMIT_WORDS.search(reply) and "{" not in (out.stdout or ""):
        raise ClaudeUnavailable("Your Claude usage limit is reached. Try again later.")
    if out.returncode != 0 and "{" not in (out.stdout or ""):
        raise ClaudeUnavailable(f"Claude Code could not answer ({reply.strip()[:150]}). Try again later.")
    return parse_reply(out.stdout)
