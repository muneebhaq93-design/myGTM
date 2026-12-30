"""Separate workspaces per profile: each profile only ever sees its own companies, people and
signals; the wrong-group check; never contacting the same person twice; the one-time upgrade.
All made-up data in temp databases (never data/pipeline.db), no internet, no keys."""
import copy
import sqlite3

from gtm import db, engine, match, profiles, queries, split
from gtm.sources import Lead, Person, Signal

TODAY = "2026-12-30"


def two_profiles():
    """An agency profile and a SaaS profile, both made from the shipped example."""
    base = profiles.load("example.yaml")
    agency, saas = copy.deepcopy(base), copy.deepcopy(base)
    agency.update(id="agencies", name="Agencies")
    agency["company_types"] = [t for t in base["company_types"] if t["business_type"] == "agency"]
    saas.update(id="saas", name="SaaS")
    saas["company_types"] = [t for t in base["company_types"] if t["business_type"] == "startup"]
    return agency, saas


class FakeHttp:
    """Answers nothing: every source used in these tests is faked."""
    def get(self, *a, **k):
        raise AssertionError("no web requests in these tests")


def test_people_signals_and_companies_never_cross_over(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    a = db.upsert_company(conn, "Bramblewick", profile_id="agencies", company_type="agency", country="UK")
    s = db.upsert_company(conn, "Quillmark", profile_id="saas", company_type="saas", country="US")
    db.add_person(conn, a, "Rosa Lindqvist", role="Founder", person_type="agency")
    db.add_person(conn, s, "Theo Lang", role="CEO", person_type="saas")
    db.add_signal(conn, a, "new_service", "Launched a Clay service", url="https://a.example/1", signal_date=TODAY)
    db.add_signal(conn, s, "funding", "$4M seed", url="https://s.example/1", signal_date=TODAY)
    # Each row carries its company's profile.
    assert conn.execute("SELECT profile_id FROM people WHERE name = 'Theo Lang'").fetchone()[0] == "saas"
    assert conn.execute("SELECT profile_id FROM signals WHERE title = '$4M seed'").fetchone()[0] == "saas"
    # Every list on every page is one profile's only.
    assert [p["name"] for p in queries.all_people(conn, "agencies")] == ["Rosa Lindqvist"]
    assert [c["name"] for c in queries.all_companies(conn, "saas")] == ["Quillmark"]
    assert queries.todays_people(conn, "saas", None)[0]["name"] == "Theo Lang"
    assert queries.today_stats(conn, "agencies")["total"] == 1
    # The same company can be in two profiles as two separate rows.
    again = db.upsert_company(conn, "Bramblewick", profile_id="saas", company_type="saas")
    assert again != a and db.find_company(conn, "agencies", "Bramblewick")["id"] == a


def test_rescore_and_the_queue_stay_inside_one_profile(tmp_path):
    agency, saas = two_profiles()
    conn = db.connect(tmp_path / "t.db")
    a = db.upsert_company(conn, "Bramblewick", profile_id="agencies", company_type="agency", country="UK",
                          headcount="12")
    s = db.upsert_company(conn, "Quillmark", profile_id="saas", company_type="saas", country="US", headcount="8")
    db.add_person(conn, a, "Rosa Lindqvist", role="Founder", person_type="agency", date_added=None)
    db.add_person(conn, s, "Theo Lang", role="CEO", person_type="saas", date_added=None)
    engine.rescore(conn, agency, TODAY)
    # Only the agency profile's company was scored; the SaaS one is untouched.
    assert conn.execute("SELECT score FROM companies WHERE id = ?", (s,)).fetchone()[0] is None
    assert [p["name"] for p in engine.waiting_people(conn, "agencies")] == ["Rosa Lindqvist"]
    result = engine.find_new_people(conn, agency, search=False, today=TODAY)
    assert [p["name"] for p in result.people] == ["Rosa Lindqvist"]
    assert conn.execute("SELECT date_added FROM people WHERE name = 'Theo Lang'").fetchone()[0] is None


def test_a_finder_not_in_the_profile_never_runs(tmp_path, monkeypatch):
    agency, _ = two_profiles()
    agency["sources"] = {k: k == "clay_partners" for k in agency["sources"]}   # only the Clay directory
    ran = []
    from gtm.sources import clay, sec, yc
    monkeypatch.setattr(clay, "fetch", lambda http, today=None: ran.append("clay") or [])
    monkeypatch.setattr(yc, "fetch", lambda http: ran.append("yc") or [])
    monkeypatch.setattr(sec, "fetch", lambda http, n: ran.append("sec") or [])
    conn = db.connect(tmp_path / "t.db")
    out = engine.Run()
    engine.gather(conn, FakeHttp(), agency, {}, engine.limits({}), None, out)
    assert ran == ["clay"]
    assert any("Y Combinator" in line and "off in your profile" in line for line in out.log)


def test_wrong_group_rules():
    agency, saas = two_profiles()
    software = {"name": "Loomwell", "what_they_do": "A SaaS platform for marketing agencies"}
    shop = {"name": "Kettlewick", "what_they_do": "A B2B marketing agency for software companies"}
    unclear = {"name": "Saltmarsh", "what_they_do": "An agency that builds SaaS"}
    assert match.business_type_of(software) [0] == "startup"           # 2 startup words beat 1 agency word
    assert match.business_type_of(unclear)[0] is None                  # 1 against 1: not clear
    assert "looks like Startup / SaaS" in match.wrong_group(agency, software)
    assert match.wrong_group(agency, shop) is None
    assert match.wrong_group(agency, unclear) is None                  # not clear: the filters decide
    # A source that only lists one kind settles it, whatever the words say.
    assert match.wrong_group(saas, {"name": "Brightkeel"}, source="clay_partners")
    assert match.wrong_group(agency, {"name": "Dunefold"}, source="yc")
    # A profile with an "other" company type takes any kind of business.
    anything = copy.deepcopy(agency)
    anything["company_types"][0]["business_type"] = "other"
    assert match.wrong_group(anything, software) is None


def test_a_wrong_group_lead_is_not_added_and_is_listed(tmp_path, monkeypatch):
    agency, _ = two_profiles()
    agency["sources"] = {k: k == "clay_partners" for k in agency["sources"]}
    agency["sources"]["company_pages"] = False
    lead = Lead(name="Loomwell", source="funding_rss", source_url="https://n.example/1", country="UK",
                headcount="12", what_they_do="SaaS platform and API for marketing agencies",
                people=[Person("Mira Lang", "Founder", "https://n.example/1")],
                signals=[Signal("new_service", "Launched", "https://n.example/1", TODAY)])
    monkeypatch.setattr(engine, "gather", lambda *a, **k: [lead])
    conn = db.connect(tmp_path / "t.db")
    out = engine.run(conn, agency, cfg={}, http=FakeHttp(), today=TODAY, tavily_on=False)
    assert out.wrong_group == 1 and out.new_companies == 0
    assert conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0] == 0
    skipped = queries.wrong_group(conn, "agencies")
    assert skipped[0]["name"] == "Loomwell" and "Startup / SaaS" in skipped[0]["reason"]
    assert queries.wrong_group(conn, "saas") == []


def test_someone_contacted_or_not_a_fit_in_one_profile_is_never_added_in_another(tmp_path):
    agency, saas = two_profiles()
    conn = db.connect(tmp_path / "t.db")
    a = db.upsert_company(conn, "Bramblewick", profile_id="agencies", website="https://bramblewick.example",
                          company_type="agency")
    sent, _ = db.add_person(conn, a, "Rosa Lindqvist", role="Founder", person_type="agency")
    db.set_request_sent(conn, sent, True)
    skipped, _ = db.add_person(conn, a, "Omar Haddad", role="CEO", person_type="agency")
    db.mark_not_fit(conn, skipped, "Other")
    db.add_person(conn, a, "Lucy Tran", role="Founder", person_type="agency")   # shown, not contacted
    # The same company, found again for the SaaS profile.
    s = db.upsert_company(conn, "Bramblewick Ltd", profile_id="saas", website="https://www.bramblewick.example/about",
                          company_type="saas")
    saas["max_people_per_company"] = 5
    found = [Person(n, "Founder", "https://x.example") for n in ("Rosa Lindqvist", "Omar Haddad", "Lucy Tran")]
    assert engine.save_people(conn, saas, s, "saas", found) == 1           # only Lucy (never contacted)
    assert [p["name"] for p in queries.all_people(conn, "saas")] == ["Lucy Tran"]
    # And a queued person is held back once you contact them in another profile.
    q = db.upsert_company(conn, "Quillmark", profile_id="saas", company_type="saas")
    db.add_person(conn, q, "Theo Lang", role="CEO", person_type="saas", date_added=None)
    other = db.upsert_company(conn, "Quillmark", profile_id="agencies", company_type="agency")
    theo, _ = db.add_person(conn, other, "Theo Lang", role="CEO", person_type="agency")
    db.set_status(conn, theo, "Connected")
    assert "Theo Lang" not in [p["name"] for p in engine.waiting_people(conn, "saas")]


def test_people_per_run_is_checked():
    p = profiles.load("example.yaml")
    assert p["people_per_run"] == 10 and profiles.problems(p) == []
    p["people_per_run"] = 0
    assert "people_per_run must be a whole number from 1 to 50." in profiles.problems(p)


def test_the_profile_id_is_saved_in_the_file_and_survives_a_rename(tmp_path):
    p = profiles.load("example.yaml")
    assert p["id"] == "example"                         # an older file: its file name
    p.pop("file")
    p["name"] = "Renamed later"
    file = profiles.save({**p, "id": "example"}, tmp_path)
    assert profiles.load(file, tmp_path)["id"] == "example"
    (tmp_path / file).rename(tmp_path / "something-else.yaml")
    assert profiles.load("something-else.yaml", tmp_path)["id"] == "example"


def test_an_existing_database_is_upgraded_into_the_active_profile(tmp_path):
    """A database made before workspaces: every row joins the active profile, nothing is lost,
    and a backup is saved first."""
    path = tmp_path / "pipeline.db"
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE companies (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, website TEXT,
            domain TEXT, company_type TEXT, country TEXT, headcount TEXT, founded_year INTEGER,
            funding_status TEXT DEFAULT 'unknown', last_funding TEXT, tech_stack TEXT, what_they_do TEXT,
            research_notes TEXT, score INTEGER, boards_checked_on TEXT, site_checked_on TEXT, date_found TEXT);
        CREATE TABLE people (id INTEGER PRIMARY KEY,
            company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE, name TEXT NOT NULL COLLATE NOCASE,
            person_type TEXT, role TEXT, linkedin_url TEXT, why_now TEXT, why_now_url TEXT, date_added TEXT,
            request_sent INTEGER DEFAULT 0, request_sent_on TEXT, status TEXT DEFAULT 'To connect', skip_reason TEXT,
            next_follow_up TEXT, notes TEXT, pasted_linkedin_text TEXT, icebreakers TEXT, icebreakers_on TEXT,
            researched_on TEXT, UNIQUE(company_id, name));
        CREATE TABLE signals (id INTEGER PRIMARY KEY,
            company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
            person_id INTEGER REFERENCES people(id) ON DELETE CASCADE, kind TEXT NOT NULL, title TEXT NOT NULL,
            detail TEXT, url TEXT, signal_date TEXT, source TEXT, source_date TEXT, confidence TEXT, date_check TEXT,
            UNIQUE(company_id, kind, title, url));
        CREATE TABLE looked_at (key TEXT PRIMARY KEY, name TEXT, reason TEXT, checked_on TEXT);
        INSERT INTO companies (id, name, company_type) VALUES (7, 'Bramblewick', 'agency');
        INSERT INTO people (id, company_id, name, status, request_sent, request_sent_on, next_follow_up)
            VALUES (3, 7, 'Rosa Lindqvist', 'Request sent', 1, '2026-12-20', '2027-01-05');
        INSERT INTO signals (company_id, kind, title) VALUES (7, 'news', 'In the news');
        INSERT INTO looked_at VALUES ('wrong.example', 'Wrong', 'too big', '2026-12-01');
    """)
    old.commit()
    old.close()
    conn = db.connect(path)
    assert (tmp_path / "pipeline-backup-before-profiles.db").exists()
    row = conn.execute("SELECT * FROM people WHERE id = 3").fetchone()
    assert (row["profile_id"], row["status"], row["request_sent_on"], row["next_follow_up"]) == \
        ("example", "Request sent", "2026-12-20", "2027-01-05")              # nothing about them changed
    assert conn.execute("SELECT profile_id, id FROM companies").fetchone()[:] == ("example", 7)
    assert conn.execute("SELECT profile_id FROM signals").fetchone()[0] == "example"
    assert conn.execute("SELECT profile_id, kind FROM looked_at").fetchone()[:] == ("example", "not_fit")
    # Deleting the company still removes its people: the links survived the rebuild.
    db.delete_company(conn, 7)
    assert conn.execute("SELECT COUNT(*) FROM people").fetchone()[0] == 0


# ---- Splitting one profile into two (gtm/split.py) ------------------------------------------

def mixed_database(tmp_path):
    """A mixed profile ('mixed') with agencies, SaaS companies and two that are not clear."""
    conn = db.connect(tmp_path / "t.db")
    rows = {}
    for name, kind, what in [("Bramblewick", "agency", "A Clay agency for B2B teams"),
                             ("Quillmark", "saas", "SaaS platform and API for invoices"),
                             ("Dunefold", "agency", ""),                      # from the YC list: not clear
                             ("Kettlebrook", "saas", "An online store and ecommerce brand"),   # not clear
                             ("Saltmarsh", None, "")]:                         # no type: not clear
        rows[name] = db.upsert_company(conn, name, profile_id="mixed", company_type=kind, what_they_do=what)
    db.add_signal(conn, rows["Dunefold"], "funding", "Raised from Y Combinator", url="https://yc.example/d",
                  signal_date=TODAY, source="yc")
    db.add_signal(conn, rows["Quillmark"], "funding", "$4M seed", url="https://q.example/1", signal_date=TODAY,
                  source="funding_rss")
    rosa, _ = db.add_person(conn, rows["Bramblewick"], "Rosa Lindqvist", role="Founder", person_type="agency")
    db.set_request_sent(conn, rosa, True)
    db.set_follow_up(conn, rosa, "2027-01-08")
    theo, _ = db.add_person(conn, rows["Quillmark"], "Theo Lang", role="CEO", person_type="saas")
    db.mark_not_fit(conn, theo, "Wrong size")
    db.add_person(conn, rows["Dunefold"], "Ines Duarte", role="Founder", person_type="agency")
    conn.execute("INSERT INTO looked_at (profile_id, key, name, reason, checked_on) "
                 "VALUES ('mixed', 'big.example', 'Big', 'too big', ?)", (TODAY,))
    conn.commit()
    return conn, rows


def test_the_split_sorts_by_type_and_keeps_every_status_and_date(tmp_path):
    agency, saas = two_profiles()
    conn, rows = mixed_database(tmp_path)
    before = {r["name"]: dict(r) for r in conn.execute("SELECT * FROM people")}
    plan = {s["name"]: s for s in split.plan(conn, "mixed", {"agency": agency, "saas": saas})}
    assert conn.execute("SELECT COUNT(*) FROM companies WHERE profile_id = 'mixed'").fetchone()[0] == 5  # plan only
    assert plan["Bramblewick"]["to"] == "agencies" and plan["Quillmark"]["to"] == "saas"
    assert {n for n, s in plan.items() if s["to"] == profiles.CHECK_THESE} == {"Dunefold", "Kettlebrook", "Saltmarsh"}
    assert "only lists startups" in plan["Dunefold"]["reason"]
    split.run(conn, "mixed", {"agency": agency, "saas": saas})
    assert [p["name"] for p in queries.all_people(conn, "agencies")] == ["Rosa Lindqvist"]
    assert [p["name"] for p in queries.all_people(conn, "saas")] == ["Theo Lang"]
    assert conn.execute("SELECT profile_id FROM signals WHERE title = '$4M seed'").fetchone()[0] == "saas"
    # Every status, Request sent date, follow-up date and Not a fit is exactly as it was.
    after = {r["name"]: dict(r) for r in conn.execute("SELECT * FROM people")}
    for name in before:
        assert {k: v for k, v in after[name].items() if k != "profile_id"} == \
               {k: v for k, v in before[name].items() if k != "profile_id"}, name
    # The "didn't fit" memory is copied to both new profiles.
    assert {r[0] for r in conn.execute("SELECT profile_id FROM looked_at")} >= {"agencies", "saas"}
    assert conn.execute("SELECT COUNT(*) FROM companies WHERE profile_id = 'mixed'").fetchone()[0] == 0


def test_check_these_is_picked_by_hand(tmp_path):
    agency, saas = two_profiles()
    conn, rows = mixed_database(tmp_path)
    split.run(conn, "mixed", {"agency": agency, "saas": saas})
    waiting = {c["name"]: c for c in split.check_these(conn)}
    assert set(waiting) == {"Dunefold", "Kettlebrook", "Saltmarsh"}
    assert [p["name"] for p in waiting["Dunefold"]["people"]] == ["Ines Duarte"]
    split.move_company(conn, rows["Dunefold"], saas)            # you pick: it is a SaaS startup
    ines = conn.execute("SELECT * FROM people WHERE name = 'Ines Duarte'").fetchone()
    assert (ines["profile_id"], ines["person_type"]) == ("saas", "saas")
    assert conn.execute("SELECT profile_id FROM signals WHERE company_id = ?", (rows["Dunefold"],)).fetchone()[0] == "saas"
    assert "Dunefold" not in {c["name"] for c in split.check_these(conn)}
    # A profile can never get two companies with the same name.
    db.upsert_company(conn, "Saltmarsh", profile_id="agencies", company_type="agency")
    import pytest
    with pytest.raises(ValueError, match="already has a company called Saltmarsh"):
        split.move_company(conn, rows["Saltmarsh"], agency)


def test_an_archived_profile_is_kept_but_not_offered(tmp_path):
    p = profiles.load("example.yaml")
    p.pop("file")
    profiles.save({**p, "name": "Old mixed", "id": "old-mixed", "archived": True}, tmp_path)
    profiles.save({**p, "name": "Agencies", "id": "agencies"}, tmp_path)
    assert [x["name"] for x in profiles.list_profiles(tmp_path)] == ["Agencies"]
    assert len(profiles.list_profiles(tmp_path, include_archived=True)) == 2
    assert profiles.active_file(tmp_path) == "agencies.yaml"     # never falls back to an archived one


# ---- Part 3: Find new people per profile, and the profile switcher -------------------------

def queue(conn, profile_id, kind, company, n):
    cid = db.upsert_company(conn, company, profile_id=profile_id, company_type=kind, country="US", headcount="12",
                            funding_status="funded")
    for i in range(n):
        db.add_person(conn, cid, f"{company} Person {chr(65 + i // 26)}{chr(65 + i % 26)}", role="Founder",
                      person_type=kind, date_added=None)
    return cid


def test_three_presses_in_a_row_add_new_people_each_time_queue_first(tmp_path, monkeypatch):
    agency, saas = two_profiles()
    conn = db.connect(tmp_path / "t.db")
    queue(conn, "saas", "saas", "Quillmark", 25)
    queue(conn, "agencies", "agency", "Bramblewick", 4)
    runs = []

    def fake_run(conn_, profile, **kw):          # a "search" that finds 3 more people for this profile
        runs.append(profile["id"])
        queue(conn_, profile["id"], "saas", f"Found Co {len(runs)}", 3)
        return engine.Run()
    monkeypatch.setattr(engine, "run", fake_run)

    presses = [engine.find_new_people(conn, saas, today=TODAY) for _ in range(3)]
    assert [len(p.people) for p in presses] == [10, 10, 5]           # at most people_per_run (10) each
    assert runs == ["saas"] and presses[2].searched                    # searched only once the queue was empty
    assert not presses[0].searched and not presses[1].searched         # queue first: no credits spent
    names = [x["name"] for p in presses for x in p.people]
    assert len(names) == len(set(names)) == 25                         # nobody twice
    # The agency profile's queue was never touched (once scored, its 4 are still waiting).
    engine.rescore(conn, agency, TODAY)
    assert len(engine.waiting_people(conn, "agencies")) == 4
    assert queries.today_stats(conn, "agencies", TODAY)["added_today"] == 0


def test_the_sidebar_switcher_changes_the_active_profile(tmp_path, monkeypatch):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest
    from gtm import env
    folder = tmp_path / "profiles"
    folder.mkdir()
    agency, saas = two_profiles()
    for p in (agency, saas):
        p.pop("file", None)
        profiles.save(p, folder)
    profiles.set_active("agencies.yaml", folder)
    monkeypatch.setattr(profiles, "PROFILES_DIR", folder)
    env.ENV_FILE.write_text("TAVILY_API_KEY=\n", encoding="utf-8")   # Setup done, so Today opens
    real = db.connect
    monkeypatch.setattr(db, "connect", lambda p=tmp_path / "t.db": real(p))
    queue(real(tmp_path / "t.db"), "saas", "saas", "Quillmark", 1)
    root = Path(__file__).parent.parent
    at = AppTest.from_file(str(root / "app.py"), default_timeout=30).run()
    assert not at.exception
    switch = at.sidebar.selectbox(key="profile_switch")
    assert switch.value == "agencies.yaml" and set(switch.options) == {"Agencies", "SaaS"}
    switch.set_value("saas.yaml").run()
    assert (folder / "active.txt").read_text().strip() == "saas.yaml"
    assert any("SaaS ·" in m.value for m in at.markdown)                 # Today now shows the SaaS workspace
    assert not any("Agencies ·" in m.value for m in at.markdown)


# ---- A real engine run (fake finders, no network) where a lead fails the filters --------------

def test_a_real_engine_run_with_a_lead_that_fails_the_filters(tmp_path, monkeypatch):
    """The whole engine.run, through Find new people, as the Today button calls it: one lead fits,
    one passes the first check but fails the full one (its country stays unknown), so the run
    must remember it for THIS profile and carry on. Only the fake Clay finder is on; nothing
    reaches the internet and no Tavily credit is spent."""
    agency, _ = two_profiles()
    agency["sources"] = {k: k == "clay_partners" for k in agency["sources"]}
    from gtm.sources import clay
    fits = Lead(name="Bramblewick", source="clay_partners", source_url="https://clay.example/bramblewick",
                website="https://bramblewick.example", country="UK", headcount="12",
                what_they_do="A Clay agency for B2B teams",
                people=[Person("Rosa Lindqvist", "Founder", "https://clay.example/bramblewick")],
                signals=[Signal("new_service", "Launched a Clay service", "https://bramblewick.example/blog/1", TODAY)])
    fails = Lead(name="Saltmarsh", source="clay_partners", source_url="https://clay.example/saltmarsh",
                 website="https://saltmarsh.example", headcount="9", what_they_do="An outbound agency",
                 people=[Person("Omar Haddad", "Founder", "https://clay.example/saltmarsh")])   # no country
    monkeypatch.setattr(clay, "fetch", lambda http, today=None: [fits, fails])
    monkeypatch.setattr(clay, "partner_location", lambda http, url: "")   # the country is still unknown
    conn = db.connect(tmp_path / "t.db")

    result = engine.find_new_people(conn, agency, today=TODAY, cfg={}, http=FakeHttp())
    assert result.searched and result.run.new_companies == 1 and result.run.not_fit == 1
    assert [p["name"] for p in result.people] == ["Rosa Lindqvist"]
    row = conn.execute("SELECT * FROM looked_at WHERE name = 'Saltmarsh'").fetchone()
    assert (row["profile_id"], row["kind"]) == ("agencies", "not_fit") and "country unknown" in row["reason"]
    # Nothing half-saved: the misfit is not a company, and the saved one is fully scored.
    assert [r[0] for r in conn.execute("SELECT name FROM companies")] == ["Bramblewick"]
    assert conn.execute("SELECT score FROM companies").fetchone()[0] > 0
    assert db.searches_used(conn, "tavily") == 0 and result.run.tavily_used == 0
    # Pressing again: the misfit is remembered for this profile, so it is not looked at again.
    again = engine.find_new_people(conn, agency, today=TODAY, cfg={}, http=FakeHttp())
    assert again.run.not_fit == 0 and again.people == []
