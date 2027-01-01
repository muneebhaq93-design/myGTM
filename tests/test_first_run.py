"""A new user's first run: Setup > Define ICP > Sources > Today, with the Getting started box.
Temp .env, temp profiles (only the example template) and a temp database: never the real ones."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

from gtm import db, env, profiles

ROOT = Path(__file__).parent.parent


def fresh(tmp_path, monkeypatch):
    import shutil
    folder = tmp_path / "profiles"
    folder.mkdir()
    shutil.copy(ROOT / "profiles" / "example.yaml", folder / "example.yaml")
    monkeypatch.setattr(profiles, "PROFILES_DIR", folder)
    real = db.connect
    monkeypatch.setattr(db, "connect", lambda p=tmp_path / "t.db": real(p))
    from gtm import engine, keys
    monkeypatch.setattr(keys, "check_claude", lambda: ("ok", "fake: installed and signed in"))   # never the real program
    monkeypatch.setattr(engine, "tavily_status", lambda *a, **k: {"account": None, "pending": 0, "used": 0, "limit": 1000,
                                                                  "left": 950, "keep_spare": 50, "from_account": False})


def the_box(at) -> str:
    return next((m.value for m in at.markdown if m.value.startswith("**Getting started**")), "")


def dental():
    p = profiles.new_profile("service_provider", "SEO freelancer: US dental clinics")
    t = profiles.new_company_type("dental_clinic", "Dental clinic", "Clinic owner")
    t.update(keywords=["dental clinic", "dentist"], regions=["US"], business_type="local")
    p["company_types"] = [t]
    return p


def test_the_getting_started_box_follows_the_four_steps(tmp_path, monkeypatch):
    fresh(tmp_path, monkeypatch)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not at.exception and "**▶ 1. Setup" in the_box(at)
    env.ENV_FILE.write_text("TAVILY_API_KEY=\n", encoding="utf-8")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert "✓ 1. Setup" in the_box(at) and "**▶ 2. Define ICP" in the_box(at)
    profiles.set_active(profiles.save(dental()))
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert "**▶ 3. Sources" in the_box(at) and "(next step)" in the_box(at)
    p = profiles.active()
    p["paste_sources"] = [{"name": "Clinic list", "url": "https://clinics.example/list"}]
    profiles.save(p)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert "**▶ 4. Today" in the_box(at)


def test_a_new_profile_starts_with_only_the_two_helpers_on():
    p = profiles.new_profile("custom", "x")
    assert [k for k, v in p["sources"].items() if v] == ["tavily", "company_pages"]
    assert profiles.finders_on(p) == []


def test_today_without_finders_says_where_to_go_and_does_not_press(tmp_path, monkeypatch):
    fresh(tmp_path, monkeypatch)
    env.ENV_FILE.write_text("", encoding="utf-8")
    profiles.set_active(profiles.save(dental()))
    at = AppTest.from_file(str(ROOT / "views" / "today.py"), default_timeout=30).run()
    assert not at.exception
    assert next(b for b in at.button if b.label == "Find new people").disabled
    assert any("has no finders yet" in i.value for i in at.info)
    assert any("Tavily: no key yet (see Setup)" in m.value for m in at.markdown)


def test_pages_that_need_a_profile_point_to_define_icp(tmp_path, monkeypatch):
    fresh(tmp_path, monkeypatch)
    for page in ("today", "people", "companies", "sources"):
        at = AppTest.from_file(str(ROOT / "views" / f"{page}.py"), default_timeout=30).run()
        assert not at.exception, page
        assert any("You have no profile yet" in i.value for i in at.info), page
        assert not [b for b in at.button if b.label in ("Find new people", "Discover sources")], page


def test_the_template_never_makes_a_new_user_skip_define_icp(tmp_path, monkeypatch):
    """The shipped example is only a template: a new user with keys saved still lands on Define ICP."""
    fresh(tmp_path, monkeypatch)
    env.ENV_FILE.write_text("TAVILY_API_KEY=\n", encoding="utf-8")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert any("Define ICP" in m.value and "gtm-title" in m.value for m in at.markdown)
