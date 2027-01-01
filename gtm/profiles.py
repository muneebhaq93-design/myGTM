"""ICP profiles: WHO you want to meet, in one file per profile (profiles/*.yaml).

My GTM is how one person goes to market by networking with their ICP (ideal customer
profile). A job seeker, a freelancer, an agency, a writer or a developer each want to meet
different people, so nothing about the owner's own ICP lives in the code. Everything the
engine and the score use comes from the ACTIVE profile:

  goal               job_seeker | service_provider | writer_creator | custom
  about_me           six short fields about you (what you do, what you want, topics, stay away
                     from, proof points, tone); the ice breakers use them to sound like you
  company_types      the kinds of company you target, each with the standard company filters:
                     keywords (type/industry), regions, headcount min/max, include unknown size,
                     funding stages, raised in the last X months, hiring now, founded year,
                     tech stack (e.g. "agencies of 5-30 people" and "US SaaS under 50 people"
                     are two company types in one profile)
  seniority+functions who counts as a decision maker (Founder, CEO... and Head/VP of a function)
  decision_maker_titles  extra job titles that ALSO count as a decision maker for this profile,
                     e.g. "Partner" or "Principal" at agencies (see match.is_decision_maker)
  hiring_keywords    which job ads count as a hiring signal
  exclusions         words that rule a company out
  signals            which signals count, how fresh they must be (days) and their points
  sources            the FINDERS: which free sources the engine may use for this profile
  people_per_run     how many new people one press of "Find new people" adds (default 10)

Each profile is its own WORKSPACE: every company, person and signal in the database carries
the profile's id (profile_id), and a profile only ever sees its own. The id is stored in the
file (`id:`) so renaming the file never loses the profile's data; an older file without one
uses its file name (without .yaml).

Several profiles can be saved; profiles/active.txt holds the name of the one in use.
A profile you no longer use can be ARCHIVED (`archived: true` in its file): it is kept, with
its data, but it is not offered as a workspace any more (see list_profiles).
A goal PRESET fills in sensible signals and titles for a new profile.
"""
import copy
import re
from pathlib import Path

import yaml

from . import about_me, clean, library
from .config import DEMO, DEMO_RUN, ROOT

PROFILES_DIR = DEMO_RUN / "profiles" if DEMO else ROOT / "profiles"   # demo mode: the example only
ACTIVE_FILE = "active.txt"

# Every signal and source comes from the signal library (gtm/signal_library.yaml), which
# lists only what our code can really fetch. A profile ticks the ones it uses.
SIGNAL_DEFAULTS = {k: {"fresh_days": v["fresh_days"], "points": v["points"]} for k, v in library.SIGNALS.items()}
SOURCES = {k: v["name"] for k, v in library.SOURCES.items()}
BUSINESS_TYPES = library.BUSINESS_TYPES
# ---- The standard filter fields (the same for every profile and every goal) ----------
# Like a Sales Navigator search: company filters per company type, person filters for
# the whole profile. The Define ICP page shows exactly these fields.

# Funding stages. "funded_other" = funded, but the round is not known.
FUNDING_STAGES = {
    "bootstrapped": "Bootstrapped",
    "pre_seed": "Pre-seed",
    "seed": "Seed",
    "series_a": "Series A",
    "series_b": "Series B",
    "series_c_plus": "Series C or later",
    "funded_other": "Funded, round unknown",
    "unknown": "Funding unknown",
}
# Headcount ranges for quick picking (a profile stores a min and max number).
HEADCOUNT_RANGES = ["1-10", "11-50", "51-200", "201-500", "501-1000", "1001+"]

# Seniority: label and the words in a job title that mean it. Checked top to bottom, so
# "Managing Director" is an owner, not a director. A plain "Partner" is NOT an owner (at many
# agencies and firms a partner is a senior employee); "Managing Partner" is.
# The level always comes from a title a source gave; a person without one is never added.
SENIORITY = {
    "owner": ("Owner / Managing partner / MD", ["owner", "managing director", "managing partner",
                                                "proprietor", "company director"]),
    "founder": ("Founder / Co-founder", ["founder", "founders", "co-founder", "cofounder"]),
    # "Executive officer" is the SEC Form D label for the people running the company: CEO-level.
    "ceo": ("CEO / President", ["ceo", "chief executive", "president", "executive officer"]),
    "c_level": ("Other C-level (CTO, COO, CFO, CMO, CRO)", ["chief", "coo", "cro", "cmo", "cto", "cfo"]),
    "vp": ("VP", ["vp", "vice president"]),
    "head": ("Head of", ["head of", "head"]),
    "director": ("Director", ["director"]),
    "manager": ("Manager / Lead", ["manager", "lead"]),
}
# A title from decision_maker_titles does not count when it also holds one of these words, so
# "Partner" counts but "Partner Manager" or "Channel Partner Lead" does not.
JUNIOR_WORDS = ["manager", "lead", "associate", "assistant", "coordinator", "specialist", "intern",
                "analyst", "representative", "executive", "consultant", "engineer", "designer", "junior"]
# These levels decide on their own; VP, Head, Director and Manager must ALSO be in one
# of the profile's functions (e.g. "Head of Sales" only if Sales is a function you chose).
TOP_LEVELS = ["owner", "founder", "ceo", "c_level"]

# Function: label and the title words that mean it.
FUNCTIONS = {
    "sales": ("Sales", ["sales", "business development", "account executive", "commercial"]),
    "marketing": ("Marketing", ["marketing", "demand gen", "brand", "communications", "abm", "account-based"]),
    "growth": ("Growth", ["growth"]),
    "revops": ("RevOps / GTM", ["revops", "revenue operations", "rev ops", "sales operations",
                                "gtm", "go-to-market", "revenue"]),
    "engineering": ("Engineering / IT", ["engineering", "technology", "developer", "it ", "cto"]),
    "product": ("Product", ["product"]),
    "design": ("Design", ["design", "creative", "ux"]),
    "content": ("Content", ["content", "editorial", "editor", "copy"]),
    "operations": ("Operations", ["operations", "coo"]),
    "people": ("People / HR / Talent", ["people", "talent", "recruit", "hr ", "human resources"]),
    "finance": ("Finance", ["finance", "cfo", "accounting"]),
    "customer": ("Customer success", ["customer success", "customer experience", "support"]),
}

# Sources that only LOOK UP companies other finders found (never find companies themselves): on in
# a new profile. Every finder (directories, job boards, filings, lists) is switched on by you.
HELPERS = ("tavily", "company_pages")


def finders_on(profile: dict) -> list[str]:
    """The finders this profile uses to FIND companies (not the two helpers), plus whether it has
    lists read by Claude or paste sources."""
    on = [k for k, v in (profile.get("sources") or {}).items() if v and k not in HELPERS]
    if profile.get("paste_sources"):
        on.append("paste_sources")
    return on


# How many new people one press of "Find new people" adds, unless the profile says otherwise.
PEOPLE_PER_RUN = 10

# ---- Goal presets -------------------------------------------------------------------
# Each preset turns some signals on and picks the usual seniority and functions. You then
# add your company types (or let the Define ICP page fill them from plain English).


def _signals(*on: str) -> dict:
    """All known signals, with only the named ones switched on."""
    return {k: {"use": k in on, **v} for k, v in SIGNAL_DEFAULTS.items()}


PRESETS = {
    "job_seeker": {
        "label": "Job seeker",
        "help": "Meet founders and hiring managers at companies that are growing or hiring for your role.",
        "signals": _signals("funding", "hiring", "founder_posts", "news", "job_ad_search"),
        "seniority": ["owner", "founder", "ceo", "vp", "head"],
        "functions": [],          # the area you work in, e.g. sales, engineering
        "hiring_keywords": [],    # the jobs you want, e.g. "revops", "data analyst"
        "decision_maker_titles": ["Co-founder", "Hiring Manager", "Managing Director"],   # also decision makers (editable on Define ICP)
    },
    "service_provider": {
        "label": "Service provider (SEO, marketing, dev, design)",
        "help": "Meet owners who need your service: new funding, new launches, hiring for what you do.",
        "signals": _signals("funding", "hiring", "new_service", "client_win", "news", "founder_posts",
                            "new_location", "incorporated", "director_change", "website_change"),
        "seniority": ["owner", "founder", "ceo", "vp", "head"],
        "functions": ["marketing", "growth"],
        "hiring_keywords": [],    # roles your service replaces, e.g. "seo", "web developer"
        "decision_maker_titles": ["Co-founder", "Practice Owner", "Principal", "Managing Partner", "Partner", "Managing Director"],   # also decision makers (editable on Define ICP)
    },
    "writer_creator": {
        "label": "Writer / creator",
        "help": "Meet founders who post, speak and launch, and teams that need content.",
        "signals": _signals("founder_posts", "news", "new_service", "funding"),
        "seniority": ["owner", "founder", "ceo", "head", "director"],
        "functions": ["content", "marketing"],
        "hiring_keywords": ["content", "copywriter", "writer", "editor"],
        "decision_maker_titles": ["Co-founder", "Editor in Chief", "Publisher"],   # also decision makers (editable on Define ICP)
    },
    "custom": {
        "label": "Custom",
        "help": "Start with every signal on and set everything yourself.",
        "signals": _signals(*[k for k in SIGNAL_DEFAULTS if k != "web_mention"]),  # needs your phrase
        "seniority": ["owner", "founder", "ceo"],
        "functions": [],
        "hiring_keywords": [],
        "decision_maker_titles": ["Co-founder", "Managing Director"],   # also decision makers (editable on Define ICP)
    },
}


def new_profile(goal: str, name: str, description: str = "") -> dict:
    """A fresh profile from a goal preset. Add company types before using it."""
    preset = PRESETS[goal]
    return {
        "name": name,
        "goal": goal,
        "description": description,
        "about_me": about_me.empty(),   # six short fields about you, so ice breakers fit you (gtm/about_me.py)
        "company_types": [],
        "seniority": list(preset["seniority"]),
        "functions": list(preset["functions"]),
        "hiring_keywords": list(preset["hiring_keywords"]),
        "exclusions": [],
        "max_people_per_company": 2,   # decision makers kept per company, best title first
        # Extra titles that also count (whole words, any case): the goal preset's usual ones.
        "decision_maker_titles": list(preset.get("decision_maker_titles") or []),
        "people_per_run": PEOPLE_PER_RUN,   # new people one press of "Find new people" adds
        "signals": copy.deepcopy(preset["signals"]),
        "web_phrases": [],        # for the "web mention" signal, e.g. "now accepting new patients"
        # Finders are chosen on purpose (Sources: Discover sources, or Define ICP): a new profile starts
        # with only the two helpers that look up the companies it finds.
        "sources": {k: k in HELPERS for k in SOURCES},
        # Claude's one-line reasons for each signal and source, and ideas not in the library yet.
        "ai_notes": {"signals": {}, "sources": {}, "ideas": []},
    }


def new_company_type(key: str, label: str, person_label: str = "") -> dict:
    """One kind of company you target, with every standard company filter.
    Empty lists and None mean "no limit"."""
    return {
        "key": key, "label": label, "person_label": person_label or f"{label} decision maker",
        "business_type": "other",       # startup | agency | local | ecommerce | other (see library)
        "keywords": [],                 # type / industry words, e.g. "clay agency", "saas"
        "regions": [],                  # countries or regions (e.g. "Nordics"); empty = anywhere
        "headcount_min": None,
        "headcount_max": None,
        "include_unknown_size": True,   # keep companies whose size we could not find
        "include_unknown_country": False,   # keep companies whose country we could not find (scored lower)
        "funding_stages": list(FUNDING_STAGES),
        "raised_within_months": None,   # e.g. 6 = only companies that raised in the last 6 months
        "hiring_now": False,            # True = only companies with an open, fresh job ad
        "founded_from": None,           # year, e.g. 2018
        "founded_to": None,
        "tech_stack": [],               # e.g. ["HubSpot"]; any of them counts
        "osm_tags": [],                 # OpenStreetMap tags for local businesses, e.g. "amenity=dentist"
    }


def with_defaults(profile: dict) -> dict:
    """Fill anything missing (an older or hand-written file still works)."""
    p = new_profile(profile.get("goal") if profile.get("goal") in PRESETS else "custom",
                    profile.get("name") or "Unnamed profile")
    p.update({k: v for k, v in profile.items() if v is not None})
    # A profile saved before the preset titles existed keeps its own (none): nothing changes by surprise.
    if "decision_maker_titles" not in profile:
        p["decision_maker_titles"] = []
    p["company_types"] = [{**new_company_type(t.get("key", ""), t.get("label", "")), **t}
                          for t in p.get("company_types") or []]
    # Missing signals or sources are added switched OFF, so nothing turns on by surprise.
    p["signals"] = {k: {"use": False, **SIGNAL_DEFAULTS[k], **(p["signals"].get(k) or {})}
                    for k in SIGNAL_DEFAULTS}
    p["about_me"] = about_me.normalize(p.get("about_me"))   # an older single box -> "What I do"
    # CEO used to be part of "C-level": an older profile that chose C-level keeps its CEOs.
    if "c_level" in p["seniority"] and "ceo" not in p["seniority"]:
        p["seniority"] = [x for x in p["seniority"] if x != "c_level"] + ["ceo", "c_level"]
    # Finders (sources): only the ones the file switches on run. One that is not listed never runs.
    chosen = profile.get("sources") or {}
    p["sources"] = {k: bool(chosen.get(k, False)) for k in SOURCES}
    return p


def _whole_number(value) -> bool:
    return value is None or (isinstance(value, int) and not isinstance(value, bool) and value >= 1)


def problems(profile: dict) -> list[str]:
    """Everything wrong with a profile, in plain words. An empty list means it is fine."""
    out = []
    if not str(profile.get("name") or "").strip():
        out.append("The profile needs a name.")
    if profile.get("goal") not in PRESETS:
        out.append(f"Goal must be one of: {', '.join(PRESETS)}.")
    types = profile.get("company_types") or []
    if not types:
        out.append("Add at least one company type (who you want to meet).")
    keys = [t.get("key") for t in types]
    for t in types:
        key = t.get("key") or ""
        name = t.get("label") or key
        if not re.fullmatch(r"[a-z0-9_]+", key):
            out.append(f"Company type key '{key}' must be lowercase letters, numbers or _.")
        if keys.count(key) > 1:
            out.append(f"Company type key '{key}' is used twice.")
        if not t.get("label"):
            out.append(f"Company type '{key}' needs a label.")
        if not t.get("keywords"):
            out.append(f"{name}: add at least one type / industry keyword.")
        for field in ("headcount_min", "headcount_max", "raised_within_months", "founded_from", "founded_to"):
            if not _whole_number(t.get(field)):
                out.append(f"{name}: {field} must be a whole number or empty.")
        if _whole_number(t.get("headcount_min")) and _whole_number(t.get("headcount_max")) and \
                (t.get("headcount_min") or 0) > (t.get("headcount_max") or 10**9):
            out.append(f"{name}: the smallest headcount is bigger than the biggest.")
        bad = [f for f in t.get("funding_stages") or [] if f not in FUNDING_STAGES]
        if bad:
            out.append(f"{name}: unknown funding stage {', '.join(bad)}.")
        if not t.get("funding_stages"):
            out.append(f"{name}: pick at least one funding stage.")
        if t.get("business_type", "other") not in BUSINESS_TYPES:
            out.append(f"{name}: business type must be one of {', '.join(BUSINESS_TYPES)}.")
        for tag in t.get("osm_tags") or []:
            if not re.fullmatch(r"[a-z_:]+=[a-z0-9_;:-]+", str(tag)):
                out.append(f"{name}: map tag '{tag}' must look like amenity=dentist.")
    bad = [x for x in profile.get("seniority") or [] if x not in SENIORITY]
    if bad:
        out.append(f"Unknown seniority {', '.join(bad)}. Known: {', '.join(SENIORITY)}.")
    if not profile.get("seniority"):
        out.append("Pick at least one seniority (e.g. Founder).")
    cap = profile.get("max_people_per_company", 2)
    if not (isinstance(cap, int) and not isinstance(cap, bool) and 1 <= cap <= 20):
        out.append("max_people_per_company must be a whole number from 1 to 20.")
    per_run = profile.get("people_per_run", PEOPLE_PER_RUN)
    if not (isinstance(per_run, int) and not isinstance(per_run, bool) and 1 <= per_run <= 50):
        out.append("people_per_run must be a whole number from 1 to 50.")
    extra = profile.get("decision_maker_titles") or []
    if not isinstance(extra, list) or any(not str(x).strip() or len(str(x)) > 40 for x in extra):
        out.append("decision_maker_titles must be a list of short job titles, e.g. Partner.")
    bad = [x for x in profile.get("functions") or [] if x not in FUNCTIONS]
    if bad:
        out.append(f"Unknown function {', '.join(bad)}. Known: {', '.join(FUNCTIONS)}.")
    signals = profile.get("signals") or {}
    for kind, s in signals.items():
        if kind not in SIGNAL_DEFAULTS:
            out.append(f"Unknown signal '{kind}'. Known: {', '.join(SIGNAL_DEFAULTS)}.")
            continue
        if not isinstance(s.get("fresh_days"), int) or s["fresh_days"] < 1:
            out.append(f"Signal '{kind}': fresh_days must be a whole number of days.")
        if not isinstance(s.get("points"), int) or not 0 <= s["points"] <= 60:
            out.append(f"Signal '{kind}': points must be between 0 and 60.")
    if not any(s.get("use") for s in signals.values()):
        out.append("Switch on at least one signal.")
    if (signals.get("web_mention") or {}).get("use") and not profile.get("web_phrases"):
        out.append("Web mention is on: add at least one phrase to look for (or switch it off).")
    for key in profile.get("sources") or {}:
        if key not in SOURCES:
            out.append(f"Unknown source '{key}'. Known: {', '.join(SOURCES)}.")
    return out


# ---- Files: save, load, list, choose the active one ---------------------------------

def file_name(name: str) -> str:
    """'GTM agencies & US SaaS' -> 'gtm-agencies-us-saas.yaml'"""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return f"{slug or 'profile'}.yaml"


# The shipped example (profiles/example.yaml) is a TEMPLATE: "+ New profile" on Define ICP can
# start from a copy of it, but it is not a workspace of its own (not in the switcher).
TEMPLATE_FILE = "example.yaml"


def list_profiles(folder: Path | None = None, include_archived: bool = False,
                  include_template: bool = False) -> list[dict]:
    """Every saved profile (your workspaces), sorted by name. Archived ones and the template
    only if asked for."""
    folder = Path(folder or PROFILES_DIR)   # read when called, so tests can swap it
    found = (load(f.name, folder) for f in folder.glob("*.yaml")
             if include_template or f.name != TEMPLATE_FILE)
    return sorted((p for p in found if include_archived or not p.get("archived")), key=lambda p: p["name"].lower())


def from_template(folder: Path | None = None) -> dict | None:
    """A new, unsaved profile copied from the template (its filters, signals, finders), with no
    name, file or id, so saving it makes a new, empty workspace. None if there is no template."""
    folder = Path(folder or PROFILES_DIR)
    if not (folder / TEMPLATE_FILE).exists():
        return None
    p = load(TEMPLATE_FILE, folder)
    for key in ("file", "id", "archived"):
        p.pop(key, None)
    p["name"] = ""
    return p


_cache: dict = {}   # path -> (file's change time and size, the profile read from it)


def load(file: str, folder: Path | None = None) -> dict:
    """Read a profile. The file is only read again when it changes (pages ask for the active
    profile many times per click), and every caller gets its own copy to change freely."""
    folder = Path(folder or PROFILES_DIR)   # read when called, so tests can swap it
    path = folder / file
    stamp = (path.stat().st_mtime_ns, path.stat().st_size)
    cached = _cache.get(str(path))
    if not cached or cached[0] != stamp:
        with open(path, encoding="utf-8") as f:
            p = with_defaults(yaml.safe_load(f) or {})
        p["file"] = file
        p["id"] = str(p.get("id") or Path(file).stem)   # the workspace id (see the top of this file)
        cached = _cache[str(path)] = (stamp, p)
    return copy.deepcopy(cached[1])


def save(profile: dict, folder: Path | None = None) -> str:
    """Save a profile (refused if it has problems). Returns its file name."""
    folder = Path(folder or PROFILES_DIR)   # read when called, so tests can swap it
    issues = problems(profile)
    if issues:
        raise ValueError("Cannot save this profile:\n- " + "\n- ".join(issues))
    folder.mkdir(exist_ok=True)
    file = profile.get("file") or file_name(profile["name"])
    # The id goes first in the file and never changes, so the profile keeps its data.
    data = {"id": profile.get("id") or Path(file).stem,
            **{k: v for k, v in profile.items() if k not in ("file", "id")}}
    with open(folder / file, "w", encoding="utf-8") as f:
        f.write("# My GTM ICP profile. Edit on the Define ICP page or by hand (see HOW_IT_WORKS.md).\n")
        yaml.safe_dump(data, f, sort_keys=False, allow_unicode=True, width=100)
    return file


def active_file(folder: Path | None = None) -> str | None:
    """The file name of the active profile (the first saved one if none is chosen)."""
    folder = Path(folder or PROFILES_DIR)   # read when called, so tests can swap it
    chosen = folder / ACTIVE_FILE
    if chosen.exists():
        name = chosen.read_text(encoding="utf-8").strip()
        if (folder / name).exists():
            return name
    files = [p["file"] for p in list_profiles(folder)]   # never an archived one or the template
    return files[0] if files else None


def set_active(file: str, folder: Path | None = None) -> None:
    folder = Path(folder or PROFILES_DIR)   # read when called, so tests can swap it
    if not (folder / file).exists():
        raise FileNotFoundError(f"No profile called {file} in {folder}")
    (folder / ACTIVE_FILE).write_text(file + "\n", encoding="utf-8")


def active(folder: Path | None = None) -> dict:
    """The profile in use. Without any saved profile, an empty Custom one (so pages still open)."""
    folder = Path(folder or PROFILES_DIR)   # read when called, so tests can swap it
    file = active_file(folder)
    return load(file, folder) if file else {**new_profile("custom", "No profile yet"), "id": NO_PROFILE}


# The workspace id used when no profile is saved yet (it never has any data).
NO_PROFILE = "no-profile-yet"
# Where companies wait when a split could not sort them clearly: the "Check these" list on
# the People page, where you pick their profile by hand (see gtm/split.py).
CHECK_THESE = "check-these"


def active_id(folder: Path | None = None) -> str:
    """The id of the profile in use: the workspace every page and command works in."""
    return active(folder)["id"]


def id_of(profile: dict) -> str:
    """A profile's workspace id: the one in its file, else its file name without .yaml
    (a profile not saved yet gets the file name it will be saved under)."""
    return str(profile.get("id") or Path(profile.get("file") or file_name(profile["name"])).stem)


# ---- Small helpers the pages and the engine use -------------------------------------

# Every preset's titles, as suggestions on the Define ICP page.
SUGGESTED_TITLES = sorted({t for p in PRESETS.values() for t in p.get("decision_maker_titles") or []})


def plural(word: str) -> str:
    """'Agency' -> 'agencies'; 'Dental clinic' -> 'dental clinics'; 'Company' -> 'companies'."""
    w = word.strip().lower()
    return w[:-1] + "ies" if w.endswith("y") and w[-2:-1] not in "aeiou" else w if w.endswith("s") else w + "s"


def kinds_label(profile: dict) -> str:
    """What this profile's companies are called in a sentence: 'agencies' (one company type),
    else 'companies'. Taken from the profile, so the wording fits any niche."""
    types = profile.get("company_types") or []
    return plural(types[0]["label"]) if len(types) == 1 and types[0].get("label") else "companies"


def search_titles(profile: dict, limit: int = 7) -> list[str]:
    """The titles a LinkedIn search for this profile's decision makers looks for, best first: the
    top levels it chose (owner, founder, CEO), then its own decision_maker_titles ("Practice
    Owner"), then its other levels (VP, head...)."""
    words = {"owner": "owner", "founder": "founder", "ceo": "CEO", "c_level": "chief", "vp": "VP", "head": "head",
             "director": "director", "manager": "manager"}
    chosen = [s for s in profile.get("seniority") or [] if s in words]
    out = [words[s] for s in chosen if s in ("owner", "founder", "ceo")]
    out += [t for t in profile.get("decision_maker_titles") or [] if t.lower() not in (x.lower() for x in out)]
    out += [words[s] for s in chosen if s not in ("owner", "founder", "ceo")]
    return out[:limit] or ["founder", "owner", "CEO"]


def keyword_words(profile: dict) -> set[str]:
    """Every word of the profile's type keywords ('dental clinic' -> dental, clinic): a directory
    entry using one of them is a company, not a person (match.solo_person)."""
    return {w for t in profile.get("company_types") or [] for k in t.get("keywords") or [] for w in k.lower().split()}


def company_type(profile: dict, key: str | None) -> dict | None:
    return next((t for t in profile["company_types"] if t["key"] == key), None)


def type_label(profile: dict, key: str | None, person: bool = False) -> str:
    """'agency' -> 'Agency' (or 'Agency owner' for a person). Unknown keys are shown as they are."""
    t = company_type(profile, key)
    if t:
        return t["person_label"] if person else t["label"]
    return (key or "").replace("_", " ").capitalize()


def keyword_hits(t: dict, text: str | None) -> int:
    """How many of a company type's keywords appear in a text (whole words, any case)."""
    words = (text or "").lower()
    return sum(1 for k in t["keywords"] if re.search(rf"(?<![a-z0-9]){re.escape(k.lower())}(?![a-z0-9])", words))


def best_type(profile: dict, text: str | None) -> str | None:
    """The company type whose keywords appear most often in the text, or None if none do."""
    hits = [(keyword_hits(t, text), -i, t["key"]) for i, t in enumerate(profile["company_types"])]
    hits = [h for h in hits if h[0] > 0]
    return max(hits)[2] if hits else None


def guess_company_type(profile: dict, text: str | None) -> str:
    """Our own guess for an imported company (stored as low confidence): the best keyword
    match, else the LAST type (list the most general one last)."""
    types = profile["company_types"]
    return best_type(profile, text) or (types[-1]["key"] if types else "")


def region_terms(profile: dict) -> list[str] | None:
    """Words for every target region (e.g. for filtering funding news).
    None means "any country", because at least one company type has no region limit."""
    terms = []
    for t in profile["company_types"]:
        if not t["regions"]:
            return None
        for region in t["regions"]:
            terms += [a for a in clean.country_aliases(region) if a not in terms]
    return terms


def signals_on(profile: dict) -> dict:
    """Only the signals this profile counts: kind -> {fresh_days, points}."""
    return {k: s for k, s in profile["signals"].items() if s["use"]}


def source_on(profile: dict, key: str) -> bool:
    return bool(profile["sources"].get(key))
