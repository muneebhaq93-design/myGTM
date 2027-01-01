"""One check for every reader: robots.txt, terms, anti-bot walls, feeds that are off by default,
SEC's allowed addresses, a site's pause between requests and company websites' robots.txt.
Made-up pages, temp databases, no internet."""
from datetime import date

import pytest

from gtm import db, engine, library
from gtm.sources import Lead, access, clay, sec, site, web

from test_agency_finding import FakeWeb, Page, agency_profile


def test_finders_whose_terms_forbid_it_are_recorded_with_the_clause():
    for key in ("smartlead_partners", "apollo_partners"):
        ok, why = access.source_allowed(FakeWeb(), key)
        assert not ok and why.startswith("its terms forbid automated reading:") and library.SOURCES[key]["terms_clause"] in why
    assert "community source" in library.SOURCES["yc"]["name"]
    ok, why = access.source_allowed(FakeWeb(), "instantly_experts")
    assert ok and "robots.txt allows" in why


def test_a_finder_whose_robots_txt_disallows_it_is_not_read(tmp_path):
    web_ = FakeWeb({"https://www.clay.com/robots.txt": "User-agent: *\nDisallow: /en/experts"})
    ok, why = access.source_allowed(web_, "clay_partners")
    assert not ok and "robots.txt does not allow" in why
    p = agency_profile()
    p["sources"] = {k: k == "clay_partners" for k in p["sources"]}
    out = engine.Run()
    assert engine.gather(db.connect(tmp_path / "t.db"), web_, p, {}, engine.limits({}), None, out) == []
    assert not any("/en/experts" in u for u in web_.asked)
    assert any("Clay partner directory: not read, because its robots.txt" in l for l in out.log)


def test_robots_crawl_delay_is_kept(monkeypatch):
    waited = []
    monkeypatch.setattr(web, "wait", lambda s: waited.append(s))
    monkeypatch.setattr(web, "HOST_DELAYS", {})
    monkeypatch.setattr(web, "_last", {})
    pages = FakeWeb({"https://jobs.example/robots.txt": "User-agent: *\nAllow: /\nCrawl-delay: 1",
                     "https://jobs.example/a": "a", "https://jobs.example/b": "b"})
    assert access.robots_allows(pages, "https://jobs.example/a")
    web.get(pages, "https://jobs.example/a")
    web.get(pages, "https://jobs.example/b")
    assert web.HOST_DELAYS["jobs.example"] == 1.0 and waited and 0 < waited[0] <= 1.0


def test_lever_always_gets_a_pause_between_requests():
    import importlib
    fresh = importlib.reload(web)
    try:
        assert fresh.HOST_DELAYS["api.lever.co"] == 1.0
    finally:
        importlib.reload(web)


def test_a_company_website_that_disallows_robots_is_not_read():
    pages = FakeWeb({"https://brightkeel.example/robots.txt": "User-agent: *\nDisallow: /",
                     "https://brightkeel.example": "<title>Brightkeel</title>"})
    found = site.read(pages, "https://brightkeel.example", "Brightkeel")
    assert found["blocked"] == "its robots.txt does not allow it" and found["pages"] == []
    assert pages.asked == ["https://brightkeel.example/robots.txt"]


def test_only_the_pages_robots_allows_are_read():
    pages = FakeWeb({"https://brightkeel.example/robots.txt": "User-agent: *\nDisallow: /team",
                     "https://brightkeel.example": "<title>Brightkeel</title><a href='/team'>Team</a><a href='/about'>About</a>",
                     "https://brightkeel.example/about": "<p>About us</p>",
                     "https://brightkeel.example/team": "<h3>Rosa Lindqvist</h3><p>Founder</p>"})
    found = site.read(pages, "https://brightkeel.example", "Brightkeel")
    assert "https://brightkeel.example/team" not in pages.asked and found["people"] == []


def test_feeds_whose_terms_forbid_it_are_off_by_default_with_a_note():
    from gtm.config import load_config
    feeds = {f["url"]: f for f in engine.feeds(load_config())}
    for url in ("https://techcrunch.com/category/fundraising/feed/", "https://betakit.com/feed/"):
        assert feeds[url]["on"] is False and "terms" in feeds[url]["note"]
    assert feeds["https://tech.eu/category/funding/feed/"]["on"] is True


def test_a_profile_can_switch_a_feed_on_and_robots_still_decides():
    cfg = {"funding_feeds": [{"url": "https://feed.example/off", "read": False, "note": "terms"},
                             {"url": "https://blocked.example/feed", "read": True},
                             "https://plain.example/feed"]}
    pages = FakeWeb({"https://blocked.example/robots.txt": "User-agent: *\nDisallow: /"})
    out = engine.Run()
    assert engine.feeds_on({}, cfg, pages, out) == ["https://plain.example/feed"]
    assert any("blocked.example" in l and "robots.txt does not allow" in l for l in out.log)
    assert engine.feeds_on({"feeds": {"https://feed.example/off": True}}, cfg, pages, engine.Run()) == [
        "https://feed.example/off", "https://plain.example/feed"]


INDEX = """Form Type   Company Name                                                  CIK         Date Filed  File Name
-----------------------------------------------------------------------------------------------------------
1-A              Example Vault 1, LLC                                          1956601     20261228    edgar/data/1956601/0001493152-26-058395.txt
D                Halvorsen Analytics Inc.                                      9876543     20261228    edgar/data/9876543/0009876543-26-000007.txt
D                17 Example Opportunity II a Series of Example LLC             2169922     20261228    edgar/data/2169922/0001140361-26-049653.txt
D/A              Brightkeel Software Inc                                       1111111     20261228    edgar/data/1111111/0001111111-26-000002.txt
"""


def test_sec_form_d_comes_from_the_daily_index_that_robots_allows(monkeypatch):
    monkeypatch.setattr(sec.env, "key", lambda name: "me@example.com" if name == "SEC_CONTACT_EMAIL" else "")
    filings = sec.parse_daily_index(INDEX)
    assert [(f["name"], f["filed"]) for f in filings] == [("Halvorsen Analytics Inc.", "2026-12-28")]
    assert filings[0]["doc_url"] == "https://www.sec.gov/Archives/edgar/data/9876543/000987654326000007/primary_doc.xml"
    pages = FakeWeb({sec.daily_index_url(date(2026, 12, 28)): INDEX})
    found = sec.latest_filings(pages, sec.headers(), 1, today=date(2026, 12, 29))
    assert found[0]["name"] == "Halvorsen Analytics Inc."
    assert not any("cgi-bin" in u for u in pages.asked)                 # the page robots.txt disallows
    assert pages.asked[0].endswith("form.20261229.idx") and pages.asked[1].endswith("form.20261228.idx")


def test_yc_company_pages_are_never_read_for_founders(tmp_path, monkeypatch):
    from gtm.sources import yc
    monkeypatch.setattr(yc, "founders", lambda *a, **k: pytest.fail("YC's own pages must not be read"))
    p = agency_profile()
    p["sources"]["company_pages"] = False
    lead = Lead(name="Brightkeel", source="yc", source_url="https://yc-oss.example", country="US",
                what_they_do="A Clay agency", extra={"yc_url": "https://www.ycombinator.com/companies/brightkeel"})
    engine.enrich(db.connect(tmp_path / "t.db"), FakeWeb(), p, engine.limits({}), lead, {"left": 0}, engine.Run())


def test_discover_never_offers_a_reader_for_a_site_whose_terms_forbid_it():
    from gtm import discover
    assert discover.finder_for("https://www.smartlead.ai/certified-partners") == ""
    assert discover.finder_for("https://www.apollo.io/certified-partners") == ""
    assert access.never("https://www.smartlead.ai/certified-partners") and access.never("https://betakit.com/feed/")
