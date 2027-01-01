"""My GTM for any niche: wording and logic come from the profile, never from agencies or GTM.
Made-up profiles (a dental-clinic one), temp databases, no internet, no Claude."""
import copy
from pathlib import Path

from streamlit.testing.v1 import AppTest

from gtm import db, match, profiles
from gtm.sources import tavily

ROOT = Path(__file__).parent.parent


def dental_profile() -> dict:
    p = profiles.new_profile("service_provider", "SEO freelancer: US dental clinics")
    t = profiles.new_company_type("dental_clinic", "Dental clinic", "Clinic owner")
    t.update(keywords=["dental clinic", "dentist", "family dentistry"], regions=["US"], headcount_min=3,
             headcount_max=40, business_type="local")
    p.update(id="dental", company_types=[t])
    return p


def test_new_profiles_get_the_goal_presets_decision_maker_titles():
    assert "Practice Owner" in profiles.new_profile("service_provider", "x")["decision_maker_titles"]
    assert "Hiring Manager" in profiles.new_profile("job_seeker", "x")["decision_maker_titles"]
    assert "Editor in Chief" in profiles.new_profile("writer_creator", "x")["decision_maker_titles"]
    assert "Practice Owner" in profiles.SUGGESTED_TITLES                      # offered on Define ICP
    # A profile saved before these existed keeps its own (none): nothing changes by surprise.
    assert profiles.load("example.yaml")["decision_maker_titles"] == []


def test_a_practice_owner_is_a_decision_maker_for_the_dental_profile():
    p = dental_profile()
    assert match.is_decision_maker(p, "Practice Owner") and match.is_decision_maker(p, "Principal Dentist")
    assert not match.is_decision_maker(p, "Dental Hygienist")


def test_wording_comes_from_the_profile():
    assert profiles.kinds_label(dental_profile()) == "dental clinics"
    two = profiles.load("example.yaml")                                        # two company types
    assert profiles.kinds_label(two) == "companies"
    assert profiles.plural("Agency") == "agencies" and profiles.plural("Law firm") == "law firms"


def test_the_linkedin_people_search_uses_the_profiles_titles(monkeypatch):
    asked = []
    monkeypatch.setattr(tavily, "search", lambda http, conn, query, limits, **k: asked.append(query) or [])
    tavily.people(None, None, "Bright Smile Dental", {}, titles=profiles.search_titles(dental_profile()))
    assert asked[0].startswith('"Bright Smile Dental" owner OR founder OR CEO OR') and '"Practice Owner"' in asked[0]
    assert "site:linkedin.com/in" in asked[0]


def test_a_company_named_with_the_profiles_keywords_is_not_a_solo_person():
    words = profiles.keyword_words(dental_profile())
    assert match.solo_person("Mira Lang", "I help clinics grow.", words) == "Mira Lang"
    assert match.solo_person("Family Dentistry", "I am the dentist here.", words) == ""


def test_not_a_fit_reasons_are_neutral():
    assert "Not GTM" not in db.SKIP_REASONS and "Wrong kind of company" in db.SKIP_REASONS


def test_no_agency_or_gtm_words_on_the_pages():
    """Page files show only wording from the profile or neutral words."""
    for page in ("today", "people", "companies", "sources", "overview", "setup"):
        text = (ROOT / "views" / f"{page}.py").read_text(encoding="utf-8")
        for word in ("agencies", "Agencies", "SaaS", "RevOps", "GTM agency", "founders for saved"):
            assert word not in text.replace("gtm/", ""), (page, word)


def test_the_sources_page_speaks_the_profiles_language(tmp_path, monkeypatch):
    folder = tmp_path / "profiles"
    folder.mkdir()
    profiles.save(dental_profile(), folder)
    monkeypatch.setattr(profiles, "PROFILES_DIR", folder)
    profiles.set_active("seo-freelancer-us-dental-clinics.yaml")
    real = db.connect
    monkeypatch.setattr(db, "connect", lambda p=tmp_path / "t.db": real(p))
    at = AppTest.from_file(str(ROOT / "views" / "sources.py"), default_timeout=30).run()
    assert not at.exception
    assert any("Find decision makers for saved dental clinics with nobody" in m.value for m in at.markdown)


def test_a_new_location_is_one_rule_for_blog_posts_and_news():
    from gtm.sources import site, tavily
    blog = ('<a href="/blog/2026/12/20/we-expand-to-a-second-location">We expand to a second location</a>'
            '<a href="/news/2026/12/21/grand-opening-in-round-rock">Grand opening in Round Rock</a>'
            '<a href="/blog/2026/12/22/now-offering-same-day-crowns">Now offering same-day crowns</a>')
    assert [s.kind for s in site.blog_signals(blog, "https://clinic.example.com")] == [
        "new_location", "new_location", "new_service"]
    assert tavily.kind_of("Bright Smile opens a second clinic in Austin") == "new_location"
    assert tavily.kind_of("Bright Smile launches teeth whitening") == "new_service"
