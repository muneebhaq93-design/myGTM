"""Free sources the engine reads. Each source module turns what it finds into Leads:
one company, plus any people and dated signals the same source gives.

The engine (gtm/engine.py) then checks each lead against your ICP profile, saves the ones
that fit, and scores them. Sources never decide who fits; they only report what they saw.
"""
from dataclasses import dataclass, field


@dataclass
class Person:
    name: str
    title: str
    source_url: str        # where we saw this person (never a linkedin.com page we opened)


@dataclass
class Signal:
    kind: str              # a key of db.SIGNAL_KINDS
    title: str
    url: str
    date: str              # YYYY-MM-DD from the source itself; no real date = no signal
    detail: str = ""
    confidence: str = "medium"   # "high" for official records (SEC filings, job boards)


@dataclass
class Lead:
    name: str
    source: str            # which source found it, e.g. "yc"
    source_url: str        # the page or record it came from
    website: str = ""
    country: str = ""      # a country or a location text, e.g. "London, United Kingdom"
    headcount: str = ""
    what_they_do: str = ""
    founded_year: int | None = None
    funding_status: str = ""     # "funded", "bootstrapped" or "" (unknown)
    last_funding: str = ""
    tech_stack: str = ""
    company_type: str = ""       # set when the source already knows it (e.g. an OpenStreetMap search for one type)
    people: list[Person] = field(default_factory=list)
    signals: list[Signal] = field(default_factory=list)
    extra: dict = field(default_factory=dict)   # source-specific ids (YC page, Companies House number...)

    def as_company(self) -> dict:
        """The lead in the same shape as a row of the companies table (for the match rules)."""
        return {"name": self.name, "website": self.website, "country": self.country,
                "headcount": self.headcount, "what_they_do": self.what_they_do,
                "founded_year": self.founded_year, "funding_status": self.funding_status or "unknown",
                "last_funding": self.last_funding, "tech_stack": self.tech_stack,
                "company_type": self.company_type or None}


class SkipSource(Exception):
    """Raised when a source cannot run (for example its free key is missing). The message
    says why in plain words; the engine prints it and carries on with the other sources."""
