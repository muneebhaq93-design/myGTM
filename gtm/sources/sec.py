"""US SEC Form D filings: companies that just raised money privately, with the names of
their executive officers. Free, official, and dated (the filing date).

The SEC asks every automated tool to give a contact email in its User-Agent, so this source
only runs when SEC_CONTACT_EMAIL is set in .env (see .env.example).

Where the filings come from: EDGAR's DAILY INDEX files (one per business day, every form filed
that day), which the SEC's robots.txt allows. The "latest filings" page under /cgi-bin is not
used: robots.txt disallows it. The newest days are read first until there are enough Form D
filings; a pause between requests keeps to the SEC's fair-access rules (web.HOST_DELAYS)."""
import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta

from . import Lead, Person, Signal, SkipSource, web
from .. import env

# Filings by investment funds, trusts and the like are not companies you network with.
FUND_WORDS = re.compile(r"\b(fund|funds|l\.?p\.?|lp|trust|capital partners|holdings|reit|spv|series [ivx]+|"
                        r"a series of|co-?inv\w*|opportunity [ivx0-9]+)\b", re.I)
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


DAILY_INDEX = "https://www.sec.gov/Archives/edgar/daily-index/{year}/QTR{quarter}/form.{day}.idx"
ARCHIVES = "https://www.sec.gov/Archives/"
# The folder of daily index files: one cheap page that always exists (check-keys asks for it).
DAILY_INDEX_HOME = "https://www.sec.gov/Archives/edgar/daily-index/"
# "D                Acme Software Inc.                     2168204     20261228    edgar/data/2168204/0002168204-26-000001.txt"
INDEX_LINE = re.compile(r"^(D|D/A)\s{2,}(.+?)\s{2,}(\d+)\s+(\d{8})\s+(edgar/data/\S+?/(\d{10}-\d{2}-\d{6})\.txt)\s*$")


def daily_index_url(day: date) -> str:
    return DAILY_INDEX.format(year=day.year, quarter=(day.month - 1) // 3 + 1, day=day.strftime("%Y%m%d"))


def parse_daily_index(text: str) -> list[dict]:
    """The Form D filings in one daily index file (amendments and funds left out): name, filing
    date, index page and primary_doc.xml link."""
    out = []
    for line in (text or "").splitlines():
        m = INDEX_LINE.match(line)
        if not m or m.group(1) != "D" or FUND_WORDS.search(m.group(2)):
            continue
        cik, accession, day = m.group(3), m.group(6), m.group(4)
        folder = f"{ARCHIVES}edgar/data/{cik}/{accession.replace('-', '')}/"
        out.append({"name": m.group(2).strip(), "filed": f"{day[:4]}-{day[4:6]}-{day[6:]}",
                    "index_url": f"{folder}{accession}-index.htm", "doc_url": f"{folder}primary_doc.xml"})
    return out


def latest_filings(http, h: dict, wanted: int, today: date | None = None, days_back: int = 7) -> list[dict]:
    """The newest Form D filings from the last few daily index files (today's appears only once
    the day is over; weekends have none)."""
    day, out = today or date.today(), []
    for _ in range(days_back):
        r = web.get(http, daily_index_url(day), headers=h)
        if r.ok:
            out += parse_daily_index(r.text)
            if len(out) >= wanted:
                break
        day -= timedelta(days=1)
    return out


def fetch(http, max_filings: int = 40, today: date | None = None) -> list[Lead]:
    h = headers()
    leads = []
    for filing in latest_filings(http, h, max_filings, today)[:max_filings]:
        doc = web.get(http, filing["doc_url"], headers=h)
        if doc.ok:
            lead = parse_form(doc.text, filing)
            if lead:
                leads.append(lead)
    return leads
