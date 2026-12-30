"""Fixes before Part 3 (Tavily lag, credits said before spending, the run cap, Form D funds)
and the Setup page. No internet, no Claude, no real keys (see conftest.py)."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from gtm import db, engine, env, keys, profiles
from gtm.sources import Lead, sec, tavily

ROOT = Path(__file__).parent.parent


class FakeTavily:
    """Answers searches with no results and says each cost 1 credit."""
    def __init__(self):
        self.searches = 0

    def post(self, url, json=None, **kw):
        self.searches += 1
        return type("R", (), {"status_code": 200, "raise_for_status": lambda self: None,
                              "json": lambda self: {"results": [], "usage": {"credits": 1}}})()


# ---- Tavily's count lags: "52 + 9 this session" ------------------------------------------------

def test_searches_tavily_does_not_show_yet_are_added_on_top(tmp_path, monkeypatch):
    conn = db.connect(tmp_path / "t.db")
    monkeypatch.setattr(env, "key", lambda name: "tvly-test")
    account = {"used": 52}
    monkeypatch.setattr(tavily, "account_usage", lambda http: (account["used"], 1000))
    assert engine.tavily_status(conn, http=object(), cfg={})["used"] == 52
    for _ in range(9):                                          # a run spends 9 credits...
        tavily.search(FakeTavily(), conn, "x", engine.limits({}))
    status = engine.tavily_status(conn, http=object(), cfg={})  # ...but the account still says 52
    assert (status["account"], status["pending"], status["used"]) == (52, 9, 61)
    assert engine.tavily_used_text(status) == "52 + 9 this session = 61"
    assert "52 + 9 this session = 61 of 1000" in engine.tavily_line(status)
    account["used"] = 58                                        # the account catches up a bit
    status = engine.tavily_status(conn, http=object(), cfg={})
    assert (status["pending"], status["used"]) == (3, 61)
    account["used"] = 70                                        # and more were used elsewhere
    status = engine.tavily_status(conn, http=object(), cfg={})
    assert (status["pending"], status["used"]) == (0, 70) and engine.tavily_used_text(status) == "70"


def test_the_run_cap_covers_every_tavily_use(tmp_path, monkeypatch):
    conn = db.connect(tmp_path / "t.db")
    monkeypatch.setattr(env, "key", lambda name: "tvly-test")
    http = FakeTavily()
    lim = {**engine.limits({}), "run_left": 3, "used_before": 0}
    tavily.people(http, conn, "Acme", lim)
    tavily.job_ads(http, conn, "Acme", ["revops"], lim)
    tavily.news(http, conn, "Acme", lim)
    with pytest.raises(tavily.RunCapReached):                    # the 4th search is refused, whatever it is
        tavily.mentions(http, conn, "now hiring", [], lim)
    assert http.searches == 3


def test_no_search_runs_spend_nothing_and_say_so_first(tmp_path, monkeypatch, capsys):
    from gtm import cli
    conn = db.connect(tmp_path / "t.db")
    monkeypatch.setattr(env, "key", lambda name: "tvly-test")
    p = profiles.load("example.yaml")
    assert engine.may_spend(p, {}) == 25 and engine.may_spend(p, {}, tavily_on=False) == 0
    free = engine.without_tavily(p)
    assert not free["sources"]["tavily"] and not free["sources"]["hubspot_partners"] and p["sources"]["tavily"]
    seen = {}
    monkeypatch.setattr(engine, "gather", lambda c, h, prof, *a, **k: seen.setdefault("p", prof) and [])
    monkeypatch.setattr(tavily, "sync_usage", lambda *a: None)
    engine.run(conn, p, only=["sec_form_d"], cfg={}, http=object(), tavily_on=False)
    assert seen["p"]["sources"]["tavily"] is False
    assert "spends no Tavily credits" in cli.spend_warning(0, "x")
    assert "may spend up to 25 Tavily credits" in cli.spend_warning(25, "discover --no-search")


# ---- SEC Form D: operating companies only ------------------------------------------------------

FORM = """<edgarSubmission><primaryIssuer><entityName>{name}</entityName>
<issuerAddress><city>AUSTIN</city><stateOrCountry>TX</stateOrCountry></issuerAddress></primaryIssuer>
<offeringData><industryGroup><industryGroupType>{industry}</industryGroupType>{fund}</industryGroup>
</offeringData></edgarSubmission>"""
FILING = {"name": "x", "filed": "2026-12-23", "index_url": "https://www.sec.gov/x-index.htm"}


@pytest.mark.parametrize("name, industry, fund, kept", [
    ("Acme Software Inc.", "Other Technology", "", True),
    ("Oak Fund I", "Pooled Investment Fund", "<investmentFundInfo><investmentFundType>Hedge Fund</investmentFundType>"
                                            "</investmentFundInfo>", False),
    ("Main Street Bank", "Commercial Banking", "", False),
    ("Sunny Homes LLC", "Residential", "", False),
    ("Tower Build LLC", "Construction", "", False),
    ("Elm Street Properties LLC", "Other", "", False),        # the name gives it away
    ("Acme Insurance", "Insurance", "", False),
])
def test_form_d_keeps_only_operating_companies(name, industry, fund, kept):
    lead = sec.parse_form(FORM.format(name=name, industry=industry, fund=fund), FILING)
    assert (lead is not None) == kept


def test_saved_funds_and_property_companies_can_be_found(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    ok = db.upsert_company(conn, "Acme Software Inc.", profile_id="example", what_they_do="Industry (SEC Form D): Other Technology")
    bad = db.upsert_company(conn, "Elm Properties LLC", profile_id="example", what_they_do="Industry (SEC Form D): Other Real Estate")
    db.add_person(conn, bad, "Jo Bloggs", role="CEO")
    found = engine.non_operating_companies(conn, "example")
    assert [(c["name"], c["people"]) for c in found] == [("Elm Properties LLC", 1)]
    db.delete_company(conn, bad)
    assert conn.execute("SELECT COUNT(*) FROM people").fetchone()[0] == 0          # people go with it
    assert engine.non_operating_companies(conn, "example") == [] and ok


# ---- Setup -------------------------------------------------------------------------------------

def test_keys_are_saved_to_env_without_losing_comments(tmp_path):
    path = tmp_path / ".env"
    env.save({"TAVILY_API_KEY": "tvly-abc", "SEC_CONTACT_EMAIL": ""}, path)   # new file: from .env.example
    text = path.read_text(encoding="utf-8")
    assert "TAVILY_API_KEY=tvly-abc" in text and "# UK Companies House" in text and "SEC_CONTACT_EMAIL=\n" in text
    env.save({"TAVILY_API_KEY": "", "COMPANIES_HOUSE_API_KEY": "ch-1"}, path)  # empty = keep the saved one
    text = path.read_text(encoding="utf-8")
    assert text.count("TAVILY_API_KEY=") == 1 and "TAVILY_API_KEY=tvly-abc" in text and "COMPANIES_HOUSE_API_KEY=ch-1" in text


def test_claude_check_says_installed_and_signed_in(monkeypatch):
    import subprocess
    monkeypatch.setattr(keys.shutil, "which", lambda name: None)
    state, message = keys.check_claude()
    assert state == "missing" and keys.CLAUDE_LINK in message
    monkeypatch.setattr(keys.shutil, "which", lambda name: "claude")
    answers = {"--version": "2.1 (Claude Code)", "auth": '{"loggedIn": false}'}
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: type("R", (), {
        "returncode": 0, "stdout": answers[cmd[1]], "stderr": ""})())
    assert keys.check_claude()[0] == "failed" and "claude auth login" in keys.check_claude()[1]
    answers["auth"] = '{"loggedIn": true, "subscriptionType": "pro", "email": "secret@example.com"}'
    state, message = keys.check_claude()
    assert state == "ok" and "signed in" in message and "secret" not in message    # never shows your email


def test_setup_page_saves_keys_and_tests_them(monkeypatch, tmp_path):
    real = db.connect
    monkeypatch.setattr(db, "connect", lambda p=tmp_path / "t.db": real(p))   # the Test button opens one
    monkeypatch.setattr(keys, "check_claude", lambda: ("missing", "not installed"))
    monkeypatch.setattr(keys, "check_all", lambda conn=None: [("Tavily", "ok", "52 of 1000"), ("SEC contact email", "missing", "add")])
    at = AppTest.from_file(str(ROOT / "views" / "setup.py"), default_timeout=30).run()
    assert not at.exception
    assert any(keys.CLAUDE_INSTALL["Windows (PowerShell)"] in c.value for c in at.code)   # how to install
    boxes = {t.label: t for t in at.text_input}
    boxes["Tavily API key"].set_value("not-a-key")
    next(b for b in at.button if b.label == "Save keys").click().run()
    assert any("starts with tvly-" in e.value for e in at.error) and not env.ENV_FILE.exists()
    boxes = {t.label: t for t in at.text_input}
    boxes["Tavily API key"].set_value("tvly-good")
    boxes["SEC contact email"].set_value("me@example.com")
    next(b for b in at.button if b.label == "Save keys").click().run()
    assert env.key("TAVILY_API_KEY") == "tvly-good" and env.key("SEC_CONTACT_EMAIL") == "me@example.com"
    assert not any("tvly-good" in m.value for m in at.markdown)                          # never shown
    next(b for b in at.button if b.label == "Test").click().run()
    assert [s.value for s in at.success if "Tavily" in s.value] and any("SEC" in w.value for w in at.warning)
    assert any("only for UK targets" in m.value for m in at.markdown)


# ---- Tests can never wait on the outside world -------------------------------------------------

def test_the_real_database_can_never_be_opened_by_a_test(tmp_path):
    """The guard in conftest.py: the default database, or its path given by hand, stops at once."""
    from conftest import RealDatabaseBlocked
    with pytest.raises(RealDatabaseBlocked):
        db.connect()
    with pytest.raises(RealDatabaseBlocked):
        db.connect(ROOT / "data" / "pipeline.db")
    db.connect(tmp_path / "t.db").close()          # a temp database still works


def test_programs_and_outside_connections_fail_at_once():
    import socket
    import subprocess
    import time
    t = time.time()
    with pytest.raises(RuntimeError, match="must not start programs"):
        subprocess.run(["claude", "--version"])
    with pytest.raises(RuntimeError, match="must not use the internet"):
        socket.create_connection(("api.tavily.com", 443), timeout=30)
    with pytest.raises(RuntimeError, match="must not use the internet"):
        socket.getaddrinfo("www.sec.gov", 443)
    assert time.time() - t < 1                                   # failed fast, nothing waited


def test_a_profile_is_read_once_and_each_caller_gets_its_own_copy(tmp_path):
    import shutil
    shutil.copy(ROOT / "profiles" / "example.yaml", tmp_path / "p.yaml")
    a = profiles.load("p.yaml", tmp_path)
    a["company_types"][0]["regions"].append("Mars")              # changing my copy...
    b = profiles.load("p.yaml", tmp_path)
    assert "Mars" not in b["company_types"][0]["regions"]       # ...never changes the next one
    b["name"] = "Renamed"
    profiles.save(b, tmp_path)                                   # a saved change is read again
    assert profiles.load("p.yaml", tmp_path)["name"] == "Renamed"
