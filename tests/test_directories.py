"""Agency partner directories (Smartlead, Instantly, Apollo): reading their cards, polite caching,
the partner page's website, and no duplicates across directories. Made-up pages, no internet."""
import pytest

from gtm import db, engine, profiles, queries
from gtm.sources import Lead, clay, directories

from test_agency_finding import FakeWeb, Page, agency_profile

TODAY = "2026-12-30"

SMARTLEAD = """<div role="listitem"><a href="/partner/rosa-lindqvist"><img src="x.png"></a>
<a href="/partner/rosa-lindqvist"><div fs-cmsfilter-field="name" class="n">Rosa Lindqvist</div></a><p class="t">Founder, Brightkeel</p></div>
<div role="listitem"><a href="/partner/tom-becker"><div fs-cmsfilter-field="name">Tom Becker</div></a><p>Co-founder, Lumenfold</p></div>"""
INSTANTLY_1 = """<h4 fs-list-field="name">Quillmark</h4><p fs-list-field="title">An outbound agency for SaaS.</p>
<div fs-list-field="title">Lead Generation</div><a href="/experts/quillmark"><p>View profile</p></a>
<h4 fs-list-field="name">Mira Lang</h4><p fs-list-field="title">I build cold email systems for founders.</p>
<a href="/experts/mira-lang">View</a><a href="?6053ed9d_page=2">Next</a>"""
INSTANTLY_2 = """<h4 fs-list-field="name">Dunefold</h4><p fs-list-field="title">Clay and outbound agency.</p>
<a href="/experts/dunefold">View</a>"""
APOLLO = """<a href="/certified-partners/partner/brightkeel" data-test-entry-card role="article">
<div data-test-tier>Featured Partner</div><div data-test-title class="x">Brightkeel</div>
<div data-test-body>Apollo certified agency for outbound.</div><span>5.0</span></a>"""


def directory_web():
    return FakeWeb({
        "https://www.smartlead.ai/certified-partners": SMARTLEAD,
        "https://instantly.ai/experts": INSTANTLY_1,
        "https://instantly.ai/experts?6053ed9d_page=2": INSTANTLY_2,
        "https://www.apollo.io/certified-partners": APOLLO,
        "https://www.smartlead.ai/partner/rosa-lindqvist": '<a href="https://brightkeel.example/">Website</a>'
                                                          '<a href="https://calendly.com/rosa">Book</a>',
        "https://www.smartlead.ai/partner/tom-becker": '<a href="https://lumenfold.example">Site</a>',
        "https://www.apollo.io/certified-partners/partner/brightkeel": '<a href="https://www.brightkeel.example">Visit</a>',
        "https://instantly.ai/experts/quillmark": '<a href="https://quillmark.example">Site</a><p>Country United States</p>',
        "https://instantly.ai/experts/mira-lang": '<a href="https://miralang.example">Site</a>',
        "https://instantly.ai/experts/dunefold": '<a href="https://dunefold.example">Site</a>',
        "https://brightkeel.example": "<title>Brightkeel</title><p>A Clay agency based in Boston, MA.</p>",
        "https://quillmark.example": "<title>Quillmark</title><p>Outbound for SaaS.</p>",
        "https://lumenfold.example": "<title>Lumenfold</title><p>Headquartered in Berlin, Germany.</p>",
        "https://miralang.example": "<title>Mira Lang</title><p>Based in Toronto, Canada.</p>",
        "https://dunefold.example": "<title>Dunefold</title><p>We are 450 employees strong.</p>",
    })


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(directories, "DELAY_SECONDS", 0)


def test_the_cards_of_each_directory(tmp_path):
    conn, web = db.connect(tmp_path / "t.db"), directory_web()
    smartlead = directories.partners(conn, web, "smartlead_partners")
    assert [(c["name"], c["person"], c["title"]) for c in smartlead] == [("Brightkeel", "Rosa Lindqvist", "Founder"),
                                                                        ("Lumenfold", "Tom Becker", "Co-founder")]
    instantly = directories.partners(conn, web, "instantly_experts")
    assert [c["name"] for c in instantly] == ["Quillmark", "Mira Lang", "Dunefold"]          # page 2 followed
    assert instantly[1]["about"] == "I build cold email systems for founders."
    assert [c["name"] for c in directories.partners(conn, web, "apollo_partners")] == ["Brightkeel"]


def test_smartlead_founders_come_as_people_with_the_card_as_source(tmp_path):
    lead = directories.fetch_smartlead(directory_web(), db.connect(tmp_path / "t.db"))[0]
    assert (lead.name, lead.people[0].name, lead.people[0].title) == ("Brightkeel", "Rosa Lindqvist", "Founder")
    assert lead.people[0].source_url == "https://www.smartlead.ai/partner/rosa-lindqvist"


def test_a_directory_is_read_at_most_once_a_week(tmp_path):
    conn, web = db.connect(tmp_path / "t.db"), directory_web()
    directories.partners(conn, web, "apollo_partners")
    first = len(web.asked)
    directories.partners(conn, web, "apollo_partners")
    assert len(web.asked) == first                                                       # from the cache
    conn.execute("UPDATE directory_cache SET fetched_on = '2000-01-01'")
    directories.partners(conn, web, "apollo_partners")
    assert len(web.asked) == first + 1                                                   # a week later: read again


def test_a_partner_page_gives_the_agencys_own_website_not_a_booking_link():
    found = directories.parse_partner_page('<a href="https://calendly.com/x">Book</a><a href="https://www.linkedin.com/company/x">in</a>'
                                           '<a href="https://www.brightkeel.example/">Site</a><a href="https://brightkeel.example/work">Work</a>'
                                           '<p>Location: Dublin, Ireland</p>')
    assert found == {"website": "https://brightkeel.example", "location": "Dublin, Ireland"}


def test_directories_whose_terms_forbid_it_are_never_read(tmp_path):
    """Smartlead and Apollo forbid automated tools in their terms: not one request, and the run
    says why. Instantly allows it and is read."""
    p = agency_profile()
    p["sources"].update(clay_partners=False, tavily=False, smartlead_partners=True, instantly_experts=True,
                        apollo_partners=True)
    conn, web = db.connect(tmp_path / "t.db"), directory_web()
    out = engine.run(conn, p, cfg={}, http=web, today=TODAY)
    assert not any("smartlead.ai" in u or "apollo.io" in u for u in web.asked)
    assert any("Smartlead certified partners (paste only): not read, because its terms forbid" in l for l in out.log)
    assert any("Apollo" in l and "not read" in l for l in out.log)
    assert sorted(c["name"] for c in queries.all_companies(conn, "agencies")) == ["Mira Lang", "Quillmark"]


def test_two_directories_one_company_every_listing_kept(tmp_path, monkeypatch):
    """Brightkeel is in the Clay directory AND an Instantly expert: one company, both listings."""
    p = agency_profile()
    p["sources"].update(clay_partners=True, tavily=False, instantly_experts=True)
    web = directory_web()
    web.pages["https://instantly.ai/experts"] = INSTANTLY_1.replace(
        '<h4 fs-list-field="name">Quillmark</h4>', '<h4 fs-list-field="name">Brightkeel</h4><p fs-list-field="title">Clay agency.</p>'
        '<a href="/experts/brightkeel">View</a><h4 fs-list-field="name">Quillmark</h4>')
    web.pages["https://instantly.ai/experts/brightkeel"] = '<a href="https://brightkeel.example">Site</a>'
    monkeypatch.setattr(clay, "fetch", lambda http, today=None: [Lead(
        name="Brightkeel", source="clay_partners", source_url="https://clay.example/brightkeel",
        website="https://brightkeel.example", what_they_do="Clay solutions partner. A Clay agency")])
    monkeypatch.setattr(clay, "partner_location", lambda http, url: "US")
    conn = db.connect(tmp_path / "t.db")
    engine.run(conn, p, cfg={}, http=web, today=TODAY)
    assert [c["name"] for c in queries.all_companies(conn, "agencies")].count("Brightkeel") == 1
    listed = [r[0] for r in conn.execute("SELECT value FROM facts f JOIN companies c ON c.id = f.company_id "
                                         "WHERE c.name = 'Brightkeel' AND f.field = 'listed_in' ORDER BY value")]
    assert listed == ["Clay partner directory", "Instantly experts"]


def test_the_directories_are_finders_any_profile_can_switch_on():
    from gtm import library
    for key in ("smartlead_partners", "instantly_experts", "apollo_partners"):
        assert key in profiles.SOURCES and library.SOURCES[key]["cost"] == "free"
    assert not any(profiles.load("example.yaml")["sources"][k] for k in ("smartlead_partners", "apollo_partners"))


# ---- Partners the list page does not show ----------------------------------------------------

def test_smartlead_partners_loaded_by_scrolling_come_from_the_sitemap(tmp_path):
    """The page shows a few cards and loads the rest by script; the sitemap lists every partner."""
    web = directory_web()
    web.pages["https://www.smartlead.ai/sitemap.xml"] = (
        "<urlset><url><loc>https://www.smartlead.ai/partner/rosa-lindqvist</loc></url>"
        "<url><loc>https://www.smartlead.ai/partner/ann-bay</loc></url><url><loc>https://www.smartlead.ai/blog/x</loc></url></urlset>")
    web.pages["https://www.smartlead.ai/partner/ann-bay"] = (
        '<h1 class="h">Ann Bay</h1><div class="sub">Founder, Saltmarsh Outbound</div><p>No items found.</p>'
        '<a href="https://five2one.com.au">Made by</a><a href="https://saltmarsh.example/" class="b"><div>Visit Website</div></a>')
    conn = db.connect(tmp_path / "t.db")
    cards = directories.partners(conn, web, "smartlead_partners")
    assert [(c["name"], c["person"], c["title"]) for c in cards] == [
        ("Brightkeel", "Rosa Lindqvist", "Founder"), ("Lumenfold", "Tom Becker", "Co-founder"),
        ("Saltmarsh Outbound", "Ann Bay", "Founder")]                          # the one the page did not show
    assert web.asked.count("https://www.smartlead.ai/partner/rosa-lindqvist") == 0   # already on the page: not read
    assert directories.partner_page(conn, web, "https://www.smartlead.ai/partner/ann-bay")["website"] == "https://saltmarsh.example/"


class ShuffledWeb(FakeWeb):
    """A list that comes back in a different order on each visit (as Apollo's does). Its
    robots.txt is not there (allowed), and is not counted as a visit."""
    def __init__(self, visits):
        super().__init__()
        self.visits = visits

    def get(self, url, **kw):
        if url.endswith("/robots.txt"):
            return Page("", url, 404)
        self.asked.append(url)
        return Page(self.visits.pop(0) if self.visits else "", url)


def apollo_card(slug, name):
    return (f'<a href="/certified-partners/partner/{slug}" data-test-entry-card><div data-test-title>{name}</div>'
            f'<div data-test-body>Agency.</div></a>')


def test_a_shuffled_list_is_read_again_until_its_stated_total(tmp_path):
    total = "<p>3 partners</p>"
    visits = [total + apollo_card("a", "Alpha") + apollo_card("b", "Beta"),       # pass 1: 2 of 3
              total + apollo_card("b", "Beta") + apollo_card("c", "Gamma")]       # pass 2: the third shows up
    web = ShuffledWeb(visits)
    cards = directories.partners(db.connect(tmp_path / "t.db"), web, "apollo_partners")
    assert sorted(c["name"] for c in cards) == ["Alpha", "Beta", "Gamma"] and len(web.asked) == 2   # stops at the total


def test_reading_again_stops_when_a_pass_finds_nobody_new(tmp_path):
    page = "<p>9 partners</p>" + apollo_card("a", "Alpha")
    web = ShuffledWeb([page, page, page, page])
    cards = directories.partners(db.connect(tmp_path / "t.db"), web, "apollo_partners")
    assert [c["name"] for c in cards] == ["Alpha"] and len(web.asked) == 2          # never all 4 passes


@pytest.mark.parametrize("place, region", [("Eskilstuna, SE", "Nordics"), ("Tromsø, NO", "Nordics"), ("NL", "Netherlands"),
                                           ("Dublin, IE", "Ireland"), ("Dubai, AE", "UAE"), ("Wilmington, DE", "US"),
                                           ("Berlin, DE", None), ("Bangalore, IN", None), ("London, GB", None)])
def test_two_letter_country_codes(place, region):
    from gtm import clean
    assert clean.mentions_region(place, ["US", "Ireland", "Netherlands", "Nordics", "Canada", "UAE"]) == region


def test_a_rejected_directory_agency_is_not_looked_at_again_next_run(tmp_path):
    """Rejected once its website was known, it comes back next run by name only: still known."""
    conn = db.connect(tmp_path / "t.db")
    lead = Lead(name="Saltmarsh", source="apollo_partners", source_url="https://apollo.example/s",
                website="https://saltmarsh.example")
    engine.remember_not_fit(conn, "agencies", lead, ["country France is not in US"])
    again = Lead(name="Saltmarsh", source="apollo_partners", source_url="https://apollo.example/s")   # no website yet
    assert engine.looked_at_recently(conn, "agencies", engine._key(again.name, again.website), 30)
