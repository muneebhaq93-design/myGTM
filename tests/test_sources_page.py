"""The Sources page: paste a directory page, Discover sources (Claude Code, faked here) and the
counts per source. Made-up data, temp databases and profiles, never Claude or the internet."""
import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

from gtm import claude, db, discover, profiles, queries

from test_agency_finding import agency_profile

ROOT = Path(__file__).parent.parent
REPLY = json.dumps({"sources": [
    {"name": "Instantly experts", "url": "https://instantly.ai/experts", "companies": 87,
     "names_founders": True, "note": "Outbound agencies"},
    {"name": "Clutch: B2B lead generation agencies", "url": "https://clutch.co/agencies/lead-generation", "companies": "400",
     "names_founders": False, "note": "Reviews of agencies"},
    {"name": "A LinkedIn list", "url": "https://www.linkedin.com/company/x/people", "companies": 50},       # never kept
    {"name": "Clutch again", "url": "https://clutch.co/agencies/lead-generation/", "companies": 400},       # duplicate
    {"name": "Not a link", "url": "clutch dot co"},
]})


def test_claudes_suggestions_are_checked_by_code():
    found = discover.parse_reply("Here you go:\n" + REPLY)
    assert [(s["name"], s["how"], s["finder"]) for s in found] == [
        ("Instantly experts", "finder", "instantly_experts"),
        ("Clutch: B2B lead generation agencies", "paste", "")]
    assert found[1]["companies"] == 400 and found[0]["names_founders"] is True


def test_the_prompt_is_about_this_profile_and_never_linkedin():
    text = discover.build_prompt(agency_profile())
    assert "Agencies" in text and "never LinkedIn" in text and "JSON" in text


def test_discover_asks_claude_with_web_search(monkeypatch):
    seen = {}
    monkeypatch.setattr(claude, "ask", lambda prompt, tools=None: seen.setdefault("tools", tools) and REPLY or REPLY)
    found = discover.discover(agency_profile())
    assert seen["tools"] == ["WebSearch"] and len(found) == 2


def test_keeping_switches_readable_finders_on_and_saves_the_rest_as_paste_sources():
    p = agency_profile()
    p["sources"]["instantly_experts"] = False
    kept, _ = discover.keep(p, discover.parse_reply(REPLY))          # no check possible here: paste
    assert kept["sources"]["instantly_experts"] is True
    assert [s["url"] for s in kept["paste_sources"]] == ["https://clutch.co/agencies/lead-generation"]
    assert p.get("paste_sources") is None                              # the original profile is not changed
    assert len(discover.keep(kept, discover.parse_reply(REPLY))[0]["paste_sources"]) == 1   # never twice


def test_counts_per_source(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    a = db.upsert_company(conn, "Brightkeel", profile_id="agencies", company_type="agency", country="US")
    db.add_fact(conn, a, "found_by", "Smartlead certified partners", "https://smartlead.example/b")
    db.add_fact(conn, a, "listed_in", "Apollo certified partners", "https://apollo.example/b")
    db.add_person(conn, a, "Rosa Lindqvist", role="Founder", person_type="agency")
    conn.execute("UPDATE companies SET score = 45")
    conn.commit()
    got = queries.source_counts(conn, "agencies", {"smartlead_partners": "Smartlead certified partners",
                                                   "apollo_partners": "Apollo certified partners",
                                                   "instantly_experts": "Instantly experts"})
    assert got == {"smartlead_partners": {"companies": 1, "people": 1}, "apollo_partners": {"companies": 1, "people": 1},
                   "instantly_experts": {"companies": 0, "people": 0}}


def open_sources_page(tmp_path, monkeypatch):
    folder = tmp_path / "profiles"
    folder.mkdir()
    p = agency_profile()
    p.pop("file", None)
    profiles.save(p, folder)
    monkeypatch.setattr(profiles, "PROFILES_DIR", folder)
    profiles.set_active("agencies.yaml")
    real = db.connect
    monkeypatch.setattr(db, "connect", lambda path=tmp_path / "t.db": real(path))
    return AppTest.from_file(str(ROOT / "views" / "sources.py"), default_timeout=30).run(), folder


def test_the_sources_page_discovers_and_keeps(tmp_path, monkeypatch):
    monkeypatch.setattr(claude, "ask", lambda prompt, tools=None: REPLY)
    at, folder = open_sources_page(tmp_path, monkeypatch)
    assert not at.exception
    assert any("Each discovery uses some of your Claude plan's limits" in c.value for c in at.caption)
    next(b for b in at.button if b.label == "Discover sources").click().run()
    assert not at.exception
    # Tick both suggestions in the table, then keep them.
    key = "discover_table_agencies"
    at.session_state[key] = {"edited_rows": {0: {"Keep": True}, 1: {"Keep": True}}, "added_rows": [], "deleted_rows": []}
    at.run()
    keep = next(b for b in at.button if b.label.startswith("Keep"))
    assert keep.label == "Keep 2 for Agencies"
    keep.click().run()
    saved = profiles.load("agencies.yaml", folder)
    assert saved["sources"]["instantly_experts"] and saved["paste_sources"][0]["url"].startswith("https://clutch.co")


def test_the_paste_box_is_on_sources_not_today(tmp_path, monkeypatch):
    at, _ = open_sources_page(tmp_path, monkeypatch)
    at.text_area(key="paste_text").input("Brightkeel Growth\nStockholm, Sweden\nbrightkeel.example.com\n").run()
    assert any(c.value.startswith("Found 1 companies: Brightkeel Growth") for c in at.caption)
    assert any(c.value.startswith("Free: only their own websites") for c in at.caption)
    assert "Paste a directory page" not in (ROOT / "views" / "today.py").read_text(encoding="utf-8")


# ---- Find decision makers for saved companies with nobody ------------------------------------------------

def saved_agencies(conn):
    from gtm.sources import Person  # noqa: F401
    rows = {}
    for name, country, score in [("Brightkeel", "US", 55), ("Quillmark", "Canada", 45), ("Lumenfold", None, 20),
                                 ("Saltmarsh", "US", 50)]:
        rows[name] = db.upsert_company(conn, name, profile_id="agencies", company_type="agency", country=country)
        conn.execute("UPDATE companies SET score = ? WHERE id = ?", (score, rows[name]))
    db.add_person(conn, rows["Saltmarsh"], "Rosa Lindqvist", role="Founder", person_type="agency")   # has someone
    conn.commit()
    return rows


def test_founder_search_order_skips_unknown_country_and_people(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    saved_agencies(conn)
    from gtm import engine
    assert [c["name"] for c in engine.nobody_yet(conn, agency_profile())] == ["Brightkeel", "Quillmark"]


def test_find_founders_spends_one_credit_each_up_to_ten_and_never_twice(tmp_path, monkeypatch):
    from gtm import engine, env
    from gtm.sources import Person, tavily
    monkeypatch.setattr(env, "key", lambda name: "tvly-test" if name == "TAVILY_API_KEY" else "")
    asked = []

    def people(http, conn_, company, limits, website="", titles=None):
        db.use_search(conn_, "tavily")
        asked.append(company)
        return [Person("Tom Becker", "Co-founder", "https://www.google.com/search?q=x")] if company == "Brightkeel" else []
    monkeypatch.setattr(tavily, "people", people)
    conn = db.connect(tmp_path / "t.db")
    saved_agencies(conn)
    p = agency_profile()
    assert engine.founders_may_spend(conn, p, 10, cfg={}) == 2          # said before pressing
    run = engine.find_founders(conn, p, 10, http=object(), cfg={})
    assert asked == ["Brightkeel", "Quillmark"] and run.tavily_used == 2 and run.new_people == 1
    assert [x["name"] for x in engine.waiting_people(conn, "agencies") if x["company"] == "Brightkeel"] == ["Tom Becker"]
    # Searched once: not again for 30 days (Quillmark found nobody, it is still skipped).
    assert engine.nobody_yet(conn, p) == [] and engine.founders_may_spend(conn, p, 10, cfg={}) == 0
    steps = queries.last_run(conn, "agencies")
    assert steps is None                                               # a founders run is not "Find new people"


def test_find_founders_takes_at_most_ten_best_first(tmp_path, monkeypatch):
    from gtm import engine, env
    from gtm.sources import tavily
    monkeypatch.setattr(env, "key", lambda name: "tvly-test" if name == "TAVILY_API_KEY" else "")
    asked = []
    monkeypatch.setattr(tavily, "people", lambda http, c, company, *a, **k: (db.use_search(c, "tavily"), asked.append(company), [])[2])
    conn = db.connect(tmp_path / "t.db")
    for i in range(14):
        cid = db.upsert_company(conn, f"Agency {i:02d}", profile_id="agencies", company_type="agency", country="US")
        conn.execute("UPDATE companies SET score = ? WHERE id = ?", (30 + i, cid))
    conn.commit()
    engine.find_founders(conn, agency_profile(), 10, http=object(), cfg={})
    assert asked == [f"Agency {i:02d}" for i in range(13, 3, -1)]       # the 10 best, best first
