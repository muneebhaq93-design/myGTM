"""Lists "read by Claude": the may-it-be-read check (robots.txt, anti-bot wall, terms), reading a
list with a FAKE Claude answer, keeping only what the page says, the per-run cap and the normal
flow after it. Made-up pages, temp databases, no internet, never the real Claude."""
import json

import pytest

from gtm import claude, db, discover, engine, queries
from gtm.sources import claude_reader, directories

from test_agency_finding import FakeWeb, agency_profile

LIST = "https://smiles.example/top-dental-clinics"
FILLER = "<p>" + "A list of family dental clinics and their owners in the United States. " * 12 + "</p>"
PAGE = (FILLER + "<h2>Bright Smile Dental</h2><p>Austin, TX · <a href='https://brightsmile.example'>Website</a></p>"
        "<p>Dr. Ana Ruiz, Practice Owner</p><h2>Oak Family Dentistry</h2><p>Denver, CO · oakfamily.example</p>"
        "<a href='/top-dental-clinics?page=2'>Next</a><a href='/terms'>Terms</a>")
PAGE_2 = FILLER + "<h2>Lakeside Dental Care</h2><p>Dublin, Ireland</p>"
ANSWER = {"companies": [
    {"name": "Bright Smile Dental", "website": "brightsmile.example", "location": "Austin, TX", "about": "Family dentist",
     "people": [{"name": "Ana Ruiz", "title": "Practice Owner"}, {"name": "Made Up Person", "title": "CEO"}]},
    {"name": "Oak Family Dentistry", "website": "https://www.oakfamily.example", "location": "Denver, CO", "about": "",
     "people": []},
    {"name": "Invented Clinic", "website": "invented.example", "location": "Boston", "people": []},   # not on the page
]}


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(directories, "DELAY_SECONDS", 0)


def site(**pages):
    base = {"https://smiles.example/robots.txt": "User-agent: *\nDisallow: /private/", LIST: PAGE,
            "https://smiles.example/terms": "<p>You may link to our lists. Be kind.</p>",
            "https://smiles.example/top-dental-clinics?page=2": PAGE_2}
    return FakeWeb({**base, **pages})


# ---- May it be read? --------------------------------------------------------------------------

def test_a_readable_list(tmp_path):
    ok, why = claude_reader.may_read(db.connect(tmp_path / "t.db"), site(), LIST)
    assert ok and "robots.txt allows it" in why


@pytest.mark.parametrize("change, reason", [
    ({"https://smiles.example/robots.txt": "User-agent: *\nDisallow: /"}, "robots.txt does not allow"),
    ({LIST: "<title>Just a moment...</title><p>Checking your browser before accessing.</p>" + FILLER}, "anti-bot wall"),
    ({"https://smiles.example/terms": "<p>You may not use bots, scrapers or other automated means to access the site.</p>"},
     "terms forbid automated access"),
    ({"https://smiles.example/terms": "<p>Scraping of this website is strictly prohibited.</p>"}, "terms forbid"),
    ({LIST: "<div id='app'></div>"}, "built by script"),
])
def test_a_list_that_may_not_be_read_stays_paste_only(tmp_path, change, reason):
    ok, why = claude_reader.may_read(db.connect(tmp_path / "t.db"), site(**change), LIST)
    assert not ok and reason in why


def test_linkedin_and_paste_only_sites_are_never_read(tmp_path):
    web = site()
    for url in ("https://www.linkedin.com/company/x/people", "https://clutch.co/agencies", "https://www.g2.com/categories/x"):
        ok, why = claude_reader.may_read(db.connect(tmp_path / "t.db"), web, url)
        assert not ok
    assert web.asked == []                                     # not even asked


def test_the_check_is_kept_a_week(tmp_path):
    conn, web = db.connect(tmp_path / "t.db"), site()
    claude_reader.may_read(conn, web, LIST)
    asked = len(web.asked)
    claude_reader.may_read(conn, web, LIST)
    assert len(web.asked) == asked


# ---- Reading with Claude (a fake answer) ----------------------------------------------------------

def fake_claude(monkeypatch, answers):
    calls = []

    def ask(prompt, tools=None):
        calls.append(prompt)
        return json.dumps(answers[min(len(calls), len(answers)) - 1])
    monkeypatch.setattr(claude, "ask", ask)
    return calls


def test_only_what_the_page_really_says_is_kept(tmp_path, monkeypatch):
    fake_claude(monkeypatch, [ANSWER, {"companies": [{"name": "Lakeside Dental Care", "location": "Dublin, Ireland"}]}])
    found = claude_reader.read_list(db.connect(tmp_path / "t.db"), site(), {"name": "Top clinics", "url": LIST}, [5])
    assert [c["name"] for c in found] == ["Bright Smile Dental", "Oak Family Dentistry", "Lakeside Dental Care"]  # page 2 too
    bright = found[0]
    assert bright["website"] == "https://brightsmile.example" and bright["location"] == "Austin, TX"
    assert bright["people"] == [{"name": "Ana Ruiz", "title": "Practice Owner"}]          # the made-up person is dropped
    assert found[1]["website"] == "https://oakfamily.example"


def test_claude_reads_are_capped_per_run_and_cached(tmp_path, monkeypatch):
    calls = fake_claude(monkeypatch, [ANSWER, {"companies": []}])
    conn, web = db.connect(tmp_path / "t.db"), site()
    claude_reader.read_list(conn, web, {"name": "Top clinics", "url": LIST}, [1])
    assert len(calls) == 1                                     # the cap: one page, not two
    claude_reader.read_list(conn, web, {"name": "Top clinics", "url": LIST}, [1])
    assert len(calls) == 2                                     # page 1 from the cache, page 2 read now


def test_keep_reads_by_claude_when_allowed_else_paste(tmp_path):
    suggestions = discover.parse_reply(json.dumps({"sources": [
        {"name": "Top clinics", "url": LIST, "companies": 40},
        {"name": "Clinics on Clutch", "url": "https://clutch.co/dentists"},
        {"name": "Instantly experts", "url": "https://instantly.ai/experts"}]}))
    kept, done = discover.keep(agency_profile(), suggestions, db.connect(tmp_path / "t.db"), site())
    assert [(d["name"], d["how"]) for d in done] == [("Top clinics", "read by Claude"), ("Clinics on Clutch", "paste"),
                                                    ("Instantly experts", "finder")]
    assert kept["claude_sources"][0]["url"] == LIST and kept["sources"]["claude_read"] is True
    assert kept["paste_sources"][0]["why_paste"].startswith("a site My GTM never reads itself")


# ---- The normal flow after reading ----------------------------------------------------------------

def test_companies_read_by_claude_go_through_the_normal_flow(tmp_path, monkeypatch):
    from test_any_niche import dental_profile
    fake_claude(monkeypatch, [ANSWER, {"companies": [{"name": "Lakeside Dental Care", "location": "Dublin, Ireland"}]}])
    p = dental_profile()
    p["sources"] = {k: k in ("claude_read", "company_pages") for k in p["sources"]}
    p["claude_sources"] = [{"name": "Top clinics", "url": LIST}]
    web = site(**{"https://brightsmile.example": "<title>Bright Smile Dental</title><p>Family dentist. 12 employees.</p>",
                  "https://oakfamily.example": "<title>Oak Family Dentistry</title><p>We are 400 employees strong.</p>"})
    conn = db.connect(tmp_path / "t.db")
    out = engine.run(conn, p, cfg={}, http=web, today="2026-12-30", tavily_on=False)
    companies = {c["name"]: c for c in queries.all_companies(conn, "dental")}
    assert list(companies) == ["Bright Smile Dental"]                  # Oak: too big; Lakeside: Ireland, not the US
    assert [x["name"] for x in queries.all_people(conn, "dental")] == ["Ana Ruiz"]      # a Practice Owner counts
    steps = {s["company"]: s["outcome"] for s in queries.last_run(conn, "dental")["steps"]}
    assert steps["Oak Family Dentistry"] == "rejected before spending"       # too big, known from its site
    assert "Lakeside Dental Care" not in steps and out.not_fit == 2           # Dublin: out at the first check
    assert queries.source_counts(conn, "dental", {"x": "Read by Claude: Top clinics"})["x"] == {"companies": 1, "people": 1}
