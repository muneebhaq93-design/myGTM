"""UK Companies House (free API key in .env as COMPANIES_HOUSE_API_KEY).

  search(words)      active UK companies whose name matches, with their founding date and an
                     "incorporated" signal dated by Companies House
  officers(number)   the current directors (names as "SURNAME, First") and "director change"
                     signals (a director appointed or resigned, dated by the officer record)

Only used when one of your company types targets the UK (or anywhere)."""
from . import Lead, Person, Signal, SkipSource, web
from .. import env

API = "https://api.company-information.service.gov.uk"
PUBLIC_URL = "https://find-and-update.company-information.service.gov.uk/company/{number}"


def _auth() -> tuple[str, str]:
    key = env.key("COMPANIES_HOUSE_API_KEY")
    if not key:
        raise SkipSource("Companies House skipped: add a free COMPANIES_HOUSE_API_KEY to .env")
    return key, ""   # the key is the user name, the password is empty


def parse_search(data: dict) -> list[Lead]:
    leads = []
    for c in data.get("items", []):
        if c.get("company_status") != "active" or c.get("company_type") not in (None, "ltd", "llp"):
            continue
        number = c.get("company_number", "")
        created = c.get("date_of_creation") or ""
        leads.append(Lead(
            name=(c.get("title") or "").title().replace("Ltd", "Ltd").strip(),
            source="companies_house", source_url=PUBLIC_URL.format(number=number),
            country=f"{c.get('address_snippet') or ''}, UK".strip(", "),
            what_they_do=c.get("description") or "",
            founded_year=int(created[:4]) if created[:4].isdigit() else None,
            signals=[s for s in [incorporated_signal(created, number)] if s],
            extra={"company_number": number},
        ))
    return leads


def incorporated_signal(created: str, number: str) -> Signal | None:
    """'2026-10-02' -> an "incorporated" signal dated by Companies House (an official record)."""
    if len(created or "") < 10:
        return None   # no real date = no signal
    return Signal("incorporated", f"Incorporated on {created[:10]}", PUBLIC_URL.format(number=number),
                  created[:10], confidence="high")


def search(http, words: str, limit: int = 20) -> list[Lead]:
    r = web.get(http, f"{API}/search/companies", params={"q": words, "items_per_page": limit}, auth=_auth())
    r.raise_for_status()
    return parse_search(r.json())


def parse_officers(data: dict, number: str) -> list[Person]:
    """Current directors, 'SMITH, John Paul' -> 'John Paul Smith'."""
    people = []
    for o in data.get("items", []):
        if o.get("resigned_on") or o.get("officer_role") != "director":
            continue
        surname, _, first = (o.get("name") or "").partition(",")
        name = f"{first.strip()} {surname.strip()}".strip().title()
        if name:
            people.append(Person(name, "Company director", PUBLIC_URL.format(number=number) + "/officers"))
    return people


def officer_signals(data: dict, number: str) -> list[Signal]:
    """A director appointed or resigned, dated by the officer record itself."""
    out = []
    url = PUBLIC_URL.format(number=number) + "/officers"
    for o in data.get("items", []):
        if o.get("officer_role") != "director":
            continue
        surname, _, first = (o.get("name") or "").partition(",")
        name = f"{first.strip()} {surname.strip()}".strip().title()
        if o.get("resigned_on"):
            out.append(Signal("director_change", f"Director left: {name}", url, o["resigned_on"][:10], confidence="high"))
        elif o.get("appointed_on"):
            out.append(Signal("director_change", f"New director: {name}", url, o["appointed_on"][:10],
                              confidence="high"))
    return out


def officers(http, number: str) -> tuple[list[Person], list[Signal]]:
    """The current directors and the director-change signals (one call)."""
    r = web.get(http, f"{API}/company/{number}/officers", auth=_auth())
    if not r.ok:
        return [], []
    data = r.json()
    return parse_officers(data, number), officer_signals(data, number)


def directors(http, number: str) -> list[Person]:
    return officers(http, number)[0]
