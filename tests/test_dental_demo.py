"""My GTM outside GTM, end to end in demo mode: the made-up profile "SEO freelancer, US dental
clinics" goes Discover sources > Keep > may it be read > read by Claude > filters > people > Today.

Everything is made up: pages from data/demo/web.yaml (example.com sites only), Claude's answers
from data/demo/claude.yaml. No internet, no real Claude, no real data (a temp demo folder)."""
from pathlib import Path
from urllib.parse import urlparse

import pytest
from streamlit.testing.v1 import AppTest

from gtm import claude, config, db, demo, env, offline, profiles, queries
from gtm.sources import web

ROOT = Path(__file__).parent.parent
DENTAL = "demo-dental-seo"


@pytest.fixture
def dental_demo(tmp_path, monkeypatch):
    """A fresh demo folder with the dental profile active, the made-up web and the made-up Claude.
    Returns (the shared made-up web, the list of every request sent to "Claude")."""
    run = tmp_path / "run"
    demo.build(run)
    monkeypatch.setattr(profiles, "PROFILES_DIR", run / "profiles")
    monkeypatch.setattr(env, "ENV_FILE", run / ".env")
    real = db.connect
    monkeypatch.setattr(db, "connect", lambda p=run / "demo.db": real(p))
    monkeypatch.setattr(config, "DEMO", True)
    pages = offline.DemoWeb()                       # one made-up web, so the test sees every address asked for
    monkeypatch.setattr(web, "session", lambda: pages)
    prompts = []
    monkeypatch.setattr(claude, "ask", lambda prompt, tools=None, **k: prompts.append(prompt) or
                        offline.demo_answer(prompt, tools))
    profiles.set_active("demo-dental-seo.yaml")
    return pages, prompts


def page(name: str) -> AppTest:
    return AppTest.from_file(str(ROOT / "views" / f"{name}.py"), default_timeout=120).run()


def test_the_dental_profile_goes_from_discover_to_today(dental_demo):
    pages, prompts = dental_demo
    # 1. Today: no finders yet, so Find new people is off and points to Sources.
    at = page("today")
    assert not at.exception
    assert next(b for b in at.button if b.label == "Find new people").disabled
    assert any("no finders yet" in i.value for i in at.info)

    # 2. Sources: Discover sources (Claude's made-up answer) suggests three lists.
    at = page("sources")
    next(b for b in at.button if b.label == "Discover sources").click().run()
    assert not at.exception and "PUBLIC directories or lists" in prompts[0]

    # 3. Keep all three: the may-it-be-read check decides how each one is used.
    at.session_state[f"discover_table_{DENTAL}"] = {
        "edited_rows": {0: {"Keep": True}, 1: {"Keep": True}, 2: {"Keep": True}}, "added_rows": [], "deleted_rows": []}
    at.run()
    next(b for b in at.button if b.label.startswith("Keep")).click().run()
    said = " ".join(m.value for m in at.markdown if m.value.startswith("- **"))
    assert not at.exception
    assert "**US Family Dentists (made up)**: read by Claude (robots.txt allows it" in said
    assert "**Clinic Ratings (made up)**: paste (its terms forbid automated access" in said
    assert "**Dental Guide (made up)**: paste (its robots.txt" in said
    p = profiles.active()
    assert [s["name"] for s in p["claude_sources"]] == ["US Family Dentists (made up)"]
    assert {s["name"] for s in p["paste_sources"]} == {"Clinic Ratings (made up)", "Dental Guide (made up)"}

    # 4. Today: Find new people reads the list with Claude (both pages), checks every clinic
    #    against the profile's filters, reads their own websites and adds the clinic owners.
    at = page("today")
    next(b for b in at.button if b.label == "Find new people").click().run()
    assert not at.exception and any("4 new people added" in s.value for s in at.success)
    conn = db.connect()
    people = {(x["name"], x["role"], x["company"]) for x in queries.todays_people(conn, DENTAL)}
    assert people == {("Ana Placeholder", "Practice Owner", "Bright Smile Family Dental"),
                      ("Ben Sample", "Principal Dentist", "Oakview Dental Care"),
                      ("Cara Demo", "Owner", "Cedar Park Dentistry"),            # from its own Team page
                      ("Finn Placeholder", "Practice Owner", "Maple Street Dental")}
    companies = {c["name"]: c for c in queries.all_companies(conn, DENTAL)}
    assert set(companies) == {"Bright Smile Family Dental", "Oakview Dental Care", "Cedar Park Dentistry",
                              "Maple Street Dental"}
    assert all(c["country"] == "US" for c in companies.values())

    # What did not get in, and why: too big, wrong country, software (wrong group), made up by Claude.
    steps = {s["company"]: s for s in queries.last_run(conn, DENTAL)["steps"]}
    assert steps["SmileCorp Dental Group"]["reason"].startswith("too big")
    assert "Lakeside Smiles" not in companies                                 # Toronto: not in the US
    assert [r["name"] for r in queries.wrong_group(conn, DENTAL)] == ["ToothTrack"]
    assert not conn.execute("SELECT 1 FROM looked_at WHERE name LIKE 'Phantom%' UNION "
                            "SELECT 1 FROM companies WHERE name LIKE 'Phantom%'").fetchall()
    assert "Dee Sample" not in {x[0] for x in people}                          # an office manager

    # Dated signals from the clinics' own blogs, kinds from the same rules as news.
    kinds = {r["name"]: r["kind"] for r in conn.execute(
        "SELECT c.name, s.kind FROM signals s JOIN companies c ON c.id = s.company_id WHERE s.profile_id = ?",
        (DENTAL,))}
    assert kinds == {"Bright Smile Family Dental": "new_location", "Oakview Dental Care": "new_service"}
    found_by = conn.execute("SELECT DISTINCT value FROM facts WHERE field = 'found_by'").fetchall()
    assert ("Read by Claude: US Family Dentists (made up)",) in [tuple(r) for r in found_by]

    # 5. Only the made-up web was used; the lists that may not be read were never read.
    hosts = {urlparse(u).hostname for u in pages.asked}
    assert hosts and all(h.endswith(".example.com") for h in hosts)
    assert "https://dentalguide.example.com/clinics" not in pages.asked       # robots.txt said no
    assert pages.asked.count("https://clinicratings.example.com/dentists") == 1   # only the check looked
    reads = [x for x in prompts if "PAGE TEXT:" in x]
    assert len(reads) == 2 and not any("Sunny Day Dental" in x for x in reads)  # page 1 and 2 of the list

    # 6. Sources shows what the list produced.
    at = page("sources")
    table = at.dataframe[-1].value.set_index("Source")
    assert table.loc["US Family Dentists (made up)", "Companies"] == 4
    assert table.loc["US Family Dentists (made up)", "Kind"] == "Read by Claude"


def test_a_second_press_reads_nothing_again(dental_demo):
    """The list's pages are kept a week: pressing again asks Claude nothing and adds nobody twice."""
    pages, prompts = dental_demo
    from gtm import discover, engine
    conn = db.connect()
    found = discover.discover(profiles.active())                    # the made-up Claude answer
    p, _ = discover.keep(profiles.active(), [x for x in found if x["name"].startswith("US Family")], conn, pages)
    profiles.save(p)
    first = engine.find_new_people(conn, profiles.active())
    reads = len(prompts)
    second = engine.find_new_people(conn, profiles.active())
    assert len(first.people) == 4 and len(second.people) == 0 and len(prompts) == reads


def test_demo_mode_never_goes_online_or_asks_the_real_claude(monkeypatch):
    """In demo mode the shared web session and claude.ask are the made-up ones. (The tests stub
    claude.ask, so a separate copy of the real gtm/claude.py is loaded; starting a program is
    blocked in tests, so a real Claude call would fail loudly.)"""
    import importlib.util
    monkeypatch.setattr(config, "DEMO", True)
    assert isinstance(web.session(), offline.DemoWeb)
    assert web.session().get("https://www.google.com/").status_code == 404     # not on the made-up web
    spec = importlib.util.spec_from_file_location("gtm._real_claude", claude.__file__)
    real = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(real)
    with pytest.raises(claude.ClaudeUnavailable, match="Demo mode"):
        real.ask("Something with no made-up answer")
    assert "sources" in real.ask("Find PUBLIC directories or lists of:\n- Dental clinic: dentist")
