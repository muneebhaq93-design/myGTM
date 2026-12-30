"""Nothing about the owner is hard-coded (About me drives the ice breakers), the structured
About me, and decision makers by title with a per-company limit. No internet, no Claude."""
import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

from gtm import about_me, claude, db, engine, icebreakers, profiles
from gtm.sources import Person

ROOT = Path(__file__).parent.parent
OWNER_WORDS = ["GTM", "RevOps", "Clay", "Claude Code", "GoHighLevel", "job seeker", "go-to-market"]
SEO_ME = {"what_i_do": "Freelance SEO writer, 6 years, mostly UK dental and health clinics",
          "what_i_want": "New clinic clients for SEO content",
          "topics": ["local SEO", "Google reviews", "patient emails"],
          "stay_away": ["dental treatments", "implants"],
          "proof": ["Took a Leeds clinic from page 3 to page 1"], "tone": "friendly"}


def seo_writer():
    p = profiles.new_profile("service_provider", "SEO writer: UK dental clinics")
    p["company_types"] = [{**profiles.new_company_type("dental_clinic", "Dental clinic", "Practice owner"),
                           "keywords": ["dental clinic", "dentist"], "regions": ["UK"]}]
    p["about_me"] = SEO_ME
    return p


def clinic(conn):
    cid = db.upsert_company(conn, "Smile Dental", profile_id="example", website="https://smile.example", company_type="dental_clinic")
    pid, _ = db.add_person(conn, cid, "Priya Shah", role="Practice Owner", person_type="dental_clinic")
    conn.execute("INSERT INTO research (company_id, person_id, kind, title, detail, url, source, found_on) VALUES "
                 "(?, ?, 'post', 'Priya Shah | We now have 200 Google reviews', 'Thank you to every patient who left "
                 "a review', 'https://www.google.com/search?q=x', 'linkedin_snippet', '2026-12-25')", (cid, pid))
    conn.commit()
    return pid


# ---- 1. Nothing about the owner is in the code -------------------------------------------------

def test_the_prompt_for_another_user_has_nothing_of_the_owner(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    pid = clinic(conn)
    prompt = icebreakers.build_prompt(conn, pid, icebreakers.facts_for(conn, pid), seo_writer())
    for word in OWNER_WORDS:
        assert word.lower() not in prompt.lower().replace("my gtm", ""), word
    assert "Topics I can talk about: local SEO; Google reviews; patient emails" in prompt
    assert "Stay away from: dental treatments; implants" in prompt and "Tone: friendly" in prompt
    assert "Service provider" in prompt and "never pitch" in prompt


def test_the_rules_file_and_checks_have_no_owner_words():
    rules = icebreakers.RULES_FILE.read_text(encoding="utf-8").replace("My GTM", "")
    code = (ROOT / "gtm" / "icebreakers.py").read_text(encoding="utf-8").replace("My GTM", "")
    # "Claude Code" (the tool that writes them) and "job seeker" (a goal preset anyone can pick)
    # are product words, not the owner's: only the owner's own topics must never be in the code.
    for word in ["GTM", "RevOps", "Clay", "GoHighLevel", "go-to-market", "growth"]:
        assert word.lower() not in rules.lower() and word.lower() not in code.lower(), word


def test_stay_away_and_angle_come_from_about_me(tmp_path):
    facts = [{"id": "F1", "text": "[post] Priya Shah | We now have 200 Google reviews", "url": "", "date": "",
              "source": "linkedin_snippet", "kind": "post", "by_them": True}]
    reply = {"icebreakers": [
        {"kind": "question", "fact": "F1", "angle": "Google reviews",
         "text": "200 Google reviews is a lot for one practice. Did you ask every patient after their visit?"},
        {"kind": "question", "fact": "F1", "angle": "local SEO",
         "text": "With 200 Google reviews, do patients ask you about implants?"},          # a stay-away topic
    ]}
    w = icebreakers.parse_reply(json.dumps(reply), facts, "Priya Shah Smile Dental", SEO_ME)
    assert len(w.icebreakers) == 1 and "stay-away topic (implants)" in " ".join(w.dropped)
    w = icebreakers.parse_reply(json.dumps({"icebreakers": [{**reply["icebreakers"][0], "angle": "dentistry"}]}),
                                facts, "", SEO_ME)
    assert "connects to your topics" in " ".join(w.dropped)                          # angle not one of the topics


# ---- 2. Structured About me ---------------------------------------------------------------------

def test_an_old_single_box_becomes_what_i_do_and_the_text_stays_compact():
    me = about_me.normalize("GTM person. Builds tools.")
    assert me["what_i_do"] == "GTM person. Builds tools." and me["topics"] == [] and me["tone"] == "casual"
    me = about_me.normalize({"topics": ["a" * 300] + [f"t{i}" for i in range(10)], "tone": "x" * 300})
    assert len(me["topics"]) == about_me.MAX_ITEMS and len(me["topics"][0]) == about_me.MAX_CHARS
    assert len(about_me.compact(SEO_ME)) < 400 and "Proof points: Took a Leeds clinic" in about_me.compact(SEO_ME)


def test_fill_about_me_with_claude(monkeypatch):
    monkeypatch.setattr(claude, "ask", lambda prompt: 'Sure: {"what_i_do": "SEO writer", "topics": ["local SEO"], '
                                                      '"stay_away": ["implants"], "tone": "friendly", "extra": 1}')
    me = about_me.fill("I write SEO content for dentists")
    assert me["what_i_do"] == "SEO writer" and me["stay_away"] == ["implants"] and "extra" not in me
    assert "Never invent results" in about_me.build_prompt("x")


def test_define_icp_about_me_card_fills_and_saves(tmp_path, monkeypatch):
    folder = tmp_path / "profiles"
    folder.mkdir()
    monkeypatch.setattr(profiles, "PROFILES_DIR", folder)
    monkeypatch.setattr(about_me, "fill", lambda text: about_me.normalize(SEO_ME))
    at = AppTest.from_file(str(ROOT / "views" / "define_icp.py"), default_timeout=30).run()
    at.text_input[0].set_value("SEO writer").run()
    next(t for t in at.text_area if t.label.startswith("Describe yourself")).set_value("I write SEO for dentists").run()
    next(b for b in at.button if b.label == "Fill with Claude" and "me_fill" in (b.key or "")).click().run()
    assert any(i.value == SEO_ME["what_i_do"] for i in at.text_input)
    # Keywords are needed before saving: fill the company type the page starts with.
    next(m for m in at.multiselect if m.label == "Type / industry keywords").set_value(["dentist"]).run()
    next(b for b in at.button if b.label == "Save").click().run()
    assert not at.exception
    saved = profiles.load("seo-writer.yaml", folder)
    assert saved["about_me"]["stay_away"] == ["dental treatments", "implants"] and saved["about_me"]["tone"] == "friendly"


# ---- 3. Decision makers by title, at most N per company ----------------------------------------

def owner_rule():
    return {**profiles.load("example.yaml"), "seniority": ["owner", "founder", "ceo", "vp", "head"],
            "functions": ["sales", "growth"], "max_people_per_company": 2}


TEAM = [Person("Lena Fischer", "Partner & General Manager", "https://f.example/about"),
        Person("Marcus Bell", "Partner & Head of ABM", "https://f.example/about"),
        Person("Nadia Okafor", "Co-founder & Head of GTM", "https://f.example/about"),
        Person("Tobias Wren", "Founder & CEO", "https://f.example/about"),
        Person("Hugo Strand", "Partner", "https://f.example/about"),
        Person("Sam Lee", "Head of Sales", "https://f.example/about")]


def test_only_real_decision_makers_best_title_first_two_per_company(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    cid = db.upsert_company(conn, "Larkspur Studio", profile_id="example", company_type="agency")
    assert engine.save_people(conn, owner_rule(), cid, "agency", TEAM) == 2
    kept = [r[0] for r in conn.execute("SELECT name FROM people ORDER BY id")]
    assert kept == ["Tobias Wren", "Nadia Okafor"]                       # best titles; partners never
    assert engine.save_people(conn, owner_rule(), cid, "agency", TEAM) == 0   # the company is full


def test_tidy_people_shows_first_and_protects_people_you_worked_with(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    cid = db.upsert_company(conn, "Larkspur Studio", profile_id="example", company_type="agency")
    ids = {}
    for name, role in [("Tobias Wren", "Founder & CEO"), ("Nadia Okafor", "Co-founder & Head of GTM"),
                       ("Nadia Okafor Co", "founder & Head of GTM"), ("Hugo Strand", "Partner"),
                       ("Marcus Bell", "Partner & Head of ABM"), ("Sam Lee", "Head of Sales")]:
        ids[name], _ = db.add_person(conn, cid, name, role=role, person_type="agency")
    db.set_request_sent(conn, ids["Marcus Bell"], True)                  # you already contacted Marcus
    skipped, _ = db.add_person(conn, cid, "Old Skip", role="Partner", person_type="agency")
    db.mark_not_fit(conn, skipped, "Other")
    plan = {r["name"]: (r["action"], r["why"]) for r in engine.tidy_people(conn, owner_rule())}
    assert plan["Nadia Okafor Co"] == ("remove", "duplicate or broken name")
    assert plan["Hugo Strand"][0] == "remove" and "not a decision maker" in plan["Hugo Strand"][1]
    assert plan["Marcus Bell"][0] == "keep"                              # contacted: never removed
    assert plan["Sam Lee"] == ("remove", "over the limit of 2 per company")
    assert "Nadia Okafor" not in plan                                   # a co-founder: kept, badge unchanged
    assert "Tobias Wren" not in plan and "Old Skip" not in plan          # Not a fit people are never touched
    assert conn.execute("SELECT COUNT(*) FROM people").fetchone()[0] == 7      # nothing changed yet


def test_the_badge_says_owner_only_for_an_owner_title():
    from gtm import ui
    assert "Agency owner" in ui.type_badge("agency", person=True, role="Founder & CEO")
    badge = ui.type_badge("agency", person=True, role="Head of Sales")
    assert "Agency" in badge and "owner" not in badge
