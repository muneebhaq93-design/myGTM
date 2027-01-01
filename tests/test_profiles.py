"""ICP profiles: presets, the shipped example, saving, the active profile, and that the
code reads types from the profile instead of having them built in."""
import shutil

import pytest

from gtm import cli, db, profiles

SHIPPED = "example.yaml"


def test_shipped_example_is_the_owners_icp():
    p = profiles.load(SHIPPED)
    assert profiles.problems(p) == []
    assert p["goal"] == "job_seeker"
    agency, saas = p["company_types"]
    assert agency["regions"] == ["US", "UK", "Ireland", "Netherlands", "Nordics", "Canada", "UAE"]
    assert (agency["headcount_min"], agency["headcount_max"]) == (5, 30)
    assert agency["include_unknown_size"] is True
    assert saas["regions"] == ["US"] and saas["headcount_max"] == 49           # under 50
    assert "unknown" not in saas["funding_stages"] and "bootstrapped" in saas["funding_stages"]
    # Freshness windows from the spec.
    assert p["signals"]["hiring"]["fresh_days"] == 30
    assert p["signals"]["funding"]["fresh_days"] == 183
    assert p["signals"]["new_service"]["fresh_days"] == 60
    assert p["seniority"] == ["owner", "founder", "ceo", "vp", "head"] and p["max_people_per_company"] == 2
    assert p["functions"] == ["sales", "growth", "marketing", "revops"]


def test_every_preset_gives_a_usable_profile_once_it_has_a_company_type():
    for goal in profiles.PRESETS:
        p = profiles.new_profile(goal, f"Test {goal}")
        assert profiles.problems(p) == ["Add at least one company type (who you want to meet)."]
        p["company_types"] = [{**profiles.new_company_type("shop", "Shop", "Shop owner"), "keywords": ["shop"]}]
        assert profiles.problems(p) == []
        assert set(p["company_types"][0]) >= {"headcount_min", "include_unknown_size", "funding_stages",
                                              "raised_within_months", "hiring_now", "founded_from", "tech_stack"}
    # Presets differ: a writer cares about founder posts, a job seeker about hiring.
    assert profiles.PRESETS["job_seeker"]["signals"]["hiring"]["use"]
    assert not profiles.PRESETS["writer_creator"]["signals"]["hiring"]["use"]
    assert profiles.PRESETS["writer_creator"]["signals"]["founder_posts"]["use"]


def test_problems_are_explained_in_plain_words():
    p = profiles.new_profile("custom", "Bad")
    p["company_types"] = [{**profiles.new_company_type("Bad Key", "X"), "headcount_max": -3,
                           "funding_stages": ["rich"]}]
    p["seniority"] = ["boss"]
    p["signals"]["hiring"]["fresh_days"] = 0
    text = " ".join(profiles.problems(p))
    assert "lowercase" in text and "headcount_max" in text and "unknown funding stage rich" in text
    assert "keyword" in text and "Unknown seniority boss" in text
    assert "fresh_days" in text
    with pytest.raises(ValueError):
        profiles.save(p)


def test_save_list_and_choose_the_active_profile(tmp_path):
    shutil.copy(profiles.PROFILES_DIR / SHIPPED, tmp_path / SHIPPED)
    # The shipped example is only a template: it is never a workspace (nor active) by itself.
    assert profiles.active_file(tmp_path) is None and profiles.list_profiles(tmp_path) == []
    copy_of_it = profiles.from_template(tmp_path)
    assert copy_of_it["name"] == "" and "file" not in copy_of_it and "id" not in copy_of_it
    assert copy_of_it["company_types"] == profiles.load(SHIPPED, tmp_path)["company_types"]

    p = profiles.new_profile("service_provider", "SEO for dentists")
    p["company_types"] = [{**profiles.new_company_type("clinic", "Dental clinic", "Clinic owner"),
                           "keywords": ["dental clinic", "dentist"], "regions": ["UK"], "headcount_max": 20}]
    file = profiles.save(p, tmp_path)
    assert file == "seo-for-dentists.yaml"
    assert [x["name"] for x in profiles.list_profiles(tmp_path)] == ["SEO for dentists"]
    assert len(profiles.list_profiles(tmp_path, include_template=True)) == 2

    profiles.set_active(file, tmp_path)
    again = profiles.active(tmp_path)
    assert again["name"] == "SEO for dentists" and again["company_types"][0]["regions"] == ["UK"]
    assert profiles.type_label(again, "clinic", person=True) == "Clinic owner"
    assert profiles.region_terms(again) == ["UK", "United Kingdom", "Britain", "England", "Scotland", "Wales"]


def test_hand_written_file_with_missing_parts_still_loads(tmp_path):
    (tmp_path / "mini.yaml").write_text(
        "name: Mini\ngoal: writer_creator\ncompany_types:\n  - {key: cafe, label: Cafe, keywords: [cafe]}\n"
        "signals:\n  news: {use: true}\n", encoding="utf-8")
    p = profiles.load("mini.yaml", tmp_path)
    assert profiles.problems(p) == []
    assert p["signals"]["news"]["fresh_days"] == 60                 # default filled in
    assert p["signals"]["hiring"]["use"] is False                  # unlisted signals stay off
    assert p["company_types"][0]["person_label"] == "Cafe decision maker"
    assert not any(p["sources"].values())                          # a finder not listed never runs


def test_region_terms_any_country_and_guessing_a_type():
    p = profiles.load(SHIPPED)
    assert "Sweden" in profiles.region_terms(p) and "United States" in profiles.region_terms(p)
    one = profiles.new_profile("custom", "Anywhere")
    one["company_types"] = [{**profiles.new_company_type("x", "X"), "keywords": ["x"]}]
    assert profiles.region_terms(one) is None                       # no regions = any country
    assert profiles.guess_company_type(p, "A Clay agency for B2B teams") == "agency"
    assert profiles.guess_company_type(p, "AI that reads invoices") == "saas"   # the last type


def test_old_type_names_become_profile_keys(tmp_path):
    path = tmp_path / "old.db"
    conn = db.connect(path)
    cid = db.upsert_company(conn, "Old Co", profile_id="example", company_type="agency")
    db.add_person(conn, cid, "Ann", person_type="agency_owner")
    # An old-style signal, written directly (add_signal now refuses the old kind).
    conn.execute("INSERT INTO signals (company_id, kind, title) VALUES (?, 'agency_news', 'New Clay service')", (cid,))
    conn.commit()
    conn.close()
    conn = db.connect(path)                                         # upgrade runs on connect...
    assert (tmp_path / "pipeline-backup-before-profile-types.db").exists()   # ...after a backup
    assert conn.execute("SELECT person_type FROM people").fetchone()[0] == "agency"
    assert conn.execute("SELECT kind FROM signals").fetchone()[0] == "new_service"


def test_cli_profile_commands(capsys, tmp_path, monkeypatch):
    real_connect = db.connect   # the CLI opens a database: use a temporary one, never the real file
    monkeypatch.setattr(db, "connect", lambda p=tmp_path / "t.db": real_connect(p))
    folder = tmp_path / "profiles"           # only the example profile, made active by hand
    folder.mkdir()
    shutil.copy(profiles.PROFILES_DIR / SHIPPED, folder / SHIPPED)
    monkeypatch.setattr(profiles, "PROFILES_DIR", folder)
    profiles.set_active(SHIPPED)
    cli.main(["profiles"])
    out = capsys.readouterr().out
    assert f"* {SHIPPED}" in out and "[template for + New profile]" in out
    cli.main(["show-profile"])
    out = capsys.readouterr().out
    assert "Agency (Agency owner): US, UK, Ireland, Netherlands, Nordics, Canada, UAE, 5-30 people (unknown size kept)" in out
    assert "SaaS (SaaS founder): US, up to 49 people (unknown size kept), bootstrapped/pre_seed" in out
    assert "Seniority: owner, founder, ceo, vp, head; functions: sales, growth, marketing, revops" in out
    assert "Problems: none" in out
