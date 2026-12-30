"""Finding agencies: regions, finders, decision-maker titles, the Clay partner signal, the
free re-check of country rejections, the HubSpot and web-mention fixes and the pasted directory
page. Made-up companies (.example addresses), temp databases, no internet, no keys."""
import copy

import pytest

from gtm import clean, db, engine, library, match, profiles, queries
from gtm.sources import Lead, Person, Signal, clay, hubspot, pasted, site, tavily

TODAY = "2026-12-30"


def agency_profile(**changes) -> dict:
    """The example's agency type alone, as the "Clay/GTM agency" style profile would be."""
    p = copy.deepcopy(profiles.load("example.yaml"))
    p.update(id="agencies", name="Agencies")
    p["company_types"] = [t for t in p["company_types"] if t["business_type"] == "agency"]
    p["company_types"][0]["regions"] = ["US", "Ireland", "Netherlands", "Nordics", "Canada", "UAE"]   # no UK
    p["sources"] = {k: k in ("clay_partners", "tavily", "company_pages") for k in p["sources"]}
    p["signals"]["web_mention"]["use"] = False
    p["signals"]["news"]["use"] = True
    p["signals"]["clay_partner"]["use"] = True
    p["decision_maker_titles"] = ["Co-founder", "Managing Partner", "Partner", "Principal", "Managing Director"]
    p.update(changes)
    return p


class Page:
    def __init__(self, text, url, status=200):
        self.text, self.url, self.status_code, self.ok = text, url, status, status == 200


class FakeWeb:
    """Answers only the pages a test gives it (anything else is a 404); records every address."""
    def __init__(self, pages=None):
        self.pages, self.asked = pages or {}, []

    def get(self, url, **kw):
        self.asked.append(url)
        return Page(self.pages[url], url) if url in self.pages else Page("", url, 404)


# ---- 1. Regions, and the country rule for cities, states and provinces -------------------------

def test_without_the_uk_and_with_us_states_and_big_cities():
    regions = agency_profile()["company_types"][0]["regions"]
    assert clean.mentions_region("London, United Kingdom", regions) is None          # UK removed
    for place, region in [("Malvern, PA", "US"), ("Boston, Massachusetts", "US"), ("New York, NY", "US"),
                          ("Toronto, ON", "Canada"), ("Vancouver, British Columbia", "Canada"),
                          ("Amsterdam", "Netherlands"), ("Dubai", "UAE"), ("Copenhagen", "Nordics"), ("Dublin", "Ireland")]:
        assert clean.mentions_region(place, regions) == region, place
    for vague in ("Global", "Europe", "France", "Washington", "Remote"):
        assert clean.mentions_region(vague, regions) is None, vague
    t = agency_profile()["company_types"][0]
    assert match.fit_problems(agency_profile(), t, {"country": "London, United Kingdom"}, []) == [
        "country London, United Kingdom is not in US, Ireland, Netherlands, Nordics, Canada, UAE"]
    assert match.fit_problems(agency_profile(), t, {"country": "Boston, Massachusetts"}, []) == []


# ---- 2. Finders off, and how far the Tavily cap now goes --------------------------------------

def test_hubspot_and_web_mentions_never_run_when_off(tmp_path, monkeypatch):
    monkeypatch.setattr(hubspot, "fetch", lambda *a, **k: pytest.fail("HubSpot is off"))
    monkeypatch.setattr(engine, "web_mentions", lambda *a, **k: pytest.fail("web mentions are off"))
    monkeypatch.setattr(clay, "fetch", lambda http, today=None: [])
    out = engine.Run()
    engine.gather(db.connect(tmp_path / "t.db"), FakeWeb(), agency_profile(), {}, engine.limits({}), None, out)
    assert any("HubSpot" in line and "off" in line for line in out.log)


@pytest.mark.parametrize("founder_found, credits, companies", [(True, 25, 13), (False, 15, 15)])
def test_the_25_credit_cap_now_looks_up_12_agencies(tmp_path, monkeypatch, founder_found, credits, companies):
    """2 credits per agency (founder search + news) with nothing spent on directories first: 12 of
    the 15 agencies a run looks at closely get both, the 13th a founder search. When the founder
    search finds nobody, the news credit is not spent: 15 agencies, 1 credit each."""
    from gtm import env
    monkeypatch.setattr(env, "key", lambda name: "tvly-test" if name == "TAVILY_API_KEY" else "")
    monkeypatch.setattr(tavily, "sync_usage", lambda *a, **k: None)
    looked_up = []

    def fake(kind):
        def search(http, conn, company, *a, **k):
            db.use_search(conn, "tavily")
            looked_up.append((kind, company))
            return [Person("Rosa Lindqvist", "Founder", "https://x.example")] if kind == "people" and founder_found else []
        return search
    monkeypatch.setattr(tavily, "people", fake("people"))
    monkeypatch.setattr(tavily, "news", fake("news"))
    monkeypatch.setattr(clay, "partner_location", lambda http, url: "US")
    leads = [Lead(name=f"Agency {chr(65 + i)}", source="clay_partners", source_url=f"https://clay.example/{i}",
                  what_they_do="Clay solutions partner. A Clay agency") for i in range(20)]
    monkeypatch.setattr(clay, "fetch", lambda http, today=None: leads)
    p = agency_profile()
    p["sources"]["company_pages"] = False
    conn = db.connect(tmp_path / "t.db")
    out = engine.run(conn, p, cfg={"engine": {"tavily_per_run": 25}}, http=FakeWeb(), today=TODAY)
    assert out.tavily_used == credits and len({c for _, c in looked_up}) == companies
    assert len([1 for k, _ in looked_up if k == "news"]) == (12 if founder_found else 0)


# ---- 3. Extra decision-maker titles (a profile setting) ------------------------------------------

def test_partner_and_principal_count_only_where_the_profile_says(tmp_path):
    p, plain = agency_profile(), agency_profile(decision_maker_titles=[])
    for title in ("Partner", "Managing Partner", "Principal", "Co-founder", "Managing Director", "Founding Partner"):
        assert match.is_decision_maker(p, title), title
    assert not match.is_decision_maker(plain, "Partner") and not match.is_decision_maker(plain, "Principal")
    for junior in ("Partner Manager", "Channel Partner Lead", "Principal Consultant", "Partnerships Associate"):
        assert not match.is_decision_maker(p, junior), junior
    order = sorted(["Partner", "Head of Growth", "CEO", "Founder"], key=lambda t: match.title_rank(p, t))
    assert order == ["Founder", "CEO", "Partner", "Head of Growth"]   # Partner just after CEO
    assert "decision_maker_titles must be a list of short job titles, e.g. Partner." in profiles.problems(
        agency_profile(decision_maker_titles=[""]))


def test_the_website_reader_picks_up_those_titles_from_a_team_page():
    team = ("<h3>Ruth Abara</h3><p>Partner</p><h3>Tom Becker</h3><p>Principal</p>"
            "<h3>Lena Fischer</h3><p>Partner Manager</p><h3>Hugo Strand</h3><p>Founder</p>")
    found = site.people(team, "https://larkspur.example/team", "Larkspur", ["Partner", "Principal"])
    assert [(x.name, x.title) for x in found] == [("Ruth Abara", "Partner"), ("Tom Becker", "Principal"),
                                                   ("Lena Fischer", "Partner Manager"), ("Hugo Strand", "Founder")]
    # Without the setting: "Partner" and "Principal" are not titles at all ("Partner Manager" is, as a manager).
    assert [x.name for x in site.people(team, "u", "Larkspur")] == ["Lena Fischer", "Hugo Strand"]
    kept = [x.name for x in found if match.is_decision_maker(agency_profile(), x.title)]
    assert kept == ["Ruth Abara", "Tom Becker", "Hugo Strand"]                         # the manager is not


# ---- 4. The Clay partner signal, news on, and the score spread -------------------------------------

def test_clay_partners_get_a_signal_dated_the_day_they_were_seen(monkeypatch):
    page = ('<script type="application/json" id="__NUXT_DATA__">[{"x": 1}, {"title": 2, "slug": 3, "website": 4, '
            '"description": 5, "location": 6}, "Brightkeel", "brightkeel", "https://brightkeel.example", "<p>A Clay agency</p>", "US"]'
            '</script>')
    pages = {clay.LIST_URL.format(page=1): page}
    leads = clay.fetch(FakeWeb(pages), TODAY)
    s = leads[0].signals[0]
    assert (s.kind, s.date, s.title) == ("clay_partner", TODAY, "Listed as a Clay solutions partner")
    assert library.SIGNALS["clay_partner"]["renews"] and "clay_partner" in db.SIGNAL_KINDS


def test_a_still_listed_signal_renews_and_agencies_no_longer_all_score_25(tmp_path):
    p = agency_profile()
    conn = db.connect(tmp_path / "t.db")
    a = db.upsert_company(conn, "Brightkeel", profile_id="agencies", company_type="agency", country="US")
    b = db.upsert_company(conn, "Quillmark", profile_id="agencies", company_type="agency", country="US")
    old = clay.partner_signal("https://clay.example/brightkeel", "2026-10-01")
    engine.save_signal(conn, a, old, "clay_partners")
    engine.save_signal(conn, a, clay.partner_signal("https://clay.example/brightkeel", TODAY), "clay_partners")
    assert [r[0] for r in conn.execute("SELECT signal_date FROM signals WHERE company_id = ?", (a,))] == [TODAY]
    engine.save_signal(conn, b, Signal("news", "Quillmark in the news", "https://n.example/q", TODAY), "tavily")
    engine.rescore(conn, p, TODAY)
    scores = {c["name"]: c["score"] for c in queries.all_companies(conn, "agencies")}
    assert scores["Brightkeel"] > 25 and scores["Quillmark"] > 25 and scores["Brightkeel"] != scores["Quillmark"]


# ---- 5. The free re-check of agencies rejected for their country -----------------------------------

def test_recheck_rejected_for_country_is_free_and_uses_the_fixed_rule(tmp_path, monkeypatch):
    p = agency_profile()
    p["sources"]["company_pages"] = False
    conn = db.connect(tmp_path / "t.db")
    for key, name, reason in [("dunefold.example", "Dunefold", "country Malvern, PA is not in US"),
                              ("loomwell.example", "Loomwell", "country France is not in US"),
                              ("big.example", "Big Co", "too big (200)")]:
        conn.execute("INSERT INTO looked_at (profile_id, key, name, reason, kind, checked_on) "
                     "VALUES ('agencies', ?, ?, ?, 'not_fit', '2026-12-29')", (key, name, reason))
    conn.commit()
    leads = [Lead(name=n, source="clay_partners", source_url=f"https://clay.example/{n}", website=f"https://{n.lower()}.example",
                  what_they_do="Clay solutions partner. A Clay agency",
                  people=[Person(f"{n} Founder", "Founder", "https://x.example")]) for n in ("Dunefold", "Loomwell", "Big Co")]
    monkeypatch.setattr(clay, "fetch", lambda http, today=None: leads)
    monkeypatch.setattr(clay, "partner_location", lambda http, url: {"Dunefold": "Malvern, PA"}.get(url.rsplit("/", 1)[-1], "France"))
    monkeypatch.setattr(tavily, "search", lambda *a, **k: pytest.fail("the re-check must spend no credits"))
    out = engine.recheck_rejected(conn, p, "country", http=FakeWeb(), cfg={}, today=TODAY)
    assert out["checked"] == ["Dunefold", "Loomwell"] and out["kept"] == ["Dunefold"]
    assert "France" in out["still_rejected"]["Loomwell"]
    assert [c["name"] for c in queries.all_companies(conn, "agencies")] == ["Dunefold"]    # Big Co not looked at
    assert conn.execute("SELECT COUNT(*) FROM looked_at WHERE key = 'dunefold.example'").fetchone()[0] == 0


# ---- 6a. HubSpot and web mentions: a website and a country before the filters ------------------------

def test_hubspot_reads_partner_pages_and_list_pages_not_list_titles():
    results = [
        {"title": "Brightkeel: RevOps and GTM engineering Agency Services & Qualifications | HubSpot",
         "url": "https://ecosystem.hubspot.com/marketplace/solutions/brightkeel", "content": "Elite Solutions Partner"},
        {"title": "The 23 Best Inbound Agencies or Service Providers in Utah",
         "url": "https://ecosystem.hubspot.com/marketplace/solutions/inbound/united-states/utah",
         "content": "# Best Inbound Agencies in Utah\n## Quillmark: GTM Engineering & RevOps\nText\n#### Lumenfold (42)\nMore"},
        {"title": "Search Top Agencies & Service Providers | HubSpot",
         "url": "https://ecosystem.hubspot.com/marketplace/solutions/cpq/page/3", "content": "# 147 results for Solutions Partners"},
    ]
    leads = hubspot.parse_results(results, "US")
    assert [(l.name, l.country) for l in leads] == [("Brightkeel", ""), ("Quillmark", "US"), ("Lumenfold", "US")]


def test_a_website_is_found_from_the_name_and_checked():
    pages = {"https://brightkeel.com": "<title>Parked</title> This domain is for sale",
             "https://brightkeel.io": "<title>Brightkeel | Clay and HubSpot agency</title>",
             "https://quillmark.com": "<title>Totally different company</title>"}
    assert site.find_website(FakeWeb(pages), "Brightkeel") == "https://brightkeel.io"      # parked one skipped
    assert site.find_website(FakeWeb(pages), "Quillmark") == ""                             # its title does not say it
    assert site.website_guesses("GTM AI (Lumenfold)")[:4] == ["https://gtmai.com", "https://gtmai.io",
                                                               "https://gtmai.co", "https://gtm-ai.com"]


def test_a_hubspot_lead_gets_its_website_and_country_then_fits(tmp_path, monkeypatch):
    p = agency_profile()
    p["sources"].update(hubspot_partners=True, tavily=False)
    pages = {"https://brightkeel.io": "<title>Brightkeel</title><p>A Clay agency based in Amsterdam.</p>"
                                      "<a href='/team'>Team</a>",
             "https://brightkeel.io/team": "<h3>Ruth Abara</h3><p>Partner</p>"}
    monkeypatch.setattr(hubspot, "fetch", lambda *a, **k: [
        Lead(name="Brightkeel", source="hubspot_partners", source_url="https://ecosystem.hubspot.com/marketplace/solutions/brightkeel",
             what_they_do="HubSpot solutions partner. A Clay agency")])
    conn = db.connect(tmp_path / "t.db")
    out = engine.run(conn, p, cfg={}, http=FakeWeb(pages), today=TODAY)
    c = queries.all_companies(conn, "agencies")[0]
    assert out.new_companies == 1 and (c["website"], c["country"]) == ("https://brightkeel.io", "Netherlands")
    assert [x["name"] for x in queries.all_people(conn, "agencies")] == ["Ruth Abara"]       # a Partner, from the team page
    website = conn.execute("SELECT confidence FROM facts WHERE field = 'website'").fetchone()[0]
    assert website == "low"                                                                  # our own find


def test_web_mentions_skip_list_articles_and_databases_and_read_the_title_country():
    results = [
        {"title": "Top 10 Best Clay Agencies in Denmark", "url": "https://blog.example/clay-agencies-denmark", "content": "Clay agency"},
        {"title": "Lumenfold - Agency Profile", "url": "https://www.zoominfo.com/c/lumenfold/1", "content": "Clay agency"},
        {"title": "Clay Enrichment Agency for Norway & the Nordics — Brightkeel", "url": "https://brightkeel.example/clay",
         "content": "We also help US teams."},
    ]
    leads = tavily.parse_mentions(results, "Clay agency", ["US", "Nordics"])
    assert [(l.name, l.website, l.country) for l in leads] == [("Brightkeel", "https://brightkeel.example", "Nordics")]
    assert tavily.says_phrase("agencies that build on Clay", "Clay agency") and not tavily.says_phrase("Clay pots", "Clay agency")


# ---- 6b. Paste a directory page ---------------------------------------------------------------

PASTE = """Top agencies (copied from a directory)
Brightkeel Growth
Stockholm, Sweden · 12 employees
brightkeel.example.com
Visit website
Quillmark Outbound - https://www.quillmark.example/about
Contact: hello@quillmark.example
Lumenfold | lumenfold.example
https://clutch.co/profile/lumenfold
https://directory.example.org/agency/a
https://directory.example.org/agency/b
https://directory.example.org/agency/c
Built with Node.js, e.g. Clay
"""


def test_pasted_text_gives_names_and_websites_never_the_directory():
    found = pasted.parse(PASTE)
    assert [(c["name"], c["website"]) for c in found] == [
        ("Brightkeel Growth", "https://brightkeel.example.com"), ("Quillmark Outbound", "https://quillmark.example"),
        ("Lumenfold", "https://lumenfold.example")]
    assert "Stockholm, Sweden" in found[0]["about"]


def test_pasted_companies_go_through_the_engine_into_this_profiles_queue(tmp_path, monkeypatch):
    p = agency_profile()
    p["sources"]["tavily"] = False
    web = FakeWeb({"https://brightkeel.example.com": "<title>Brightkeel</title><a href='/team'>Team</a>",
                   "https://brightkeel.example.com/team": "<h3>Ruth Abara</h3><p>Co-founder</p>",
                   "https://quillmark.example": "<title>Quillmark</title><p>A Clay agency based in Paris.</p>"})
    monkeypatch.setattr(clay, "fetch", lambda *a, **k: pytest.fail("only the pasted companies are read"))
    conn = db.connect(tmp_path / "t.db")
    assert pasted.save(conn, "agencies", pasted.parse(PASTE)) == 3
    assert pasted.save(conn, "agencies", pasted.parse(PASTE)) == 0                 # pasting twice adds nothing
    out = engine.run(conn, p, only=["pasted"], cfg={}, http=web, today=TODAY, tavily_on=False)
    assert [c["name"] for c in queries.all_companies(conn, "agencies")] == ["Brightkeel Growth"]   # Stockholm: Nordics
    assert [x["name"] for x in engine.waiting_people(conn, "agencies")] == ["Ruth Abara"]
    assert out.not_fit == 2                                                        # Paris, and no country at all
    assert not any("directory.example.org" in u or "clutch.co" in u for u in web.asked)   # never the directory
    assert pasted.waiting(conn, "agencies") == 0                                   # all dealt with
    assert queries.all_companies(conn, "saas") == []                               # another profile sees nothing


def test_a_company_saved_in_a_group_region_still_fits_when_scored_again():
    """A company saved as "Nordics" (the region it matched) must still be in the Nordics later."""
    for region in ("Nordics", "DACH", "Benelux", "GCC"):
        assert clean.mentions_region(region, [region]) == region
    p = agency_profile()
    row = {"name": "Brightkeel", "country": "Nordics", "company_type": "agency", "funding_status": "unknown"}
    assert match.score(p, row, [], TODAY)[0] > 0
