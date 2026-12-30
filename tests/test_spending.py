"""Spending credits only where they pay off: the free check before any Tavily search, news only
with a decision maker, real news only, the team-size fix and the run log. Made-up data, temp
databases, no internet, no keys."""
import pytest

from gtm import db, engine, queries
from gtm.sources import Lead, Person, Signal, clay, site, tavily

from test_agency_finding import FakeWeb, agency_profile

TODAY = "2026-12-30"


def tavily_on(monkeypatch, people_found=True):
    """A fake Tavily that counts its credits: a founder search finds one founder (or nobody)."""
    from gtm import env
    monkeypatch.setattr(env, "key", lambda name: "tvly-test" if name == "TAVILY_API_KEY" else "")
    monkeypatch.setattr(tavily, "sync_usage", lambda *a, **k: None)
    calls = []

    def fake(kind, answer):
        def search(http, conn, company, *a, **k):
            db.use_search(conn, "tavily")
            calls.append((kind, company))
            return answer() if callable(answer) else answer
        return search
    monkeypatch.setattr(tavily, "people", fake("founder", lambda: [Person("Rosa Lindqvist", "Founder", "https://x.example")]
                                                 if people_found else []))
    monkeypatch.setattr(tavily, "news", fake("news", []))
    return calls


def clay_leads(monkeypatch, places: dict[str, str]):
    """Clay partners with the given locations (read from their partner page, for free)."""
    leads = [Lead(name=n, source="clay_partners", source_url=f"https://clay.example/{n}",
                  what_they_do="Clay solutions partner. A Clay agency") for n in places]
    monkeypatch.setattr(clay, "fetch", lambda http, today=None: leads)
    monkeypatch.setattr(clay, "partner_location", lambda http, url: places[url.rsplit("/", 1)[-1]])
    p = agency_profile()
    p["sources"]["company_pages"] = False
    return p


def test_a_company_that_fails_the_free_check_costs_no_credits(tmp_path, monkeypatch):
    calls = tavily_on(monkeypatch)
    p = clay_leads(monkeypatch, {"Brightkeel": "Boston, MA", "Saltmarsh": "Berlin, Germany", "Dunefold": "Global"})
    conn = db.connect(tmp_path / "t.db")
    out = engine.run(conn, p, cfg={}, http=FakeWeb(), today=TODAY)
    assert {c for _, c in calls} == {"Brightkeel"}                 # only the one that fits was searched
    assert out.tavily_used == 2 and out.new_companies == 1 and out.not_fit == 2
    steps = {s["company"]: s for s in queries.last_run(conn, "agencies")["steps"]}
    assert steps["Saltmarsh"]["outcome"] == "rejected before spending" and steps["Saltmarsh"]["credits"] == 0
    assert "Berlin, Germany is not in" in steps["Saltmarsh"]["reason"]
    assert steps["Brightkeel"]["credits"] == 2 and steps["Brightkeel"]["outcome"] == "kept"


def test_too_big_from_the_website_is_also_rejected_before_spending(tmp_path, monkeypatch):
    calls = tavily_on(monkeypatch)
    p = clay_leads(monkeypatch, {"Brightkeel": "US"})
    p["sources"]["company_pages"] = True
    leads = clay.fetch(None)
    leads[0].website = "https://brightkeel.example"
    web = FakeWeb({"https://brightkeel.example": "<title>Brightkeel</title><p>We are 450 employees strong.</p>"})
    out = engine.run(db.connect(tmp_path / "t.db"), p, cfg={}, http=web, today=TODAY)
    assert calls == [] and out.tavily_used == 0 and out.not_fit == 1


def test_news_is_only_searched_once_there_is_a_decision_maker(tmp_path, monkeypatch):
    calls = tavily_on(monkeypatch, people_found=False)
    p = clay_leads(monkeypatch, {"Brightkeel": "US"})
    conn = db.connect(tmp_path / "t.db")
    out = engine.run(conn, p, cfg={}, http=FakeWeb(), today=TODAY)
    assert calls == [("founder", "Brightkeel")] and out.tavily_used == 1      # no news credit
    step = queries.last_run(conn, "agencies")["steps"][0]
    assert "news search skipped: no decision maker" in step["spent_on"]
    assert queries.last_run(conn, "agencies")["credits_by_kind"] == {"founder search": 1}


def test_a_founder_from_the_website_means_no_founder_search_but_news(tmp_path, monkeypatch):
    calls = tavily_on(monkeypatch)
    p = clay_leads(monkeypatch, {"Brightkeel": "US"})
    p["sources"]["company_pages"] = True
    clay.fetch(None)[0].website = "https://brightkeel.example"
    web = FakeWeb({"https://brightkeel.example": "<title>Brightkeel</title><a href='/team'>Team</a>",
                   "https://brightkeel.example/team": "<h3>Rosa Lindqvist</h3><p>Founder</p>"})
    engine.run(db.connect(tmp_path / "t.db"), p, cfg={}, http=web, today=TODAY)
    assert calls == [("news", "Brightkeel")]


@pytest.mark.parametrize("url, title, real", [
    ("https://flowvetted.example/provider/brightkeel", "Brightkeel: Clay GTM Engineering, Chicago", False),
    ("https://athon.example/blog/brightkeel-what-they-do", "What Does Brightkeel Do? Services, Reviews", False),
    ("https://rosa.example/playbooks", "GTM Playbooks — $29 One-Time Offer | Brightkeel", False),
    ("https://somecompany.example/blog/top-agencies", "Top 10 Best Clay Agencies in 2027", False),
    ("https://www.zoominfo.com/c/brightkeel/1", "Brightkeel company profile", False),
    ("https://brightkeel.example/blog/5-best-crm-tools", "5 Best CRM Tools for B2B SaaS", False),   # own list article
    ("https://techcrunch.com/2026/12/01/brightkeel-raises", "Brightkeel raises $5M seed to automate outbound", True),
    ("https://brightkeel.example/news/we-launched", "We launched our Clay service", True),         # their own site
    ("https://www.prnewswire.com/news-releases/brightkeel", "Brightkeel partners with Clay", True),
])
def test_real_news_only(url, title, real):
    assert (tavily.not_news_reason({"url": url, "title": title}, "brightkeel.example") == "") is real


def test_news_about_something_else_with_the_same_name_does_not_count():
    page = {"url": "https://encyclopedia.example/kepler", "title": "Johannes Kepler", "content": "German astronomer"}
    assert not tavily.about_company(page, "Kepler")
    story = {"url": "https://n.example/1", "title": "Kepler raises a seed round", "content": "The startup..."}
    assert tavily.about_company(story, "Kepler")
    signals = tavily.parse_news([{**story, "published_date": "2026-12-20"}, {**page, "published_date": "2026-12-20"}],
                                "Kepler")
    assert [s.title for s in signals] == ["Kepler raises a seed round"]


def test_saved_news_that_is_not_news_can_be_found_and_removed(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    cid = db.upsert_company(conn, "Brightkeel", profile_id="agencies", website="https://brightkeel.example",
                            company_type="agency")
    db.add_signal(conn, cid, "news", "Brightkeel review: pricing, pros and cons", url="https://reviews.example/b",
                  signal_date=TODAY)
    db.add_signal(conn, cid, "news", "Brightkeel raises a seed round", detail="The startup", url="https://n.example/b",
                  signal_date=TODAY)
    found = engine.not_news_signals(conn, "agencies")
    assert [s["title"] for s in found] == ["Brightkeel review: pricing, pros and cons"]
    engine.remove_signals(conn, found)
    assert [r[0] for r in conn.execute("SELECT title FROM signals")] == ["Brightkeel raises a seed round"]


@pytest.mark.parametrize("text, size", [("A team of 14 GTM engineers", "14"), ("we have 10,000 employees", "10000"),
                                        ("over 1.200 employees", "1200"), ("000 employees", ""),
                                        ("a 12-person team", "12"), ("Founded 2019. 25 employees.", "25")])
def test_team_size_never_reads_000_from_a_big_number(text, size):
    assert site.team_size(text) == size


def test_the_run_log_records_every_company_with_its_credits_and_why(tmp_path, monkeypatch):
    tavily_on(monkeypatch)
    p = clay_leads(monkeypatch, {"Brightkeel": "US", "Saltmarsh": "France"})
    conn = db.connect(tmp_path / "t.db")
    engine.run(conn, p, cfg={}, http=FakeWeb(), today=TODAY)
    run = queries.last_run(conn, "agencies")
    assert (run["looked_at"], run["kept"], run["rejected"], run["credits"], run["free_rejections"]) == (2, 1, 1, 2, 1)
    assert run["credits_by_kind"] == {"founder search": 1, "news search": 1}
    kept = next(s for s in run["steps"] if s["company"] == "Brightkeel")
    assert kept["spent_on"] == "founder search: 1 credit, 1 found; news search: 1 credit, 0 found"
    # A free re-check is logged too, but the Today summary shows the last Find new people run.
    conn.execute("INSERT INTO runs (profile_id, kind) VALUES ('agencies', 're-check')")
    conn.commit()
    assert queries.last_run(conn, "agencies")["id"] == run["id"]
