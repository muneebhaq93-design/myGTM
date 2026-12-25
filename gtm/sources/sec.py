"""US SEC Form D filings: companies that just raised money privately, with the names of
their executive officers. Free, official, and dated (the filing date).

The SEC asks every automated tool to give a contact email in its User-Agent, so this source
only runs when SEC_CONTACT_EMAIL is set in .env (see .env.example)."""
import re
import xml.etree.ElementTree as ET

from . import Lead, Person, Signal, SkipSource, web
from .. import env

LATEST_URL = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=D&company=&dateb="
              "&owner=include&count={count}&output=atom")
# The SEC only accepts these counts (anything else, e.g. 1, is answered with "400 Invalid count").
ALLOWED_COUNTS = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 500]
ATOM = "{http://www.w3.org/2005/Atom}"


def latest_url(count: int) -> str:
    """The URL of the newest Form D filings, with the smallest allowed count that is >= count."""
    return LATEST_URL.format(count=next((c for c in ALLOWED_COUNTS if c >= count), ALLOWED_COUNTS[-1]))
# Filings by investment funds, trusts and the like are not companies you network with.
FUND_WORDS = re.compile(r"\b(fund|funds|l\.?p\.?|lp|trust|capital partners|holdings|reit|spv|series [ivx]+)\b", re.I)
# Form D industry groups that are not operating companies you would network with: every
# Banking & Financial Services group (including pooled investment funds) and every Real Estate
# group. Only operating companies (technology, health care, business services...) become leads.
NOT_OPERATING = {
    "pooled investment fund", "commercial banking", "insurance", "investing", "investment banking",
    "other banking and financial services",                                   # banking & financial services
    "commercial", "construction", "reits and finance", "residential", "other real estate",   # real estate
}
# Names that give away a fund or a property company even when the industry says "Other".
NOT_OPERATING_NAMES = re.compile(r"\b(properties|property|realty|real estate|apartments|homes? fund|"
                                 r"investors|investment partners|opportunity zone|portfolio)\b", re.I)


def is_operating_company(industry: str, name: str = "", fund_type: str = "") -> bool:
    """False for funds, banks, insurers and property companies (by Form D industry group,
    a filled-in investment-fund type, or a name like "Oak Street Properties LLC")."""
    if fund_type or industry.strip().lower() in NOT_OPERATING or "fund" in industry.lower():
        return False
    return not (FUND_WORDS.search(name) or NOT_OPERATING_NAMES.search(name))


US_STATES = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH "
                "NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY PR".split())


def headers() -> dict:
    email = env.key("SEC_CONTACT_EMAIL")
    if not email:
        raise SkipSource("SEC Form D skipped: add SEC_CONTACT_EMAIL to .env (the SEC asks for a contact email)")
    return {"User-Agent": f"my-gtm personal research {email}"}


def parse_latest(atom_xml: str) -> list[dict]:
    """The newest Form D filings: name, filing date, index page and primary_doc.xml link.
    Funds and amendments to funds are left out."""
    root = ET.fromstring(atom_xml)
    out = []
    for e in root.iter(f"{ATOM}entry"):
        title = e.findtext(f"{ATOM}title") or ""
        summary = e.findtext(f"{ATOM}summary") or ""
        link = e.find(f"{ATOM}link")
        m = re.match(r"D(?:/A)? - (.+?) \((\d+)\)", title)
        if not m or link is None or "Item 3C" in summary or FUND_WORDS.search(m.group(1)):
            continue
        index = link.get("href", "")
        out.append({"name": m.group(1).strip(), "filed": (e.findtext(f"{ATOM}updated") or "")[:10],
                    "index_url": index, "doc_url": index.rsplit("/", 1)[0] + "/primary_doc.xml"})
    return out


def _title_case(name: str) -> str:
    return name.title() if name.isupper() or name.islower() else name


def parse_form(xml_text: str, filing: dict) -> Lead | None:
    """One Form D: the company, its executive officers and a funding signal."""
    root = ET.fromstring(xml_text)
    issuer = root.find("primaryIssuer")
    if issuer is None:
        return None
    industry = root.findtext("offeringData/industryGroup/industryGroupType") or ""
    fund_type = root.findtext("offeringData/industryGroup/investmentFundInfo/investmentFundType") or ""
    name = issuer.findtext("entityName") or filing["name"]
    if not is_operating_company(industry, name, fund_type):
        return None   # a fund, bank, insurer or property company: not someone to network with
    state = (issuer.findtext("issuerAddress/stateOrCountry") or "").strip().upper()
    city = _title_case(issuer.findtext("issuerAddress/city") or "")
    sold = root.findtext("offeringData/offeringSalesAmounts/totalAmountSold") or ""
    total = root.findtext("offeringData/offeringSalesAmounts/totalOfferingAmount") or ""
    amount = next((a for a in (sold, total) if a.isdigit() and int(a) > 0), "")
    money = f"${int(amount) / 1e6:.1f}M" if amount else "money"
    year = issuer.findtext("yearOfInc/value")
    lead = Lead(
        name=_title_case(issuer.findtext("entityName") or filing["name"]).strip(),
        source="sec_form_d", source_url=filing["index_url"],
        country=f"{city}, {state}, US" if state in US_STATES else state,
        what_they_do=f"Industry (SEC Form D): {industry}",
        founded_year=int(year) if year and year.isdigit() else None,
        funding_status="funded", last_funding=f"Raised {money} (SEC Form D, {filing['filed']})",
    )
    for p in root.iter("relatedPersonInfo"):
        roles = [r.text or "" for r in p.iter("relationship")]
        if "Executive Officer" not in roles:
            continue   # directors and promoters alone are often investors
        first = p.findtext("relatedPersonName/firstName") or ""
        last = p.findtext("relatedPersonName/lastName") or ""
        name = _title_case(f"{first} {last}".strip())
        clarification = (p.findtext("relationshipClarification") or "").strip()
        if name:
            lead.people.append(Person(name, clarification or "Executive officer", filing["index_url"]))
    if filing["filed"]:
        lead.signals.append(Signal("funding", f"Raised {money} (SEC Form D filing)", filing["index_url"],
                                   filing["filed"], detail=industry, confidence="high"))
    return lead


def fetch(http, max_filings: int = 40) -> list[Lead]:
    h = headers()
    r = web.get(http, latest_url(100), headers=h)
    r.raise_for_status()
    leads = []
    for filing in parse_latest(r.text)[:max_filings]:
        doc = web.get(http, filing["doc_url"], headers=h)
        if doc.ok:
            lead = parse_form(doc.text, filing)
            if lead:
                leads.append(lead)
    return leads
