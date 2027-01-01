"""The engine's rules, in plain code (no AI), all driven by the active ICP profile.

  company_type_for(profile, company)     which of the profile's company types it is (or None)
  business_type_of(company, source)      what kind of business it clearly is (startup, agency...)
  wrong_group(profile, company, source)  why it belongs to another group (None = it may fit)
  fit_problems(type, company, signals)   why a company does NOT fit that type ([] = it fits)
  seniority_of(title)                    'Head of Sales' -> 'head'
  is_decision_maker(profile, title)      only these people are ever added
  freshness(profile, signal, today)      1.0 (brand new) .. 0.5 (end of its window), None = too old
  score(profile, company, signals, ...)  0-100
  best_signal(profile, signals, today)   the signal that becomes "why now"

A "company" here is a plain dict with the columns of the companies table (name, country,
headcount, funding_status, last_funding, founded_year, tech_stack, what_they_do...).
A "signal" is a dict with kind, title, url, signal_date and confidence.
"""
import re
from datetime import date

from . import clean, library, profiles

# ---- Score weights -------------------------------------------------------------------
FIT_POINTS = 25          # passes every filter of a company type
KNOWN_SIZE_POINTS = 5    # ...and its size is known (unknown size scores a bit lower)
UNKNOWN_COUNTRY_POINTS = -10   # kept although its country is unknown ("include unknown country")
EXTRA_SIGNAL_POINTS = 5  # each extra fresh signal, up to two
LOW_CONFIDENCE = 0.5     # a low-confidence signal counts half


def _today(today) -> date:
    return date.fromisoformat(today) if isinstance(today, str) else (today or date.today())


def _days_old(signal_date: str | None, today) -> int | None:
    """Days between a signal's date and today; None if it has no real date."""
    try:
        return (_today(today) - date.fromisoformat((signal_date or "")[:10])).days
    except ValueError:
        return None


# ---- Companies ------------------------------------------------------------------------

def company_text(company: dict) -> str:
    return " ".join(str(company.get(k) or "") for k in ("name", "what_they_do", "industry", "tech_stack"))


def company_type_for(profile: dict, company: dict) -> dict | None:
    """The profile's company type for this company: the one already stored, else the best
    keyword match. None means it matches none of your types."""
    key = company.get("company_type")
    t = profiles.company_type(profile, key)
    if t:
        return t
    return profiles.company_type(profile, profiles.best_type(profile, company_text(company)))


# ---- Wrong group: e.g. a SaaS company found for an agency profile ----------------------

def _word_hits(words: list[str], text: str) -> list[str]:
    return [w for w in words if re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", text)]


def plural(business_type: str) -> str:
    """'startup' -> 'startups / SaaS companies', for plain sentences."""
    return {"startup": "startups / SaaS companies", "agency": "agencies and service businesses",
            "local": "local businesses", "ecommerce": "online shops"}.get(business_type, "other businesses")


def business_type_of(company: dict, source: str = "") -> tuple[str | None, str]:
    """What kind of business a company CLEARLY is, and how we know, in plain words.
    1. A source that only lists one kind settles it (the YC list only has startups).
    2. Otherwise the words it uses about itself (library.BUSINESS_WORDS) must point one way:
       the top kind needs at least twice the hits of any other ("a SaaS platform for agencies"
       is a startup; "an agency that builds SaaS" is not clear).
    (None, "") = not clear, so the normal filters decide."""
    fits = (library.SOURCES.get(source) or {}).get("fits") or []
    if len(fits) == 1:
        return fits[0], f"found in {library.SOURCES[source]['name']}, which only lists {plural(fits[0])}"
    text = " ".join(str(company.get(k) or "") for k in ("name", "what_they_do", "industry")).lower()
    hits = sorted(((len(found), kind, found) for kind, words in library.BUSINESS_WORDS.items()
                   if (found := _word_hits(words, text))), reverse=True)
    if not hits:
        return None, ""
    top, kind, found = hits[0]
    second = hits[1][0] if len(hits) > 1 else 0
    if top >= 2 * second:
        return kind, "it describes itself with " + ", ".join(f"'{w}'" for w in found[:3])
    return None, ""


def wrong_group(profile: dict, company: dict, source: str = "") -> str | None:
    """Why this company clearly belongs to ANOTHER group than this profile, or None.
    The profile's groups are the business types of its company types; a profile with an
    "other" type takes any kind, so nothing is ever wrong there."""
    wanted = {t.get("business_type") or "other" for t in profile["company_types"]}
    if not wanted or "other" in wanted:
        return None
    kind, why = business_type_of(company, source)
    if kind is None or kind in wanted:
        return None
    label = lambda k: library.BUSINESS_TYPES.get(k, k)
    return (f"looks like {label(kind)} ({why}); this profile is for "
            + " and ".join(label(k) for k in sorted(wanted)))


def headcount_number(headcount: str | None) -> tuple[int, int] | None:
    """'12' -> (12, 12); '11-50' -> (11, 50); '1001+' -> (1001, 10**6); '' -> None."""
    h = (headcount or "").strip()
    if re.fullmatch(r"\d+", h):
        return int(h), int(h)
    m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", h)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.fullmatch(r"(\d+)\+", h)
    return (int(m.group(1)), 10**6) if m else None


def fit_problems(profile: dict, t: dict, company: dict, signals: list[dict], today=None) -> list[str]:
    """Why this company does not fit company type t. An empty list means it fits.
    Unknown values pass, except size (that is what "include unknown size" decides)."""
    out = []
    text = company_text(company).lower()
    for word in profile["exclusions"]:
        if re.search(rf"(?<![a-z0-9]){re.escape(word.lower())}(?![a-z0-9])", text):
            out.append(f"excluded word '{word}'")
    if t["regions"]:
        if not company.get("country"):
            if not t.get("include_unknown_country"):
                out.append("country unknown")
        elif not clean.mentions_region(company["country"], t["regions"]):
            out.append(f"country {company['country']} is not in {', '.join(t['regions'])}")
    size = headcount_number(company.get("headcount"))
    if size is None:
        if not t["include_unknown_size"] and (t["headcount_min"] or t["headcount_max"]):
            out.append("size unknown")
    else:
        lo, hi = size
        # A range fits if it overlaps the wanted size ("11-50" can be 25 people).
        if t["headcount_max"] and lo > t["headcount_max"]:
            out.append(f"too big ({company['headcount']})")
        if t["headcount_min"] and hi < t["headcount_min"]:
            out.append(f"too small ({company['headcount']})")
    stage = clean.funding_stage(company.get("funding_status"), company.get("last_funding"))
    if stage not in t["funding_stages"]:
        out.append(f"funding stage {profiles.FUNDING_STAGES[stage].lower()} not wanted")
    if t["raised_within_months"]:
        days = [_days_old(s.get("signal_date"), today) for s in signals if s["kind"] == "funding"]
        if not any(d is not None and d <= t["raised_within_months"] * 31 for d in days):
            out.append(f"no funding in the last {t['raised_within_months']} months")
    if t["hiring_now"]:
        if not any(s["kind"] == "hiring" and freshness(profile, s, today) for s in signals):
            out.append("not hiring now")
    year = company.get("founded_year")
    if year and t["founded_from"] and int(year) < t["founded_from"]:
        out.append(f"founded {year}, before {t['founded_from']}")
    if year and t["founded_to"] and int(year) > t["founded_to"]:
        out.append(f"founded {year}, after {t['founded_to']}")
    if t["tech_stack"]:
        stack = (company.get("tech_stack") or "").lower()
        if not any(tool.lower() in stack for tool in t["tech_stack"]):
            out.append(f"does not use {' or '.join(t['tech_stack'])}")
    return out


# ---- People -------------------------------------------------------------------------

def _has(title: str, word: str) -> bool:
    return re.search(rf"(?<![a-z]){re.escape(word)}(?![a-z])", title) is not None


def levels_of(title: str | None) -> list[str]:
    """Every seniority level a title holds, best first: 'Co-founder & Head of GTM' ->
    ['founder', 'head']. The title must come from a source; no title = no levels."""
    t = (title or "").lower()
    return [level for level, (_, words) in profiles.SENIORITY.items() if any(_has(t, w.strip()) for w in words)]


def seniority_of(title: str | None) -> str | None:
    """'Co-founder & CEO' -> 'founder' (the best level the title holds)."""
    levels = levels_of(title)
    return levels[0] if levels else None


def _counts(profile: dict, level: str, title: str) -> bool:
    """Does this level of this title count for the profile? Owners, founders, CEOs and C-level
    (if chosen) always; VP / Head / Director / Manager (if chosen) only in one of its functions."""
    if level not in profile["seniority"]:
        return False
    if level in profiles.TOP_LEVELS or not profile["functions"]:
        return True
    t = title.lower()
    return any(_has(t, w.strip()) for f in profile["functions"] for w in profiles.FUNCTIONS[f][1])


def extra_title(profile: dict, title: str | None) -> bool:
    """Does the title hold one of the profile's decision_maker_titles (e.g. 'Partner', as a whole
    word) and no junior word ('Partner Manager' does not count)?"""
    t = (title or "").lower()
    if not t or any(_has(t, w) for w in profiles.JUNIOR_WORDS):
        return False
    return any(_has(t, str(x).strip().lower()) for x in profile.get("decision_maker_titles") or [])


def is_decision_maker(profile: dict, title: str | None) -> bool:
    """True if any level in the title counts for the profile, or it is one of the profile's own
    decision_maker_titles. No title = not a decision maker (a title is never assumed)."""
    return any(_counts(profile, level, title or "") for level in levels_of(title)) or extra_title(profile, title)


def title_rank(profile: dict, title: str | None) -> tuple:
    """Sort key, best first: the best counting level (owner, founder, CEO... in that order),
    then titles that hold more of them ('Founder & CEO' before 'Founder'). A profile's own
    decision_maker_titles ('Partner') rank just after CEO."""
    order = list(profiles.SENIORITY)
    counting = [order.index(level) for level in levels_of(title) if _counts(profile, level, title or "")]
    if extra_title(profile, title):
        counting.append(order.index("ceo") + 0.5)
    return (min(counting) if counting else len(order), -len(counting))


def is_top_level(title: str | None) -> bool:
    """Owner, founder or CEO by their own title (shown with the profile's person label)."""
    return any(level in ("owner", "founder", "ceo") for level in levels_of(title))


# ---- Signals and the score ----------------------------------------------------------

def freshness(profile: dict, signal: dict, today=None) -> float | None:
    """How fresh a signal is for this profile: 1.0 today, 0.5 at the end of its window.
    None = it does not count (signal switched off, no real date, or too old)."""
    rule = profile["signals"].get(signal["kind"])
    if not rule or not rule["use"]:
        return None
    age = _days_old(signal.get("signal_date"), today)
    # A date up to 60 days ahead (e.g. next month's YC batch) counts as brand new.
    if age is None or age < -60 or age > rule["fresh_days"]:
        return None
    return 1.0 - 0.5 * max(age, 0) / rule["fresh_days"]


def signal_points(profile: dict, signal: dict, today=None) -> float:
    f = freshness(profile, signal, today)
    if f is None:
        return 0.0
    points = profile["signals"][signal["kind"]]["points"] * f
    return points * (LOW_CONFIDENCE if signal.get("confidence") == "low" else 1)


def best_signal(profile: dict, signals: list[dict], today=None) -> dict | None:
    """The signal worth most points right now (this becomes "why now")."""
    scored = [(signal_points(profile, s, today), s.get("signal_date") or "", i, s) for i, s in enumerate(signals)]
    scored = [x for x in scored if x[0] > 0]
    return max(scored, key=lambda x: x[:3])[3] if scored else None


# Problems the engine can still solve by looking further (reading the company's pages).
UNKNOWN_YET = {"country unknown", "size unknown"}


def score(profile: dict, company: dict, signals: list[dict], today=None,
          lenient: bool = False) -> tuple[int, list[str]]:
    """0-100 and the reasons. 0 = does not fit any of your company types.
      25  fits every filter of one company type
      +5  its size is known
      +up to 60 for the best fresh signal (its points x freshness, half if low confidence)
      +5 for each other fresh signal, up to two
    lenient=True ignores a country or size that is still unknown (used before looking them up).
    """
    t = company_type_for(profile, company)
    if t is None:
        return 0, ["matches none of your company types"]
    problems = fit_problems(profile, t, company, signals, today)
    if lenient:
        problems = [p for p in problems if p not in UNKNOWN_YET]
    if problems:
        return 0, problems
    total = FIT_POINTS + (KNOWN_SIZE_POINTS if headcount_number(company.get("headcount")) else 0)
    # Kept although its country is unknown ("include unknown country"): it scores lower. Not in the
    # first check (lenient), where an unknown country only means "not looked up yet".
    if t["regions"] and not company.get("country") and not lenient:
        total += UNKNOWN_COUNTRY_POINTS
    points = sorted((signal_points(profile, s, today) for s in signals), reverse=True)
    points = [p for p in points if p > 0]
    if points:
        total += points[0] + EXTRA_SIGNAL_POINTS * min(len(points) - 1, 2)
    return min(100, round(total)), []


# Words that show a directory entry is a company, not a person ("Saltmarsh Group", "Dune Labs").
# General business words only; each profile adds the words of its own keywords (solo_person).
COMPANY_WORDS = {"agency", "group", "labs", "lab", "studio", "studios", "partners", "consulting", "consultancy",
                 "solutions", "media", "digital", "marketing", "sales", "ventures", "capital", "systems", "works",
                 "co", "inc", "llc", "ltd", "hq", "ai", "io", "global", "collective", "company", "the", "and", "&", "x",
                 "tech", "technologies", "services", "experts", "consultants", "advisors", "network", "academy",
                 "school", "hub", "club", "clinic", "clinics", "practice", "centre", "center", "care", "health",
                 "dental", "law", "legal", "firm", "shop", "store", "foods", "restaurant", "cafe", "growth"}


# Evidence in the directory's own text that the entry IS one person.
_FIRST_PERSON = re.compile(r"(?<![A-Za-z])(?:I|I'm|I’m|I've|I’ve|my)(?![A-Za-z])")
_PERSONAL_ROLE = re.compile(r"\b(?:expert|consultant|advisor|adviser|freelancer|specialist|operator|coach|strategist)\b", re.I)
_A_TEAM = re.compile(r"\b(?:we|we're|we’re|our team|our clients|agency|firm|consultancy|company|studio)\b", re.I)


def solo_person(name: str, text: str = "", extra_company_words: set[str] | frozenset = frozenset()) -> str:
    """The person's name when a directory lists a solo consultant under their own name, else ''.
    The name must look like a person's (2-3 capitalised words, no company words) AND the
    directory's text must say it is one person: they speak as "I" ("I help B2B companies..."),
    or it names a personal role (advisor, consultant, expert) and never "we", a team or an agency.
      'Pawel Nical' + "I help B2B companies scale..."   -> 'Pawel Nical'
      'Saltmarsh Grove'   + "We're a team of 80..."           -> ''   (a company with a name-like name)
      'fuelgtm.io - Esteban Lopez Bet' + "I build..."   -> 'Esteban Lopez Bet'   (after the dash)"""
    t = text or ""
    if not (_FIRST_PERSON.search(t) or (_PERSONAL_ROLE.search(t) and not _A_TEAM.search(t))):
        return ""
    for part in [name] + re.split(r"\s+[–—|-]\s+", name or "")[1:]:
        words = part.strip().split()
        if (2 <= len(words) <= 3 and all(re.fullmatch(r"[A-ZÀ-Þ][a-zà-ÿ'’-]+(?:[A-Z][a-zà-ÿ'’-]+)?", w) for w in words)
                and not (COMPANY_WORDS | set(extra_company_words)) & {w.lower() for w in words}
                and looks_like_a_name(part)):
            return part.strip()
    return ""


def solo_title(text: str) -> str:
    """A solo consultant's title, only if a source says it: 'Founder', 'Consultant' or
    'Founder/Consultant'; 'unknown' when it does not (a title is never assumed)."""
    t = (text or "").lower()
    founder = re.search(r"\bfounder\b|\bfounded\b", t)
    consultant = re.search(r"\bconsultant\b|\bconsulting\b|\bfreelance(?:r)?\b|\bindependent\b|\badvisor\b", t)
    return "Founder/Consultant" if founder and consultant else "Founder" if founder else \
        "Consultant" if consultant else "unknown"


JOB_WORDS = {"co", "founder", "founding", "engineer", "team", "ceo", "cto", "head", "director", "manager", "sales",
             "marketing", "partner", "owner", "leaders", "hiring", "careers", "about", "contact", "the", "our"}


def looks_like_a_name(name: str | None) -> bool:
    """'Jane Doe' yes; 'Founding Engineer' or 'Our Team' no. At least two words, no job words."""
    words = (name or "").lower().split()
    return 2 <= len(words) <= 4 and not JOB_WORDS & set(words)
