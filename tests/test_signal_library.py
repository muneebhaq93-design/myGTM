"""Part 1 of the signal library work: the library itself, Claude's ranking, the new signals and
sources, and "only what is ticked is used". No internet, no Claude, no real keys."""
import importlib
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from gtm import db, engine, icp_ai, library, profiles
from gtm.sources import Lead, Signal, companies_house, osm, tavily

ROOT = Path(__file__).parent.parent
TODAY = "2026-12-24"
DENTAL_REPLY = (ROOT / "tests" / "fixtures" / "claude_dental_reply.txt").read_text(encoding="utf-8")


class FakeHttp:
    """Answers every request with the same page and remembers what was asked."""
    def __init__(self, body=None, text=""):
        self.body, self.text, self.asked = body or {}, text, []

    def get(self, url, **kw):
        self.asked.append((url, kw))
        body, text = self.body, self.text
        return type("R", (), {"status_code": 200, "ok": True, "url": url, "text": text,
                              "json": lambda self: body, "raise_for_status": lambda self: None})()

    post = get


# ---- The library ------------------------------------------------------------------------

def test_every_library_entry_can_really_be_fetched():
    for key, entry in {**library.SIGNALS, **library.SOURCES}.items():
        module, _, func = entry["fetcher"].partition(":")
        assert callable(getattr(importlib.import_module(module), func)), f"{key}: {entry['fetcher']} is missing"
        assert entry["fits"] and set(entry["fits"]) <= set(library.BUSINESS_TYPES), key
        assert entry["description"] and entry["name"], key
    for key, s in library.SIGNALS.items():
        assert set(s["sources"]) <= set(library.SOURCES), key
        assert 1 <= s["fresh_days"] and 0 <= s["points"] <= 60
    for key in ("new_location", "incorporated", "director_change", "website_change", "job_ad_search", "web_mention"):
        assert key in library.SIGNALS and key in db.SIGNAL_KINDS
    assert "openstreetmap" in profiles.SOURCES and library.SOURCES["openstreetmap"]["key"] == "none"
    assert library.cost("web_mention") == "1 Tavily credit per phrase per run" and library.cost("hiring") == "free"


def test_the_shipped_profile_works_as_before():
    p = profiles.load("example.yaml")
    assert profiles.problems(p) == []
    assert [k for k, s in p["signals"].items() if s["use"]] == \
        ["funding", "hiring", "new_service", "client_win", "news", "founder_posts"]
    assert {k: (s["fresh_days"], s["points"]) for k, s in p["signals"].items() if s["use"]} == {
        "funding": (183, 60), "hiring": (30, 55), "new_service": (60, 35), "client_win": (60, 35),
        "news": (60, 25), "founder_posts": (60, 30)}
    # Finders added to the library later start OFF in an existing profile (nothing turns on by surprise).
    later = {"openstreetmap", "smartlead_partners", "instantly_experts", "apollo_partners", "claude_read"}
    assert not any(p["sources"][k] for k in later) and all(v for k, v in p["sources"].items() if k not in later)
    assert [t["business_type"] for t in p["company_types"]] == ["agency", "startup"]


# ---- Claude ranks the library for the ICP -------------------------------------------------

def test_claude_picks_local_signals_for_uk_dental_clinics():
    """Claude's real answer for "UK dental clinics with 5-20 staff" (saved in tests/fixtures)."""
    filters = icp_ai.parse_reply(DENTAL_REPLY)
    p = icp_ai.apply(profiles.new_profile("service_provider", "Dentists"), filters)
    assert profiles.problems(p) == []
    on = {k for k, s in p["signals"].items() if s["use"]}
    assert {"new_location", "incorporated", "director_change", "website_change"} <= on
    assert not on & {"funding", "hiring", "client_win"}
    sources_on = {k for k, v in p["sources"].items() if v}
    assert {"openstreetmap", "companies_house", "company_pages"} <= sources_on
    assert not sources_on & {"greenhouse", "lever", "ashby", "funding_rss", "sec_form_d", "yc", "hn_hiring",
                             "clay_partners", "hubspot_partners"}
    t = p["company_types"][0]
    assert t["business_type"] == "local" and "amenity=dentist" in t["osm_tags"]
    assert p["ai_notes"]["signal_order"][0] == "new_location" and p["ai_notes"]["signals"]["funding"]
    assert p["ai_notes"]["ideas"] and all(i["name"] not in library.SIGNALS for i in p["ai_notes"]["ideas"])
    assert p["web_phrases"] and p["signals"]["web_mention"]["use"]


def test_unknown_keys_from_claude_are_dropped_and_ideas_are_never_ticked():
    reply = """{"company_types": [], "signals": [{"key": "cqc_registration", "use": true, "reason": "x"},
               {"key": "news", "use": true, "reason": "local news"}, {"key": "news", "use": false}],
               "sources": [{"key": "google_maps", "use": true}], "web_phrases": [],
               "ideas": [{"name": "CQC registration", "reason": "new practices"}, {"name": "news"}]}"""
    f = icp_ai.parse_reply(reply)
    assert [s["key"] for s in f["signals"]] == ["news"] and f["sources"] == []
    assert [i["name"] for i in f["ideas"]] == ["CQC registration"]          # "news" is already in the library
    p = icp_ai.apply(profiles.new_profile("custom", "x"), {**f, "signals": f["signals"] +
                                                         [{"key": "web_mention", "use": True, "reason": ""}]})
    assert "cqc_registration" not in p["signals"]
    assert p["signals"]["web_mention"]["use"] is False                     # no phrase, so it stays off


# ---- New sources and signals ----------------------------------------------------------------

def test_companies_house_incorporation_and_director_change_signals():
    leads = companies_house.parse_search({"items": [
        {"title": "SMILE DENTAL LTD", "company_number": "123", "company_status": "active", "company_type": "ltd",
         "date_of_creation": "2026-10-02", "address_snippet": "Leeds"}]})
    assert leads[0].signals[0].kind == "incorporated" and leads[0].signals[0].date == "2026-10-02"
    sigs = companies_house.officer_signals({"items": [
        {"name": "DOE, Jane", "officer_role": "director", "appointed_on": "2026-11-20"},
        {"name": "ROE, Rick", "officer_role": "director", "appointed_on": "2010-01-01", "resigned_on": "2026-12-01"},
        {"name": "SEC CO", "officer_role": "secretary", "appointed_on": "2026-12-01"}]}, "123")
    assert [(s.title, s.date) for s in sigs] == [("New director: Jane Doe", "2026-11-20"),
                                                 ("Director left: Rick Roe", "2026-12-01")]


def test_openstreetmap_places_and_opening_signal(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    t = {**profiles.new_company_type("dental_clinic", "Dental clinic"), "keywords": ["dentist"],
         "regions": ["UK", "Ireland"], "osm_tags": ["amenity=dentist"]}
    http = FakeHttp({"elements": [
        {"type": "node", "id": 1, "tags": {"name": "Smile Dental", "website": "https://smile.example",
                                           "amenity": "dentist", "addr:city": "Leeds", "start_date": "2026-11-15"}},
        {"type": "node", "id": 2, "tags": {"name": "Old Dental", "contact:website": "https://old.example",
                                           "amenity": "dentist", "start_date": "1998"}},
        {"type": "node", "id": 3, "tags": {"amenity": "dentist"}}]})   # no name: skipped
    profile = {"company_types": [t]}
    leads = osm.fetch(http, conn, profile, max_queries=2)
    assert [l.name for l in leads] == ["Smile Dental", "Old Dental"] * 2 and leads[0].company_type == "dental_clinic"
    assert leads[0].signals[0].kind == "new_location" and leads[0].signals[0].date == "2026-11-15"
    assert leads[1].signals == []                                  # "1998" is not a real date
    queries = [kw["params"]["data"] for _, kw in http.asked]
    assert '"ISO3166-1"="GB"' in queries[0] and '"ISO3166-1"="IE"' in queries[1] and '"amenity"="dentist"' in queries[0]
    osm.fetch(http, conn, profile, max_queries=2)                  # the next run asks the next slice
    assert "^[D-Fd-f]" in http.asked[-1][1]["params"]["data"]


def test_tavily_job_ads_and_web_mentions_parse():
    ads = tavily.parse_job_ads([
        {"title": "Dental Nurse - Smile Dental - Leeds", "url": "https://uk.indeed.com/job/1",
         "content": "Smile Dental is hiring", "published_date": "2026-12-10"},
        {"title": "Dental Nurse at Smile Dental", "url": "https://www.linkedin.com/jobs/1", "published_date": "2026-12-10"},
        {"title": "Receptionist - Smile Dental", "url": "https://x.example", "content": "Smile Dental"}],   # no date
        "Smile Dental", ["dental nurse", "receptionist"])
    assert [(s.kind, s.date) for s in ads] == [("job_ad_search", "2026-12-10")]
    leads = tavily.parse_mentions([
        {"title": "New patients | Smile Dental Care", "url": "https://www.smiledental.example/new",
         "content": "We are now accepting new patients", "published_date": "2026-12-01"},
        {"title": "Dentists near you", "url": "https://www.yell.com/dentists", "content": "now accepting new patients"},
        {"title": "Bright Teeth", "url": "https://brightteeth.example/", "content": "Now accepting new patients!"}],
        "now accepting new patients")
    assert [(l.name, l.website) for l in leads] == [("Smile Dental Care", "https://www.smiledental.example"),
                                                    ("Brightteeth", "https://brightteeth.example")]
    assert leads[0].signals[0].kind == "web_mention" and leads[1].signals == []   # undated: read from the page later
    assert leads[1].extra["undated_mention"][1] == "https://brightteeth.example/"


# ---- Only what is ticked is used ------------------------------------------------------------

def owner_profile(**signals_on):
    p = profiles.load("example.yaml")
    p["sources"] = {k: False for k in p["sources"]}
    for kind, use in signals_on.items():
        p["signals"][kind]["use"] = use
    return p


def test_a_signal_that_is_off_is_never_fetched(tmp_path, monkeypatch):
    conn = db.connect(tmp_path / "t.db")
    cid = db.upsert_company(conn, "Acme", profile_id="example", website="https://acme.example", company_type="agency", country="UK")
    conn.execute("UPDATE companies SET score = 30, tech_stack = 'HubSpot', date_found = '2026-10-01' WHERE id = ?", (cid,))
    p = owner_profile(hiring=False)
    p["sources"].update(greenhouse=True, company_pages=True)
    http = FakeHttp(text='<script src="https://assets.calendly.com/x.js"></script> js.hs-scripts.com')
    out = engine.Run()
    engine.check_boards(conn, http, p, TODAY, out)
    engine.check_websites(conn, http, p, TODAY, out)              # website_change is off too
    assert http.asked == [] and "Job boards: off in your profile" in out.log[0]
    # Ticked: the home page is re-read and the new tool becomes a dated signal.
    p["signals"]["website_change"]["use"] = True
    engine.check_websites(conn, http, p, TODAY, out)
    row = conn.execute("SELECT kind, title, signal_date FROM signals").fetchone()
    assert tuple(row) == ("website_change", "Added Calendly to their website", TODAY)
    assert conn.execute("SELECT tech_stack FROM companies").fetchone()[0] == "HubSpot, Calendly"


def test_enrich_spends_tavily_only_on_ticked_signals(tmp_path, monkeypatch):
    conn = db.connect(tmp_path / "t.db")
    calls = []
    monkeypatch.setattr(tavily, "people", lambda *a, **k: calls.append("people") or [])
    monkeypatch.setattr(tavily, "news", lambda *a, **k: calls.append("news") or [])
    monkeypatch.setattr(tavily, "job_ads", lambda *a, **k: calls.append("job_ads") or [])
    p = owner_profile(**{k: False for k in engine.NEWS_KINDS}, job_ad_search=True)
    p["sources"]["tavily"] = True
    p["sources"]["company_pages"] = False
    # A company that fits (an agency in the US), so the free check lets it through to Tavily.
    lead = Lead("Acme", "x", "https://x.example", country="US", what_they_do="A Clay agency")
    engine.enrich(conn, object(), p, engine.limits({}), lead, {"left": 5}, engine.Run())
    assert calls == ["people", "job_ads"]                          # no news search: no news signal is on
    lead.signals.append(Signal("hiring", "Hiring RevOps", "https://jobs.example/1", "2026-12-20"))
    calls.clear()
    engine.enrich(conn, object(), p, engine.limits({}), lead, {"left": 5}, engine.Run())
    assert calls == ["people"]                                     # already has a job-board ad


def test_a_launch_counts_as_news_when_new_service_is_off():
    p = owner_profile(new_service=False)
    sigs = engine.fresh_signals(p, [Signal("new_service", "Launched X", "https://a.example", "2026-12-20")], TODAY)
    assert [s.kind for s in sigs] == ["news"]
    p["signals"]["news"]["use"] = False
    assert engine.fresh_signals(p, [Signal("new_service", "Launched X", "https://a.example", "2026-12-20")], TODAY) == []


# ---- The Define ICP page ---------------------------------------------------------------------

@pytest.fixture
def temp_profiles(tmp_path, monkeypatch):
    folder = tmp_path / "profiles"
    folder.mkdir()
    monkeypatch.setattr(profiles, "PROFILES_DIR", folder)
    return folder


def test_define_icp_shows_claudes_ranking_and_ideas_and_saves_the_ticks(temp_profiles, monkeypatch):
    monkeypatch.setattr(icp_ai, "fill_filters", lambda goal, text: icp_ai.parse_reply(DENTAL_REPLY))
    at = AppTest.from_file(str(ROOT / "views" / "define_icp.py"), default_timeout=30).run()
    at.text_input[0].set_value("Dentists UK").run()
    next(t for t in at.text_area if t.label == "Who do you want to meet?").set_value("UK dental clinics with 5-20 staff").run()
    next(b for b in at.button if b.label.startswith("Fill")).click().run()
    assert not at.exception
    signals = next(d for d in at.dataframe if "signal" in d.value.columns).value
    assert signals.iloc[0]["kind"] == "new_location" and signals.iloc[0]["use"]
    assert signals.set_index("kind").loc["funding", "use"] == False   # noqa: E712 (a numpy bool)
    assert any("idea, not available yet" in m.value for m in at.markdown)
    next(b for b in at.button if b.label == "Save").click().run()
    saved = profiles.load("dentists-uk.yaml", temp_profiles)
    assert saved["sources"]["openstreetmap"] and not saved["sources"]["greenhouse"]
    assert saved["signals"]["new_location"]["use"] and not saved["signals"]["funding"]["use"]
    assert saved["ai_notes"]["ideas"] and saved["company_types"][0]["osm_tags"]


# ---- Part 2: fixes ---------------------------------------------------------------------------

def test_tests_never_see_the_real_keys_or_the_internet():
    from gtm import env
    assert env.key("TAVILY_API_KEY") == "" and env.key("SEC_CONTACT_EMAIL") == ""
    assert not env.ENV_FILE.exists() and "pytest" in str(env.ENV_FILE).lower()
    import requests
    with pytest.raises(RuntimeError, match="must not use the internet"):
        requests.get("https://api.tavily.com/usage")


def test_the_tavily_count_comes_from_the_account(tmp_path, monkeypatch):
    conn = db.connect(tmp_path / "t.db")
    db.use_search(conn, "tavily", 24)                                 # My GTM's own count was behind
    monkeypatch.setattr(tavily, "account_usage", lambda http: (52, 1000))
    status = engine.tavily_status(conn, http=object(), cfg={})
    assert (status["used"], status["limit"], status["left"], status["from_account"]) == (52, 1000, 898, True)
    assert db.searches_used(conn, "tavily") == 52                     # and the database is corrected
    assert "52 of 1000" in engine.tavily_line(status) and "your Tavily account" in engine.tavily_line(status)
    monkeypatch.setattr(tavily, "account_usage", lambda http: None)  # account cannot be read
    assert engine.tavily_status(conn, http=object(), cfg={})["from_account"] is False


def test_sec_addresses_are_ones_the_secs_robots_txt_allows():
    """Every SEC address My GTM asks for is under /Archives (robots.txt disallows /cgi-bin)."""
    from datetime import date
    from gtm.sources import sec
    for url in (sec.DAILY_INDEX_HOME, sec.daily_index_url(date(2026, 12, 28)), sec.ARCHIVES):
        assert url.startswith("https://www.sec.gov/Archives/") and "cgi-bin" not in url
