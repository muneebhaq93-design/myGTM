"""Public, no-login job board APIs from Greenhouse, Lever and Ashby.

These are the same JSON feeds the companies' own careers pages use, so reading them
is low risk. We only read job titles and locations."""
import re
from dataclasses import dataclass

import requests

TIMEOUT = 20
HEADERS = {"User-Agent": "my-gtm/0.1 (personal use)"}


@dataclass
class Job:
    company_slug: str
    title: str
    location: str
    url: str
    posted: str
    source: str
    company: str = ""        # the company name the board gives (Greenhouse)
    description: str = ""    # the job text (Lever, Ashby), used to check whose board it is


def fetch_greenhouse(slug: str, session=requests) -> list[Job]:
    r = session.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
                    timeout=TIMEOUT, headers=HEADERS)
    r.raise_for_status()
    return parse_greenhouse(slug, r.json())


def parse_greenhouse(slug: str, data: dict) -> list[Job]:
    return [
        Job(slug, j.get("title", ""), (j.get("location") or {}).get("name", ""),
            # first_published = the day the job went up (updated_at changes on every edit)
            j.get("absolute_url", ""), (j.get("first_published") or j.get("updated_at") or "")[:10], "greenhouse",
            company=j.get("company_name") or "")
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
        text = " ".join(j.get(k) or "" for k in ("descriptionPlain", "openingPlain", "additionalPlain"))
        jobs.append(Job(slug, j.get("text", ""), loc, j.get("hostedUrl", ""), posted, "lever", description=text[:3000]))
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
                        (j.get("publishedAt") or "")[:10], "ashby", description=(j.get("descriptionPlain") or "")[:3000]))
    return jobs


FETCHERS = {"greenhouse": fetch_greenhouse, "lever": fetch_lever, "ashby": fetch_ashby}


def matches_role(title: str, keywords: list[str]) -> bool:
    t = title.lower()
    return any(k.lower() in t for k in keywords)


# ---- For the engine -------------------------------------------------------------------
# Job board links on a careers page tell us which board (and slug) a company uses.
BOARD_LINK = re.compile(r"(?:boards|job-boards)\.greenhouse\.io/(?:embed/job_board\?for=)?([a-z0-9_-]+)"
                        r"|jobs\.lever\.co/([a-z0-9_-]+)|jobs\.ashbyhq\.com/([a-z0-9_.-]+)", re.I)


def boards_in(page_html: str) -> list[tuple[str, str]]:
    """[('greenhouse', 'acme'), ...] for every job board linked from a page."""
    found = []
    for gh, lever, ashby in BOARD_LINK.findall(page_html or ""):
        board = ("greenhouse", gh) if gh else ("lever", lever) if lever else ("ashby", ashby)
        if board[1].lower() not in ("embed", "jobs") and board not in found:
            found.append(board)
    return found


def hiring_signals(jobs: list[Job], keywords: list[str]):
    """Open jobs whose title matches your hiring keywords, as dated signals.
    A job on the board right now is open; a job with no date makes no signal."""
    from . import Signal
    return [Signal("hiring", f"Hiring {j.title}", j.url, j.posted, detail=j.location, confidence="high")
            for j in jobs if j.posted and matches_role(j.title, keywords)]


def slug_guesses(name: str, website: str | None) -> list[str]:
    """Board names a company probably uses: 'Acme Growth' + acmegrowth.co.uk ->
    ['acmegrowth', 'acme-growth']. Most companies use their domain or name."""
    from ..clean import domain
    guesses = []
    dom = domain(website)
    if dom:
        guesses.append(dom.split(".")[0])
    words = re.findall(r"[a-z0-9]+", re.sub(r"\(.*?\)|\b(inc|ltd|llc|limited|gmbh|co)\b\.?", "",
                                           name.lower()))
    if words:
        guesses += ["".join(words), "-".join(words)]
    return [g for g in dict.fromkeys(guesses) if len(g) >= 2]


# ---- Is this board really theirs? -----------------------------------------------------------
# A guessed name can belong to someone else ("acme" on Ashby may be a different Acme), so a
# guessed board is only kept if the board itself names the company or its website.

COMPANY_WORDS = {"inc", "ltd", "llc", "limited", "gmbh", "co", "corp", "the", "plc", "llp"}


def plain(name: str) -> str:
    """'Bluefinch Partners, Inc.' -> 'bluefinch partners' (to compare company names)."""
    return " ".join(w for w in re.findall(r"[a-z0-9]+", (name or "").lower()) if w not in COMPANY_WORDS)


def greenhouse_name(slug: str, session=requests) -> str:
    """The company name on a Greenhouse board (one small call)."""
    try:
        r = session.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}", timeout=TIMEOUT, headers=HEADERS)
        return (r.json() or {}).get("name", "") if r.status_code == 200 else ""
    except Exception:
        return ""


def board_matches(name: str, website: str | None, jobs: list[Job], board_name: str = "") -> bool:
    """True if the board names our company: the board's own company name is ours (Greenhouse),
    or the job texts say our company name or our website's domain (Lever, Ashby).
    A board with no name and no jobs cannot be checked, so it is not kept."""
    from ..clean import domain
    ours, dom = plain(name), domain(website)
    names = [plain(board_name)] + [plain(j.company) for j in jobs if j.company]
    if ours and ours in names:
        return True
    # Only the job texts count: the job URLs hold the guessed name itself, so they prove nothing.
    text = " ".join(j.description for j in jobs[:10]).lower()
    if dom and dom in text:
        return True
    words = " " + " ".join(re.findall(r"[a-z0-9]+", text)) + " "
    return bool(ours) and f" {ours} " in words


def find_boards(name: str, website: str | None, session=requests, known: list | None = None,
                trusted: list | None = None, rejected: list | None = None):
    """Which public job boards this company has, with their open jobs:
    [((board, slug), [Job, ...]), ...]. A board that answers 404 does not exist.
    `trusted` boards (linked from the company's own website) are kept as they are; every other
    board (guessed, or saved earlier) is kept only if it names the company (board_matches).
    Boards that do not match are added to `rejected`, if a list is given."""
    found, tried = [], set()
    trusted = [tuple(b) for b in trusted or []]
    guesses = [(src, slug) for slug in slug_guesses(name, website) for src in FETCHERS]
    candidates = trusted + [tuple(b) for b in known or []] + guesses
    for src, slug in candidates:
        if (src, slug) in tried or any(f[0][0] == src for f in found):
            continue
        tried.add((src, slug))
        try:
            jobs = FETCHERS[src](slug, session=session)
        except Exception:
            continue   # 404 = no board with that name; other errors = try again next time
        if (src, slug) not in trusted:
            board_name = greenhouse_name(slug, session) if src == "greenhouse" and not jobs else ""
            if not board_matches(name, website, jobs, board_name):
                if rejected is not None:
                    rejected.append((src, slug))
                continue   # someone else's board with the same name
        found.append(((src, slug), jobs))
    return found

