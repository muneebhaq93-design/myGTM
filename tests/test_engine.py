"""A whole engine run on a temporary database, with fake sources (no internet)."""
from gtm import db, engine, profiles
from gtm.sources import Lead, Person, Signal

TODAY = "2026-12-23"


def profile():
    p = profiles.load("example.yaml")
    p["sources"] = {k: False for k in p["sources"]}   # no website / Tavily look-ups in the test
    return p


def leads():
    return [
        Lead("Acme Growth", "clay_partners", "https://clay.example/acme", website="https://www.acmegrowth.co.uk",
             country="UK", headcount="12", what_they_do="Clay solutions partner. A GTM engineering agency.",
             people=[Person("Jane Doe", "Founder & CEO", "https://acmegrowth.co.uk/team"),
                     Person("Sam Lee", "Account Executive", "https://acmegrowth.co.uk/team")],   # not a decision maker
             signals=[Signal("new_service", "Launched a Clay service", "https://acmegrowth.co.uk/blog/2026/12/01/x",
                             "2026-12-01"),
                      Signal("news", "Old news", "https://n.example/old", "2026-01-01"),            # too old
                      Signal("news", "No date", "https://n.example/none", "")]),                     # no real date
        Lead("Far Away Agency", "clay_partners", "https://clay.example/far", website="https://far.example",
             country="Brazil", what_they_do="B2B marketing agency"),                                 # wrong region
        Lead("Tiny SaaS", "yc", "https://yc.example/tiny", website="https://tiny.dev", country="New York, NY, USA",
             headcount="4", what_they_do="SaaS for dentists", funding_status="funded", last_funding="YC seed",
             people=[Person("Ann Bee", "Founder/CEO", "https://yc.example/tiny")],
             signals=[Signal("funding", "Raised from Y Combinator (Fall 2026 batch)", "https://yc.example/tiny",
                             "2026-09-01", confidence="high")]),
    ]


def run(conn, monkeypatch, found):
    monkeypatch.setattr(engine, "gather", lambda *a, **k: found)
    return engine.run(conn, profile(), cfg={}, http=object(), today=TODAY)


def test_engine_saves_fits_with_decision_makers_waiting(tmp_path, monkeypatch):
    conn = db.connect(tmp_path / "t.db")
    result = run(conn, monkeypatch, leads())
    assert (result.new_companies, result.new_people, result.not_fit) == (2, 2, 1)
    acme = dict(conn.execute("SELECT * FROM companies WHERE name = 'Acme Growth'").fetchone())
    assert acme["company_type"] == "agency" and acme["domain"] == "acmegrowth.co.uk" and acme["score"] > 25
    jane = dict(conn.execute("SELECT * FROM people WHERE name = 'Jane Doe'").fetchone())
    assert jane["date_added"] is None                         # waits for "Find new people" (Part C)
    assert jane["why_now"] == "New: Launched a Clay service"  # built by code from the best signal
    titles = [r[0] for r in conn.execute("SELECT title FROM signals WHERE company_id = ?", (acme["id"],))]
    assert titles == ["Launched a Clay service"]              # old and undated signals never saved
    assert not conn.execute("SELECT 1 FROM people WHERE name = 'Sam Lee'").fetchone()
    # Brazil fails the first, free check, so it is simply not saved (nothing was spent on it).
    assert not conn.execute("SELECT 1 FROM companies WHERE name = 'Far Away Agency'").fetchone()
    tiny = dict(conn.execute("SELECT * FROM companies WHERE name = 'Tiny SaaS'").fetchone())
    assert tiny["company_type"] == "saas" and tiny["country"] == "US"   # location text -> your region


def test_never_twice_and_never_a_skipped_person_again(tmp_path, monkeypatch):
    conn = db.connect(tmp_path / "t.db")
    run(conn, monkeypatch, leads())
    jane = conn.execute("SELECT id FROM people WHERE name = 'Jane Doe'").fetchone()[0]
    db.mark_not_fit(conn, jane, "Wrong size")
    again = leads()
    again[0].website = "http://acmegrowth.co.uk/about"       # same domain, written differently
    again[0].name = "Acme Growth Ltd"
    again[0].signals.append(Signal("client_win", "Case study: Bigco", "https://acmegrowth.co.uk/c", "2026-12-20"))
    result = run(conn, monkeypatch, again)
    assert conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0] == 2     # no second Acme
    assert result.new_people == 0                                                 # Jane is not added again
    assert conn.execute("SELECT status FROM people WHERE id = ?", (jane,)).fetchone()[0] == "Skip"
    assert result.new_signals == 1                                                # but the new signal is kept


def test_closed_job_ads_are_removed(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    cid = db.upsert_company(conn, "Acme", profile_id="example")
    db.add_signal(conn, cid, "hiring", "Hiring RevOps", url="https://jobs.example/open", signal_date=TODAY)
    db.add_signal(conn, cid, "hiring", "Hiring CRM admin", url="https://jobs.example/closed", signal_date=TODAY)

    class FakeHttp:
        def get(self, url, **kw):
            return type("R", (), {"status_code": 404 if "closed" in url else 200, "url": url})()

    assert engine.recheck_hiring(conn, FakeHttp()) == 1
    assert [r[0] for r in conn.execute("SELECT title FROM signals")] == ["Hiring RevOps"]


def test_tavily_stops_before_the_free_limit(tmp_path, monkeypatch):
    from gtm.sources import tavily
    conn = db.connect(tmp_path / "t.db")
    monkeypatch.setattr(tavily.env, "key", lambda name: "test-key")
    db.use_search(conn, "tavily", 950)
    limits = {"tavily_monthly": 1000, "tavily_keep_spare": 50}
    assert tavily.searches_left(conn, 1000, 50) == 0
    import pytest
    with pytest.raises(tavily.OutOfSearches):
        tavily.search(object(), conn, "acme", limits)


class FakeBoards:
    """A pretend internet: Acme Growth has an Ashby board whose jobs name "Acme Growth";
    a Lever board called "acme-growth" belongs to someone else; everything else is 404."""
    def get(self, url, **kw):
        if url.endswith("/job-board/acmegrowth"):
            data = {"jobs": [{"title": "RevOps Manager", "jobUrl": "https://jobs.ashbyhq.com/acmegrowth/1",
                              "publishedAt": "2026-12-20T09:00:00Z",
                              "descriptionPlain": "At Acme Growth we build outbound for B2B teams."},
                             {"title": "Designer", "jobUrl": "https://jobs.ashbyhq.com/acmegrowth/2",
                              "publishedAt": "2026-12-20T09:00:00Z", "descriptionPlain": "Design role."}]}
        elif "postings/acme-growth" in url:    # same name, different company
            data = [{"text": "RevOps Manager", "hostedUrl": "https://jobs.lever.co/acme-growth/1",
                     "createdAt": 1766217600000, "descriptionPlain": "Acme Grow Farms Inc. needs a farm manager."}]
        else:
            data = None
        ok = data is not None

        class R:
            status_code = 200 if ok else 404
            def raise_for_status(self):
                if not ok:
                    raise RuntimeError("404")
            def json(self):
                return data
        return R()


def test_board_names_are_guessed_from_domain_and_name():
    from gtm.sources import ats
    assert ats.slug_guesses("Acme Growth Ltd", "https://www.acmegrowth.co.uk/about") == ["acmegrowth", "acme-growth"]
    rejected = []
    found = ats.find_boards("Acme Growth", "acmegrowth.co.uk", FakeBoards(), rejected=rejected)
    assert [(board, len(jobs)) for board, jobs in found] == [(("ashby", "acmegrowth"), 2)]
    assert rejected == [("lever", "acme-growth")]                 # its jobs never name Acme Growth
    # A board linked from their own website is kept even if the jobs do not name them.
    assert ats.find_boards("Other Name", "", FakeBoards(), trusted=[("lever", "acme-growth")])[0][0] ==         ("lever", "acme-growth")


def test_board_matches_by_name_or_website():
    from gtm.sources import ats
    job = lambda **kw: ats.Job("x", "t", "", "https://jobs.example/1", "2026-12-20", "ashby", **kw)
    assert ats.board_matches("Bluefinch Partners, Inc.", None, [], board_name="Bluefinch Partners")          # Greenhouse board name
    assert ats.board_matches("Quillmark", None, [job(description="Join Quillmark as our first AE")])
    assert ats.board_matches("Acme", "https://acme.io", [job(description="Apply at www.acme.io/careers")])
    assert not ats.board_matches("Acme", "https://acme.io", [job(description="Acmeville Bakery is hiring")])
    assert not ats.board_matches("Acme", "https://acme.io", [])                             # nothing to check


def test_every_saved_company_gets_its_job_board_checked(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    cid = db.upsert_company(conn, "Acme Growth", profile_id="example", website="https://acmegrowth.co.uk", company_type="agency",
                            country="UK", headcount="12")
    p = profile()
    p["sources"].update({"greenhouse": True, "lever": True, "ashby": True})
    engine.rescore(conn, p, TODAY)
    out = engine.Run()
    engine.check_boards(conn, FakeBoards(), p, TODAY, out)
    titles = [r[0] for r in conn.execute("SELECT title FROM signals WHERE company_id = ?", (cid,))]
    assert titles == ["Hiring RevOps Manager"]                     # only jobs matching your hiring keywords
    assert conn.execute("SELECT value FROM facts WHERE field = 'job_board'").fetchone()[0] == "ashby:acmegrowth"
    assert "1 have a board, 1 new hiring signals" in out.log[-1]


def test_a_saved_board_that_is_not_theirs_is_removed(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    cid = db.upsert_company(conn, "Acme Growth", profile_id="example", website="https://acmegrowth.co.uk", company_type="agency",
                            country="UK", headcount="12")
    db.add_fact(conn, cid, "job_board", "lever:acme-growth", "https://jobs.lever.co/acme-growth")   # an old guess
    p = profile()
    p["sources"].update({"greenhouse": True, "lever": True, "ashby": True})
    engine.rescore(conn, p, TODAY)
    out = engine.Run()
    engine.check_boards(conn, FakeBoards(), p, TODAY, out)
    boards = [r[0] for r in conn.execute("SELECT value FROM facts WHERE field = 'job_board'")]
    assert boards == ["ashby:acmegrowth"] and "1 wrong boards removed" in out.log[-1]
