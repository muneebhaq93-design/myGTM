"""Small rules that tidy raw values. Plain code, no AI, so you can always see why.

- normalize_headcount: "~30" -> "11-50" (and says whether that was a guess)
- country_from_hq:     "Manchester, UK" -> "UK"
- date rules:          check that a signal's date matches its source's date
"""
import re

# ---- Headcount ------------------------------------------------------------------

# The usual company-size ranges (the same ones LinkedIn and most data tools use).
HEADCOUNT_RANGES = [(1, 10), (11, 50), (51, 200), (201, 500), (501, 1000)]


def headcount_range(n: int) -> str:
    """Put a number into its range: 30 -> '11-50'."""
    for lo, hi in HEADCOUNT_RANGES:
        if n <= hi:
            return f"{lo}-{hi}"
    return "1001+"


def normalize_headcount(text: str | None) -> tuple[str, bool]:
    """Turn what a source said into a number or a range.
    Returns (value, guessed). guessed=True means we worked it out, so it gets low confidence.

      "12"                  -> ("12", False)      an exact number stays
      "11-50"               -> ("11-50", False)   a range stays
      "~30", "over 30"      -> ("11-50", True)    approximate number -> its range
      "Small (Series A)"    -> ("11-50", True)    "small" startup -> 11-50
      ""                    -> ("", False)        unknown stays empty
    """
    t = (text or "").strip().lower()
    if not t:
        return "", False
    if re.fullmatch(r"\d+", t):
        return t, False
    m = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", t)
    if m:
        return f"{int(m.group(1))}-{int(m.group(2))}", False
    numbers = re.findall(r"\d+", t)
    if numbers:
        return headcount_range(int(numbers[0])), True
    if "small" in t or "seed" in t or "series a" in t:
        return "11-50", True
    return "", False


# ---- Country --------------------------------------------------------------------

# Different ways of writing the same country (used to match a profile's regions).
COUNTRY_ALIASES = [
    ["US", "USA", "United States", "U.S.", "United States of America"],
    ["UK", "United Kingdom", "Britain", "England", "Scotland", "Wales"],
    ["UAE", "United Arab Emirates"],
    ["Netherlands", "The Netherlands", "Holland"],
    ["Ireland", "Republic of Ireland"],
]
# Region names that stand for several countries.
REGION_GROUPS = {
    "Nordics": ["Sweden", "Norway", "Denmark", "Finland", "Iceland"],
    "DACH": ["Germany", "Austria", "Switzerland"],
    "Benelux": ["Belgium", "Netherlands", "Luxembourg"],
    "GCC": ["UAE", "United Arab Emirates", "Saudi Arabia", "Qatar", "Kuwait", "Bahrain", "Oman"],
}
# Countries and regions offered on the Define ICP page (you can also type any other).
COMMON_REGIONS = ["US", "Canada", "UK", "Ireland", "Nordics", "DACH", "Benelux", "Germany", "France",
                  "Netherlands", "Spain", "Italy", "Sweden", "Norway", "Denmark", "Finland", "Poland",
                  "UAE", "Saudi Arabia", "GCC", "India", "Singapore", "Australia", "New Zealand",
                  "Brazil", "Mexico", "South Africa"]


def country_aliases(country: str) -> list[str]:
    """'USA' -> ['US', 'USA', 'United States', 'U.S.']; 'Nordics' -> its countries;
    an unknown country -> just itself."""
    for group, countries in REGION_GROUPS.items():
        if country.strip().lower() == group.lower():
            return countries
    for names in COUNTRY_ALIASES:
        if country.strip().lower() in (n.lower() for n in names):
            return names
    return [country.strip()]


# Two-letter country codes (ISO 3166), used to ask OpenStreetMap for one country's places.
ISO_CODES = {
    "US": "US", "Canada": "CA", "UK": "GB", "Ireland": "IE", "Netherlands": "NL", "UAE": "AE",
    "Germany": "DE", "Austria": "AT", "Switzerland": "CH", "Belgium": "BE", "Luxembourg": "LU",
    "France": "FR", "Spain": "ES", "Portugal": "PT", "Italy": "IT", "Poland": "PL",
    "Sweden": "SE", "Norway": "NO", "Denmark": "DK", "Finland": "FI", "Iceland": "IS",
    "Saudi Arabia": "SA", "Qatar": "QA", "Kuwait": "KW", "Bahrain": "BH", "Oman": "OM",
    "India": "IN", "Singapore": "SG", "Australia": "AU", "New Zealand": "NZ", "Brazil": "BR",
    "Mexico": "MX", "South Africa": "ZA",
}


def iso_codes(region: str) -> list[tuple[str, str]]:
    """'UK' -> [('UK', 'GB')]; 'Nordics' -> [('Sweden', 'SE'), ('Norway', 'NO'), ...].
    A country we have no code for gives []."""
    out = []
    for country in country_aliases(region):
        for name, code in ISO_CODES.items():
            if any(a.lower() == name.lower() for a in country_aliases(country)) and (name, code) not in out:
                out.append((name, code))
    return out


def mentions_region(text: str | None, regions: list[str]) -> str | None:
    """Does a location text name one of the regions? Returns the region it matched, or None.
    'London, England, United Kingdom' with regions [US, UK] -> 'UK'.
    Short codes like 'US' must be in capitals, so the word "us" in a sentence does not count."""
    for region in regions:
        for name in country_aliases(region):
            flags = 0 if len(name) <= 3 else re.IGNORECASE
            if re.search(rf"(?<![A-Za-z]){re.escape(name)}(?![A-Za-z])", text or "", flags):
                return region
    return None


def country_from_hq(hq: str | None) -> str:
    """'Manchester, UK' -> 'UK'; 'Dubai, UAE (free zone)' -> 'UAE'."""
    last = (hq or "").split(",")[-1]
    return re.sub(r"\(.*?\)", "", last).strip()


# ---- Dates (the signal date check) ----------------------------------------------

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


def claimed_month(title: str) -> str | None:
    """The month a signal says it happened: '$8M Series A (Dec 2026)' -> '2026-12'."""
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(20\d\d)\b", title, re.I)
    return f"{m.group(2)}-{MONTHS[m.group(1).lower()]:02d}" if m else None


def date_from_url(url: str) -> str | None:
    """Many news links contain their date: /2026/12/08/ -> '2026-12-08', /2026/06/ -> '2026-06'."""
    m = re.search(r"/(20\d\d)/(\d\d)/(\d\d)/", url) or re.search(r"/(20\d\d)(\d\d)(\d\d)\d*/", url)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.search(r"/(20\d\d)/(\d\d)/", url)
    return f"{m.group(1)}-{m.group(2)}" if m else None


def date_from_html(html: str) -> str | None:
    """The publish date most news pages put in their HTML (meta tag or structured data)."""
    m = re.search(r'(?:article:published_time|datePublished)["\']?\s*(?:content=|:)\s*["\'](20\d\d-\d\d-\d\d)', html)
    return m.group(1) if m else None


def months_apart(a: str, b: str) -> int:
    """Whole months between two dates written as 'YYYY-MM' or 'YYYY-MM-DD'."""
    ya, ma = int(a[:4]), int(a[5:7])
    yb, mb = int(b[:4]), int(b[5:7])
    return abs((ya * 12 + ma) - (yb * 12 + mb))


def check_signal_date(title: str, source_date: str | None, source_error: str = "") -> tuple[str, str]:
    """The date rule for every signal. Returns (confidence, note).

      source unreachable                 -> low
      source has no date we can read     -> low
      signal date and source date differ by more than 1 month -> low (wrong article?)
      signal has no date of its own      -> medium, we use the source's date
      dates match                        -> medium (one source; a 2nd agreeing source makes it high later)
    """
    if source_error:
        return "low", f"source not reachable ({source_error})"
    if not source_date:
        return "low", "no date found on the source"
    claim = claimed_month(title)
    if not claim:
        return "medium", f"source dated {source_date}"
    if months_apart(claim, source_date) > 1:
        return "low", f"date mismatch: signal says {claim}, source is dated {source_date}"
    return "medium", f"dates match ({source_date})"


# ---- Domains (so the same company is never added twice) ----------------------------

def domain(website: str | None) -> str | None:
    """'https://www.Acme.com/about' -> 'acme.com'. Returns None for no website."""
    w = (website or "").strip().lower()
    if not w or " " in w:
        return None
    w = re.sub(r"^[a-z]+://", "", w).split("/")[0].split("?")[0].split(":")[0]
    w = re.sub(r"^www\d?\.", "", w)
    return w if "." in w else None


# ---- Funding stage -------------------------------------------------------------------

def funding_stage(funding_status: str | None, last_funding: str | None) -> str:
    """'funded' + '$4M seed (Dec 2026)' -> 'seed'. See profiles.FUNDING_STAGES."""
    if funding_status == "bootstrapped":
        return "bootstrapped"
    text = (last_funding or "").lower()
    if funding_status != "funded" and not text:
        return "unknown"
    for stage, pattern in [("pre_seed", r"pre-?seed"), ("seed", r"\bseed"), ("series_a", r"series a\b"),
                           ("series_b", r"series b\b"), ("series_c_plus", r"series [c-z]\b|growth round")]:
        if re.search(pattern, text):
            return stage
    return "funded_other"

