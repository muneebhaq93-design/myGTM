"""UK Companies House (free API key in .env as COMPANIES_HOUSE_API_KEY).

  search(words)      active UK companies whose name matches, with their founding date
  directors(number)  the company's current directors (names as "SURNAME, First")

Only used when one of your company types targets the UK (or anywhere)."""
from . import Lead, Person, SkipSource, web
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
            extra={"company_number": number},
        ))
    return leads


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


def directors(http, number: str) -> list[Person]:
    r = web.get(http, f"{API}/company/{number}/officers", auth=_auth())
    return parse_officers(r.json(), number) if r.ok else []
