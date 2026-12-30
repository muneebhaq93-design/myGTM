"""We never fetch LinkedIn. This only builds a Google search link you click yourself.

The link searches for the person's name in quotes, their company (cleaned, in quotes, or the
word of its web address), and the key word of their title, on LinkedIn profiles:

    "Ruth Abara" ("brightkeel revops" OR brightkeelrevops) co-founder site:linkedin.com/in

so Google finds THIS person and not someone else with a common name."""
import re
from urllib.parse import quote_plus

from .clean import domain

# Endings and extras that are not part of how a company is named on LinkedIn.
_ENDINGS = re.compile(r"(?:,?\s+(?:inc|llc|ltd|limited|corp|corporation|co|gmbh|bv|plc|pty)\.?)+\s*$", re.I)
_EXTRAS = re.compile(r"\s*\((?:yc|formerly[^)]*|[^)]*\bcompany\b[^)]*)\)|,\s*an?\s+[\w ]+\s+company$", re.I)
# The word of a title that finds the person (first match wins).
_TITLE_WORDS = ["co-founder", "founder", "ceo", "owner", "managing partner", "managing director", "partner",
                "principal", "president", "chief executive officer", "consultant"]


def clean_company(name: str) -> str:
    """'brightkeel rev.ops.' -> 'brightkeel revops'; 'Acme Software, Inc.' -> 'Acme Software';
    'The Kettle, a Brightkeel Company' -> 'The Kettle'; 'Lumenfold AI (YC)' -> 'Lumenfold AI'."""
    t = _EXTRAS.sub("", (name or "").strip())
    t = _ENDINGS.sub("", t)
    t = re.sub(r"\.(?=\w)", "", t)          # rev.ops -> revops
    return re.sub(r"\s+", " ", t.strip(" .,")).strip()


def domain_word(website: str | None) -> str:
    """'https://www.brightkeelrevops.ai/about' -> 'brightkeelrevops' ('' without a website)."""
    d = domain(website)
    return d.split(".")[0] if d else ""


def title_word(title: str | None) -> str:
    """'Co-Founder & CEO' -> 'co-founder'; 'Chief Executive Officer' -> 'ceo'; 'Head of Growth' -> ''."""
    t = (title or "").lower().replace("cofounder", "co-founder")
    for w in _TITLE_WORDS:
        if re.search(rf"(?<![a-z-]){re.escape(w)}(?![a-z])", t):
            return "ceo" if w == "chief executive officer" else w
    return ""


def search_query(person: str, company: str, website: str | None = "", title: str | None = "") -> str:
    """The Google search, as text (see the top of this file)."""
    c, w = clean_company(company), domain_word(website)
    if c.lower() == person.strip().lower():     # a solo consultant: their company is their own name
        c, w = "", ""
    who = f'"{c}"' if c else ""
    if w and w != c.lower():
        who = f"({who} OR {w})" if who else w
    parts = [f'"{person.strip()}"', who, title_word(title), "site:linkedin.com/in"]
    return " ".join(p for p in parts if p)


def search_link(person: str, company: str, website: str | None = "", title: str | None = "") -> str:
    return "https://www.google.com/search?q=" + quote_plus(search_query(person, company, website, title))


def snippet_link(title: str) -> str:
    """For a LinkedIn post we only saw as a search-result snippet: a Google search for its title
    (we never store a linkedin.com link we did not get from you)."""
    return "https://www.google.com/search?q=" + quote_plus(f'"{title[:120]}" site:linkedin.com')
