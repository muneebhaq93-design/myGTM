"""Finding the right people: titles from websites, the LinkedIn-snippet rule, the Google search
link, solo consultants and the recheck-people clean-up. Made-up people and companies, temp
databases, no internet."""
from urllib.parse import unquote_plus

import pytest

from gtm import db, engine, linkedin, match, people_check, queries
from gtm.sources import Lead, site, tavily

from test_agency_finding import FakeWeb, agency_profile


# ---- Titles from company websites -----------------------------------------------------------

@pytest.mark.parametrize("line, title", [
    ("Co-Founder", "Co-Founder"),
    ("Founder & CEO", "Founder & CEO"),
    ("Chief Executive Officer at Brightkeel, Rosa is the founder of two other firms.", "Chief Executive Officer at Brightkeel"),
    ("Rosa is the founder of Lumenfold, a Brightkeel company.", ""),
    ("She founded the agency in 2019 and leads sales.", ""),
])
def test_only_a_short_title_counts_never_a_word_from_a_sentence(line, title):
    assert site.short_title(line) == title


def test_each_person_gets_their_own_title_from_a_team_page():
    """The card above someone (a CEO whose bio says "founder of ...") never gives them a title."""
    page = ("<h3>Hugo McKenzie</h3><p>Chief Executive Officer</p>"
            "<p>Chief Executive Officer at Brightkeel, Hugo is the founder of Lumenfold, a Brightkeel company.</p>"
            "<h3>Rosa Lindqvist</h3><p>Founder</p><p>Founder of Brightkeel, Rosa is a voice on outbound.</p>"
            "<h3>Tom O'Neill</h3><p>Ran sales at three startups before joining us as head of sales.</p>")
    found = [(p.name, p.title) for p in site.people(page, "https://brightkeel.example/about", "Brightkeel")]
    assert found == [("Hugo McKenzie", "Chief Executive Officer"), ("Rosa Lindqvist", "Founder")]
    assert not any(n in ("Chief Executive Officer", "Founder Of Brightkeel") for n, _ in found)   # titles are not names


# ---- LinkedIn snippets ----------------------------------------------------------------------

def test_a_snippet_counts_only_if_the_company_is_in_the_name_title_company_part():
    results = [
        {"title": "Rosa Lindqvist - Founder & CEO - Brightkeel | LinkedIn", "url": "https://uk.linkedin.com/in/rosa", "content": ""},
        {"title": "Tom Becker - Founder at Brightkeel Growth | LinkedIn", "url": "https://linkedin.com/in/tom", "content": ""},
        {"title": "Ann Bay - Founder - Lumenfold | LinkedIn", "url": "https://linkedin.com/in/ann",
         "content": "Ann has worked with Brightkeel on outbound"},                 # named only in the text
        {"title": "Lena Fischer - CEO - brightkeel.io | LinkedIn", "url": "https://linkedin.com/in/lena", "content": ""},
    ]
    people = tavily.parse_people(results, "Brightkeel", "https://brightkeel.io")
    assert [p.name for p in people] == ["Rosa Lindqvist", "Tom Becker", "Lena Fischer"]
    assert all(p.source_url.startswith("https://www.google.com/search?q=") for p in people)


# ---- The Google search link -----------------------------------------------------------------

@pytest.mark.parametrize("name, company, website, title, query", [
    ("Ruth Abara", "brightkeel rev.ops.", "https://www.brightkeelrevops.example", "Co-founder",
     '"Ruth Abara" ("brightkeel revops" OR brightkeelrevops) co-founder site:linkedin.com/in'),
    ("Tom Becker", "Lumenfold", "https://www.lumenfoldagency.example/", "Co-Founder & CEO",
     '"Tom Becker" ("Lumenfold" OR lumenfoldagency) co-founder site:linkedin.com/in'),
    ("Ann Bay", "Quillmark Software, Inc.", "https://quillmark.example", "Chief Executive Officer",
     '"Ann Bay" ("Quillmark Software" OR quillmark) ceo site:linkedin.com/in'),
    ("Hugo Strand", "3B", "https://3b.example", "Founder", '"Hugo Strand" "3B" founder site:linkedin.com/in'),
    ("Lena Fischer", "The Kettle, a Brightkeel Company", "", "Head of Growth", '"Lena Fischer" "The Kettle" site:linkedin.com/in'),
    ("Mira Lang", "Mira Lang", "https://mirainc.example", "Consultant", '"Mira Lang" consultant site:linkedin.com/in'),
])
def test_the_search_link_is_name_plus_company_or_domain_plus_title(name, company, website, title, query):
    assert linkedin.search_query(name, company, website, title) == query
    assert unquote_plus(linkedin.search_link(name, company, website, title).split("q=", 1)[1]) == query


def test_saved_people_get_the_new_link_on_every_page(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    cid = db.upsert_company(conn, "brightkeel rev.ops.", profile_id="agencies", website="https://brightkeelrevops.example",
                            company_type="agency")
    db.add_person(conn, cid, "Ruth Abara", role="Co-founder", person_type="agency")
    p = queries.all_people(conn, "agencies")[0]
    link = unquote_plus(db.linkedin_link(p, p["company"]))
    assert '"Ruth Abara" ("brightkeel revops" OR brightkeelrevops) co-founder' in link


# ---- Solo consultants -----------------------------------------------------------------------

@pytest.mark.parametrize("name, text, person", [
    ("Mira Lang", "I help B2B teams build Clay workflows.", "Mira Lang"),
    ("Tom Becker", "Independent GTM advisor and Clay expert.", "Tom Becker"),
    ("Saltmarsh Grove", "We're a team of 40 outbound experts.", ""),            # a company with a name-like name
    ("Hugo Strand", "A B2B growth marketing agency.", ""),
    ("Lumen Growth", "I build outbound systems.", ""),                         # a company word
    ("brightkeel.example - Ruth Abara", "I build Clay tables for founders.", "Ruth Abara"),
])
def test_a_solo_consultant_needs_a_persons_name_and_the_directory_saying_so(name, text, person):
    assert match.solo_person(name, text) == person


def test_a_solo_consultants_title_only_comes_from_a_source():
    assert match.solo_title("I'm the founder and an independent consultant") == "Founder/Consultant"
    assert match.solo_title("Clay advisor") == "Consultant"
    assert match.solo_title("Clay tables and outbound") == "unknown"


def test_a_solo_consultant_becomes_their_own_companys_decision_maker(tmp_path, monkeypatch):
    from gtm.sources import clay
    lead = Lead(name="Mira Lang", source="clay_partners", source_url="https://clay.example/mira-lang",
                what_they_do="Clay solutions partner. I help B2B teams build Clay workflows.")
    monkeypatch.setattr(clay, "fetch", lambda http, today=None: [lead])
    monkeypatch.setattr(clay, "partner_location", lambda http, url: "US")
    p = agency_profile()
    p["sources"].update(company_pages=False, tavily=False)
    conn = db.connect(tmp_path / "t.db")
    engine.run(conn, p, cfg={}, http=FakeWeb(), today="2026-12-30")
    people = queries.all_people(conn, "agencies")
    assert [(x["name"], x["role"]) for x in people] == [("Mira Lang", "unknown")]   # no title in the source


# ---- recheck-people (saved people) ------------------------------------------------------------

def test_recheck_people_fixes_a_title_the_page_gives_differently_and_adds_solo_consultants(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    cid = db.upsert_company(conn, "Brightkeel", profile_id="agencies", website="https://brightkeel.example",
                            company_type="agency")
    pid, _ = db.add_person(conn, cid, "Hugo McKenzie", role="Founder", person_type="agency")
    db.add_fact(conn, cid, "role", "Founder", "https://brightkeel.example/about", person_id=pid)
    news, _ = db.add_person(conn, cid, "Ann Bay", role="CEO", person_type="agency")   # from a news story: not re-read
    db.add_fact(conn, cid, "role", "CEO", "https://news.example/story", person_id=news)
    solo = db.upsert_company(conn, "Mira Lang", profile_id="agencies", company_type="agency",
                             what_they_do="Clay solutions partner. I'm an independent Clay consultant.")
    web = FakeWeb({"https://brightkeel.example/about": "<h3>Hugo McKenzie</h3><p>Chief Executive Officer</p>"})
    plan = people_check.plan(conn, web)
    assert [(r["name"], r["role"], r["new_role"]) for r in plan["titles"]] == [("Hugo McKenzie", "Founder", "Chief Executive Officer")]
    assert [s["name"] for s in plan["solo"]] == ["Mira Lang"] and plan["no_title"] == []
    assert web.asked == ["https://brightkeel.example/about"]                      # only the company's own page
    people_check.apply(conn, plan)
    assert conn.execute("SELECT role FROM people WHERE id = ?", (pid,)).fetchone()[0] == "Chief Executive Officer"
    assert conn.execute("SELECT role FROM people WHERE name = 'Ann Bay'").fetchone()[0] == "CEO"
    assert conn.execute("SELECT role FROM people WHERE company_id = ?", (solo,)).fetchone()[0] == "Consultant"
    assert "Title corrected from 'Founder' to 'Chief Executive Officer'" in [h["action"] for h in queries.history(conn, pid)]


def test_recheck_people_adds_missed_decision_makers_up_to_the_limit(tmp_path, monkeypatch):
    from gtm import profiles
    p = agency_profile()
    monkeypatch.setattr(profiles, "list_profiles", lambda **k: [p])
    conn = db.connect(tmp_path / "t.db")
    cid = db.upsert_company(conn, "Brightkeel", profile_id="agencies", website="https://brightkeel.example",
                            company_type="agency")
    pid, _ = db.add_person(conn, cid, "Rosa Lindqvist", role="Founder", person_type="agency")
    db.add_fact(conn, cid, "role", "Founder", "https://brightkeel.example/about", person_id=pid)
    page = ("<h3>Rosa Lindqvist</h3><p>Founder</p><h3>Hugo McKenzie</h3><p>Chief Executive Officer</p>"
            "<h3>Ann Bay</h3><p>Partner</p><h3>Tom Becker</h3><p>Head of Design</p>")
    plan = people_check.plan(conn, FakeWeb({"https://brightkeel.example/about": page}))
    assert [(m["name"], m["role"]) for m in plan["missed"]] == [("Hugo McKenzie", "Chief Executive Officer")]   # limit 2
    people_check.apply(conn, plan)
    hugo = conn.execute("SELECT * FROM people WHERE name = 'Hugo McKenzie'").fetchone()
    assert hugo["date_added"] is None and hugo["profile_id"] == "agencies"          # waits in the queue
