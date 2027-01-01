"""Part C: "Find new people", the Define ICP page, Claude's filter answer and check-keys.
Nothing here touches the real database, the real profiles folder, the internet or Claude."""
import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from gtm import db, engine, icp_ai, keys, profiles

ROOT = Path(__file__).parent.parent
TODAY = "2026-12-24"


def setup_waiting(conn, n_good=25):
    good = db.upsert_company(conn, "Good Co", profile_id="example", company_type="agency", country="UK", headcount="12")
    bad = db.upsert_company(conn, "Wrong Co", profile_id="example", company_type="agency", country="Brazil")
    for i in range(n_good):
        db.add_person(conn, good, f"Person {i}", role="Founder", person_type="agency", date_added=None)
    db.add_person(conn, bad, "Elsewhere Person", role="Founder", person_type="agency", date_added=None)
    skipped, _ = db.add_person(conn, good, "Skipped Person", role="Founder", person_type="agency", date_added=None)
    db.mark_not_fit(conn, skipped, "Other")
    return good


def test_waiting_people_come_first_and_no_search_is_spent(tmp_path, monkeypatch):
    conn = db.connect(tmp_path / "t.db")
    setup_waiting(conn)
    monkeypatch.setattr(engine, "run", lambda *a, **k: pytest.fail("should not search when enough are waiting"))
    result = engine.find_new_people(conn, profiles.load("example.yaml"), today=TODAY)
    # One press adds the profile's people_per_run (10 by default).
    assert len(result.people) == 10 and result.from_waiting == 10 and not result.searched
    on_today = [r[0] for r in conn.execute("SELECT name FROM people WHERE date_added = ?", (TODAY,))]
    assert len(on_today) == 10 and "Skipped Person" not in on_today and "Elsewhere Person" not in on_today
    # Pressing again adds the next ones (any number of presses a day); then the rest only.
    again = engine.find_new_people(conn, profiles.load("example.yaml"), search=False, today=TODAY)
    last = engine.find_new_people(conn, profiles.load("example.yaml"), search=False, today=TODAY)
    assert len(again.people) == 10 and len(last.people) == 5


def test_search_runs_only_when_not_enough_are_waiting(tmp_path, monkeypatch):
    conn = db.connect(tmp_path / "t.db")
    good = setup_waiting(conn, n_good=3)

    def fake_run(conn_, profile, **kw):     # the engine "finds" two more people
        for name in ("New One", "New Two"):
            db.add_person(conn_, good, name, role="CEO", person_type="agency", date_added=None)
        r = engine.Run()
        r.tavily_used = 4
        return r

    monkeypatch.setattr(engine, "run", fake_run)
    result = engine.find_new_people(conn, profiles.load("example.yaml"), today=TODAY)
    assert result.from_waiting == 3 and result.searched and len(result.people) == 5
    assert result.run.tavily_used == 4


def test_claude_answer_becomes_clean_filters():
    reply = """Here you go:
    {"company_types": [{"key": "Dental Clinic", "label": "Dental clinic", "person_label": "Clinic owner",
      "keywords": ["dental clinic", "dentist"], "regions": ["UK"], "headcount_min": 5, "headcount_max": 20,
      "funding_stages": ["bootstrapped", "space_money"], "hiring_now": true, "founded_from": "soon"}],
     "seniority": ["owner", "emperor"], "functions": ["marketing"], "hiring_keywords": ["dental nurse"],
     "exclusions": []}"""
    f = icp_ai.parse_reply(reply)
    t = f["company_types"][0]
    assert t["key"] == "dental_clinic" and t["regions"] == ["UK"] and (t["headcount_min"], t["headcount_max"]) == (5, 20)
    assert t["funding_stages"] == ["bootstrapped"] and t["hiring_now"] is True and t["founded_from"] is None
    assert f["seniority"] == ["owner"] and f["functions"] == ["marketing"]          # unknown values dropped
    profile = icp_ai.apply(profiles.new_profile("service_provider", "SEO for dentists"), f)
    assert profiles.problems(profile) == []
    with pytest.raises(icp_ai.ClaudeUnavailable):
        icp_ai.parse_reply("Sorry, I cannot help with that.")
    assert "bootstrapped" in icp_ai.build_prompt("job_seeker", "x") and "Job seeker" in icp_ai.build_prompt("job_seeker", "x")


def test_check_keys(monkeypatch):
    class Fake:
        def __init__(self, status, body=None):
            self.status, self.body = status, body or {}
        def get(self, url, **kw):
            body, status = self.body, self.status
            return type("R", (), {"status_code": status, "ok": status == 200, "json": lambda self: body})()

    monkeypatch.setattr(keys.env, "key", lambda name: "")
    assert keys.check_tavily(Fake(200))[0] == "missing"
    assert keys.check_companies_house(Fake(200))[0] == "missing"
    assert keys.check_sec(Fake(200))[0] == "missing"
    monkeypatch.setattr(keys.env, "key", lambda name: "abc")
    assert keys.check_tavily(Fake(200, {"account": {"plan_usage": 25, "plan_limit": 1000}})) == \
        ("ok", "25 of 1000 searches used this month")
    assert keys.check_tavily(Fake(401))[0] == "failed"
    assert keys.check_companies_house(Fake(401))[0] == "failed"
    assert keys.check_sec(Fake(200)) == ("ok", "the SEC accepts our requests (https://www.sec.gov/Archives/edgar/daily-index/)")


@pytest.fixture
def temp_profiles(tmp_path, monkeypatch):
    folder = tmp_path / "profiles"
    folder.mkdir()
    monkeypatch.setattr(profiles, "PROFILES_DIR", folder)
    return folder


def test_a_new_user_lands_on_setup_then_define_icp(temp_profiles, tmp_path, monkeypatch):
    from gtm import env
    real = db.connect
    monkeypatch.setattr(db, "connect", lambda p=tmp_path / "t.db": real(p))
    monkeypatch.setattr(keys, "check_claude", lambda: ("ok", "fake"))
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()      # no .env yet
    assert not at.exception
    assert any("Setup" in m.value and "gtm-title" in m.value for m in at.markdown)
    env.ENV_FILE.write_text("TAVILY_API_KEY=\n", encoding="utf-8")              # Setup done, no profile yet
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert any("Define ICP" in m.value and "gtm-title" in m.value for m in at.markdown)
    assert any("OpenStreetMap contributors" in c.value for c in at.sidebar.caption)


def test_define_icp_page_fill_adjust_save(temp_profiles, monkeypatch):
    monkeypatch.setattr(icp_ai, "fill_filters", lambda goal, text: {
        "company_types": [{**profiles.new_company_type("clinic", "Dental clinic", "Clinic owner"),
                           "keywords": ["dental clinic"], "regions": ["UK"]}],
        "seniority": ["owner"], "functions": [], "hiring_keywords": [], "exclusions": []})
    at = AppTest.from_file(str(ROOT / "views" / "define_icp.py"), default_timeout=30).run()
    at.text_input[0].set_value("SEO for dentists").run()
    next(t for t in at.text_area if t.label == "Who do you want to meet?").set_value("UK dental clinics").run()
    next(b for b in at.button if b.label.startswith("Fill")).click().run()
    at.button_group[0].set_value(["1-10", "11-50"]).run()          # headcount quick pick -> 1 to 50
    assert [n.value for n in at.number_input][:2] == [1, 50]
    next(b for b in at.button if b.label == "Save").click().run()
    assert not at.exception
    saved = profiles.load("seo-for-dentists.yaml", temp_profiles)
    assert saved["company_types"][0]["regions"] == ["UK"] and saved["company_types"][0]["headcount_max"] == 50
    assert profiles.active_file(temp_profiles) == "seo-for-dentists.yaml"


def test_new_profile_from_the_example_template_is_a_new_workspace(temp_profiles):
    """The shipped example is only a template: "+ New profile" can start from a copy of it, and
    saving makes a NEW profile (its own file and id); the example itself never changes."""
    shutil.copy(ROOT / "profiles" / "example.yaml", temp_profiles)
    before = (temp_profiles / "example.yaml").read_text(encoding="utf-8")
    at = AppTest.from_file(str(ROOT / "views" / "define_icp.py"), default_timeout=30).run()
    assert not at.exception
    assert "example.yaml" not in at.selectbox[0].options               # not offered as a profile to edit
    start = next(s for s in at.selectbox if s.label == "Start from")
    start.set_value("template").run()
    next(t for t in at.text_input if t.label == "Profile name").set_value("My agencies").run()
    assert not at.warning                                               # the copy has no problems
    next(b for b in at.button if b.label == "Save").click().run()
    assert not at.exception
    saved = profiles.load("my-agencies.yaml", temp_profiles)
    original = profiles.load("example.yaml", temp_profiles)
    assert saved["id"] == "my-agencies" and saved["company_types"] == original["company_types"]
    assert saved["signals"] == original["signals"] and saved["sources"] == original["sources"]
    assert (temp_profiles / "example.yaml").read_text(encoding="utf-8") == before
    assert profiles.active_file(temp_profiles) == "my-agencies.yaml"
