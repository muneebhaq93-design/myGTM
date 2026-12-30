"""Agencies from a directory page YOU copied and pasted (the "Paste a directory page" box on Today).

The directory itself is NEVER opened or fetched: we only read the text you pasted. From it,
plain rules pick out company names and their own web addresses:

  - a web address (acme.com, https://www.acme.io/about) is a company's website, unless it is a
    directory, social or data site (DIRECTORY_HOSTS), an email address, or a host that appears on
    several lines with different pages (that is the directory linking to itself)
  - the company's name is the text before the address on the same line ("Acme Growth - acme.com"),
    else the nearest line above it that is not a label like "Visit website"

The companies are saved for the active profile (table pasted_leads) and handed to the engine as
leads (source "pasted"): their own websites are read, the profile's filters and the wrong-group
check decide, and the founders found join that profile's queue. A pasted company stays in
pasted_leads until the engine has saved it or put it on the didn't-fit list.
"""
import re
from datetime import date
from urllib.parse import urlparse

from . import Lead

# Sites that list or talk about companies: never a company's own website.
DIRECTORY_HOSTS = ["clutch.co", "hubspot.com", "clay.com", "g2.com", "sortlist.", "goodfirms.", "designrush.",
                   "upwork.", "fiverr.", "linkedin.com", "lnkd.in", "facebook.com", "twitter.com", "x.com",
                   "instagram.com", "youtube.com", "tiktok.com", "google.", "crunchbase.", "zoominfo.",
                   "agencycluster.", "medium.com", "substack.com", "github.com", "wikipedia.org", "apollo.io",
                   "bit.ly", "calendly.com", "capterra.", "trustpilot.", "yelp.", "glassdoor.", "indeed."]
# Endings a real web address has (so "Node.js" or "e.g." are not taken for websites).
TLDS = {"com", "io", "co", "ai", "net", "org", "agency", "uk", "ie", "nl", "se", "no", "dk", "fi", "is", "ca",
        "ae", "us", "app", "dev", "tech", "digital", "studio", "marketing", "eu", "de", "fr", "es", "au",
        "nz", "in", "sg", "group", "solutions", "consulting", "partners", "global", "xyz", "so", "gg", "me",
        "example"}   # the ending reserved for examples (the tests and demo use it)
ADDRESS = re.compile(r"(?<![@\w.-])(?:https?://)?(?:www\.)?((?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+([a-z]{2,12}))"
                     r"(?=[/\s),;|]|$)(/[^\s),;|]*)?", re.I)
LABELS = re.compile(r"^(?:visit|website|web|site|url|link|view|profile|more|learn more|contact|www)\b", re.I)
MAX_COMPANIES = 100


def _host(url: str) -> str:
    return (urlparse(url if "://" in url else f"https://{url}").hostname or "").lower().removeprefix("www.")


def _clean_name(text: str) -> str:
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[\s|•·–—:,-]+$", "", re.sub(r"^[\s|•·–—:,\-\d.)]+", "", text)).strip()
    return text if 2 <= len(text) <= 60 and len(text.split()) <= 7 and not LABELS.match(text) else ""


def _detail(line: str) -> bool:
    """A line of details, not a name: it has numbers, commas or separators ("Stockholm, Sweden ·
    12 employees", "4.9 (32 reviews)")."""
    return bool(re.search(r"[0-9,·•|]", line))


def parse(text: str) -> list[dict]:
    """[{"name": ..., "website": "https://...", "about": ...}] from pasted text, one per company,
    in page order. "about" is the detail lines between the name and the address (a location or
    size), so the company can get its country from them."""
    lines = [l.strip() for l in (text or "").splitlines()]
    found = []   # (line number, host, address, text before it)
    for i, line in enumerate(lines):
        for m in ADDRESS.finditer(line):
            if m.group(2).lower() not in TLDS:
                continue
            found.append((i, _host(m.group(1)), m.group(0), line[:m.start()]))
    # A host that the page links to on several lines with different pages = the directory itself.
    pages: dict[str, set] = {}
    for _, host, address, _ in found:
        pages.setdefault(host, set()).add(address.lower())
    out, seen = [], set()
    for i, host, address, before in found:
        if not host or host in seen or any(d in host for d in DIRECTORY_HOSTS) or len(pages[host]) >= 3:
            continue
        name, about = _clean_name(before), []
        j = i - 1
        while not name and j >= 0 and i - j <= 4:      # the nearest line above that is a name
            if lines[j] and not ADDRESS.search(lines[j]):
                if _detail(lines[j]):
                    about.insert(0, lines[j])          # a location or size: keep it as a detail
                else:
                    name = _clean_name(lines[j])
            j -= 1
        if not name:
            continue
        seen.add(host)
        out.append({"name": name, "website": f"https://{host}", "about": " · ".join(about)[:300]})
        if len(out) >= MAX_COMPANIES:
            break
    return out


def save(conn, profile_id: str, companies: list[dict]) -> int:
    """Put pasted companies in this profile's list for the engine. Returns how many were new
    (one already saved in this profile, or already pasted, is skipped)."""
    from .. import db
    added = 0
    for c in companies:
        if db.find_company(conn, profile_id, c["name"], c["website"]):
            continue
        cur = conn.execute("INSERT OR IGNORE INTO pasted_leads (profile_id, key, name, website, about, pasted_on) "
                           "VALUES (?, ?, ?, ?, ?, ?)", (profile_id, _host(c["website"]), c["name"], c["website"],
                                                         c.get("about") or "", date.today().isoformat()))
        added += cur.rowcount
    conn.commit()
    return added


def leads(conn, profile_id: str, profile: dict | None = None) -> list[Lead]:
    """The pasted companies still waiting for this profile, as leads for the engine. You pasted
    them into this profile, so each takes its company type (the one its pasted text matches best,
    else the first): a pasted page rarely says "agency". The filters and the wrong-group check
    still decide, once its own website has been read."""
    from .. import profiles as _profiles
    kind = lambda text: (_profiles.guess_company_type(profile, text) or None) if profile else None
    # The details pasted with it ("Stockholm, Sweden · 12 employees") stand in for its location;
    # its own website is read next, as for any lead.
    return [Lead(name=r["name"], source="pasted", source_url=r["website"], website=r["website"],
                 country=r["about"] or "", what_they_do=r["about"] or "", company_type=kind(r["about"]) or "")
            for r in conn.execute("SELECT * FROM pasted_leads WHERE profile_id = ? ORDER BY rowid", (profile_id,))]


def done(conn, profile_id: str) -> int:
    """Remove pasted companies the engine has dealt with (saved, or on the didn't-fit list)."""
    cur = conn.execute(
        "DELETE FROM pasted_leads WHERE profile_id = ? AND (key IN (SELECT domain FROM companies WHERE profile_id = ?) "
        "OR key IN (SELECT key FROM looked_at WHERE profile_id = ?))", (profile_id, profile_id, profile_id))
    conn.commit()
    return cur.rowcount


def waiting(conn, profile_id: str) -> int:
    return conn.execute("SELECT COUNT(*) FROM pasted_leads WHERE profile_id = ?", (profile_id,)).fetchone()[0]
