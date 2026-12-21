"""Funding news from free RSS feeds. We parse headlines like
'Acme raises $5M seed to ...' into a company name, amount and round."""
import re
from dataclasses import dataclass

import feedparser

VERBS = r"(?:raises|raised|lands|secures|bags|closes|nabs|snags|gets|scores|picks up|announces)"
HEADLINE = re.compile(
    rf"^(?:[A-Z][\w'&.-]*(?:\s[A-Z][\w'&.-]*)*['’]s\s)?"   # optional "UAE's " / "London's "
    rf"(?P<company>[^,:;]+?)\s{VERBS}\s(?:a\s|an\s|its\s)?"
    rf"(?P<amount>(?:US)?[$€£]\s?[\d.,]+\s?(?:[MBK]|mn|m|bn|million|billion)?|AED\s?[\d.,]+\s?(?:m|mn|million)?)",
    re.IGNORECASE,
)
ROUND = re.compile(r"\b(pre-seed|seed\+?|series [a-e]|bridge|growth round)\b", re.IGNORECASE)


@dataclass
class FundingItem:
    company: str
    amount: str
    round: str
    headline: str
    summary: str
    url: str
    published: str
    source: str


def parse_headline(title: str):
    m = HEADLINE.search(title.strip())
    if not m:
        return None
    company = m.group("company").strip().strip('"“”')
    # Drop leading descriptors like "AI startup Acme" -> "Acme"
    company = re.sub(r"^(?:.*\b(?:startup|platform|company|fintech|insurtech|firm|provider|maker)\s)", "", company)
    rnd = ROUND.search(title)
    return company, m.group("amount").strip(), (rnd.group(1).title() if rnd else "")


def parse_feed(feed_text_or_url: str, source: str = "") -> list[FundingItem]:
    parsed = feedparser.parse(feed_text_or_url)
    items = []
    for e in parsed.entries:
        title = e.get("title", "")
        hit = parse_headline(title)
        if not hit:
            continue
        company, amount, rnd = hit
        summary = re.sub(r"<[^>]+>", "", e.get("summary", ""))[:600]
        items.append(FundingItem(company, amount, rnd, title, summary, e.get("link", ""),
                                 (e.get("published") or e.get("updated") or "")[:16],
                                 source or parsed.feed.get("title", "")))
    return items


def in_target_region(item: FundingItem, regions: list[str]) -> bool:
    text = f"{item.headline} {item.summary}".lower()
    return any(re.search(rf"\b{re.escape(r.lower())}\b", text) for r in regions)


def early_stage(item: FundingItem) -> bool:
    """Seed to Series A is where a 20-100 person team usually is."""
    r = item.round.lower()
    return r == "" or r.startswith(("pre-seed", "seed", "series a"))
