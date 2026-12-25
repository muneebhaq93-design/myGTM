"""Step 5: ice breakers. Claude, Tavily and every web page are faked (see conftest.py)."""
import json

import pytest
from streamlit.testing.v1 import AppTest

from gtm import claude, db, env, icebreakers, research
from gtm.sources import tavily

TODAY = "2026-12-25"
HOME = '<html><a href="/about">About us</a><a href="/blog">Blog</a></html>'
ABOUT = ('<html><meta name="description" content="Acme Growth builds outbound systems for B2B teams.">'
         '<p>We started Acme Growth in 2019 to make outbound feel human again, one Clay table at a time.</p></html>')
BLOG = ('<html><a href="/blog/2026/12/02/why-we-dropped-cold-calls">Why we dropped cold calls in 2026</a>'
        '<a href="/blog/tags/clay">Clay</a></html>')
RESULTS = [
    {"title": "Jane Doe on the RevOps Podcast: building outbound with Clay", "url": "https://pod.example/ep12",
     "content": "Jane Doe, founder of Acme Growth, talks about signal-based outbound.", "published_date": "2026-12-10"},
    {"title": "Jane Doe - Founder - Acme Growth | LinkedIn", "url": "https://www.linkedin.com/posts/jane-doe-123",
     "content": "Jane Doe: Stop sending 1,000 emails. Send 50 good ones."},
    {"title": "Another Jane", "url": "https://x.example/1", "content": "Jane Smith at Other Co"},   # not her
]


class FakeWeb:
    """Company pages and Tavily searches, counted."""
    def __init__(self):
        self.pages, self.searches = [], 0

    def get(self, url, **kw):
        self.pages.append(url)
        body = {"https://acme.example": HOME, "https://acme.example/about": ABOUT,
                "https://acme.example/blog": BLOG}.get(url.rstrip("/"))
        return type("R", (), {"ok": body is not None, "status_code": 200 if body else 404, "text": body or "",
                              "url": url})()

    def post(self, url, json=None, **kw):
        self.searches += 1
        return type("R", (), {"status_code": 200, "raise_for_status": lambda self: None,
                              "json": lambda self: {"results": RESULTS, "usage": {"credits": 1}}})()


@pytest.fixture
def person(tmp_path, monkeypatch):
    conn = db.connect(tmp_path / "t.db")
    monkeypatch.setattr(env, "key", lambda name: "tvly-test" if name == "TAVILY_API_KEY" else "")
    cid = db.upsert_company(conn, "Acme Growth", website="https://acme.example", company_type="agency", country="UK")
    db.add_signal(conn, cid, "new_service", "Launched a Clay service", "", "https://acme.example/blog/x", "2026-12-01", "x")
    pid, _ = db.add_person(conn, cid, "Jane Doe", role="Founder & CEO", person_type="agency")
    db.add_fact(conn, cid, "role", "Founder & CEO", "https://acme.example/team", person_id=pid)
    real = db.connect
    monkeypatch.setattr(db, "connect", lambda p=tmp_path / "t.db": real(p))   # the panel opens its own
    return conn, pid


def claude_says(monkeypatch, answer: dict, seen: list | None = None):
    def fake(prompt):
        if seen is not None:
            seen.append(prompt)
        return "Here you go:\n" + json.dumps(answer)
    monkeypatch.setattr(claude, "ask", fake)


GOOD = {"cares_about": [{"text": "Signal-based outbound", "fact": "F2"}, {"text": "Fewer, better emails", "fact": "F1"}],
        "icebreakers": [
            {"kind": "comment", "text": "Your point about sending 50 good emails instead of 1,000 matches what I saw.",
             "fact": "F1", "angle": "outbound volume"},
            {"kind": "connection_note", "text": "Hi Jane, enjoyed your RevOps Podcast episode on Clay outbound. "
                                                "Would be good to connect.", "fact": "F2"},
            {"kind": "question", "text": "What made you drop cold calls this year?", "fact": "F6"},
            {"kind": "question", "text": "Your new Clay service looks amazing!", "fact": "F4"},          # flattery
            {"kind": "comment", "text": "Great post about AI agents.", "fact": "F99"},                   # no such fact
            {"kind": "connection_note", "text": "x" * 300, "fact": "F2"},                                 # too long
            {"kind": "question", "text": "Do you have any open roles for RevOps?", "fact": "F4"},         # job request
        ],
        "thin": ""}


# ---- Gathering public facts -----------------------------------------------------------------------

def test_search_results_keep_only_this_person_and_never_a_linkedin_link():
    found = research.parse_results(RESULTS, "Jane Doe")
    assert [f["kind"] for f in found] == ["podcast", "post"] and found[0]["info_date"] == "2026-12-10"
    assert "linkedin.com/posts" not in found[1]["url"] and found[1]["url"].startswith("https://www.google.com/search")
    assert found[1]["source"] == "linkedin_snippet"


def test_gathering_is_saved_so_pressing_again_costs_nothing(person):
    conn, pid = person
    web = FakeWeb()
    assert research.may_spend(conn, pid) == 3
    g = research.gather(conn, pid, web, today=TODAY)
    assert g.searched and g.credits == 3 and web.searches == 3
    kinds = sorted({r["kind"] for r in research.saved(conn, pid)})
    assert kinds == ["article", "page", "podcast", "post"]
    post = next(r for r in research.saved(conn, pid) if r["kind"] == "article")
    assert (post["title"], post["info_date"]) == ("Why we dropped cold calls in 2026", "2026-12-02")
    pages = len(web.pages)
    assert research.may_spend(conn, pid) == 0                       # saved: the next press is free
    g = research.gather(conn, pid, web, today=TODAY)
    assert g.credits == 0 and web.searches == 3 and len(web.pages) == pages
    assert research.may_spend(conn, pid, refresh=True) == 3        # Refresh searches again
    research.gather(conn, pid, web, refresh=True, today=TODAY)
    assert web.searches == 6 and len(research.saved(conn, pid)) == 4


def test_no_tavily_credits_skips_the_searches(person):
    conn, pid = person
    web = FakeWeb()
    assert research.may_spend(conn, pid, tavily_on=False) == 0
    g = research.gather(conn, pid, web, tavily_on=False, today=TODAY)
    assert web.searches == 0 and g.credits == 0 and research.saved(conn, pid)   # the free pages are still read


def test_the_searches_stop_at_the_run_cap_and_the_monthly_limit(person, monkeypatch):
    conn, pid = person
    tavily._set(conn, "tavily", 1000 - 50 - 1)                     # one search left this month
    web = FakeWeb()
    g = research.gather(conn, pid, web, today=TODAY)
    assert web.searches == 1 and g.credits == 1


# ---- What Claude writes, and the plain-code check ---------------------------------------------------

def test_only_real_facts_and_the_rules_survive(person, monkeypatch):
    conn, pid = person
    research.gather(conn, pid, FakeWeb(), today=TODAY)
    facts = icebreakers.facts_for(conn, pid)
    assert [f["id"] for f in facts][:3] == ["F1", "F2", "F3"] and [f["by_them"] for f in facts][:3] == [True, True, False]
    w = icebreakers.parse_reply("Sure! " + json.dumps(GOOD), facts)
    assert [i["kind"] for i in w.icebreakers] == ["comment", "connection_note", "question"]
    why = " | ".join(w.dropped)
    for reason in ("flattery", "names no real fact", "connection note is 300 characters", "a job request"):
        assert reason in why
    # The source shown is OUR saved source for that fact, not anything Claude says.
    assert w.icebreakers[1]["fact"]["url"] == "https://pod.example/ep12"
    assert len(w.cares_about) == 2 and not w.thin


def test_thin_facts_mean_fewer_ice_breakers_and_a_note(person, monkeypatch):
    conn, pid = person
    facts = icebreakers.facts_for(conn, pid)
    w = icebreakers.parse_reply(json.dumps({"cares_about": [], "thin": "",
                                            "icebreakers": [{"kind": "question", "fact": "F2",
                                                             "text": "How is the new Clay service going?"}]}), facts)
    assert len(w.icebreakers) == 1 and "thin" in w.thin


def test_writing_uses_one_claude_call_with_my_goal_and_about_me(person, monkeypatch):
    from gtm import profiles
    conn, pid = person
    me = {**profiles.load("job-seeker-gtm-agencies-and-us-saas.yaml"),
          "about_me": "Looking for a GTM / RevOps role at a small SaaS company."}   # not your real one
    monkeypatch.setattr(profiles, "active", lambda folder=None: me)
    seen = []
    claude_says(monkeypatch, GOOD, seen)
    w, g = icebreakers.write(conn, pid, FakeWeb(), today=TODAY)
    assert len(seen) == 1 and g.credits == 3
    prompt = seen[0]
    assert "Sender's goal: Job seeker" in prompt and "never ask for a job" in prompt
    assert "Looking for a GTM / RevOps role" in prompt                      # About me from the active profile
    assert "F2 (BY THEM, Tavily search, 2026-12-10): [podcast] Jane Doe on the RevOps Podcast" in prompt
    assert "Never invent a fact" in prompt                                  # the rules in .claude/commands
    rows = icebreakers.saved(conn, pid)
    assert [r["kind"] for r in rows].count("cares_about") == 2 and all(r["written_on"] == TODAY for r in rows)
    note = next(r for r in rows if r["kind"] == "connection_note")
    assert note["source_url"] == "https://pod.example/ep12" and note["source_label"] == "By them · Tavily search, 2026-12-10"
    icebreakers.set_used(conn, note["id"], True)
    assert icebreakers.saved(conn, pid)[[r["id"] for r in rows].index(note["id"])]["used"] == 1
    web = FakeWeb()
    icebreakers.write(conn, pid, web, today=TODAY)                          # regenerate: no searches
    assert web.searches == 0 and len(seen) == 2


def test_claude_unavailable_keeps_what_was_saved(person, monkeypatch):
    conn, pid = person
    claude_says(monkeypatch, GOOD)
    icebreakers.write(conn, pid, FakeWeb(), today=TODAY)
    before = icebreakers.saved(conn, pid)

    def limit(prompt):
        raise claude.ClaudeUnavailable("Your Claude usage limit is reached. Try again later.")
    monkeypatch.setattr(claude, "ask", limit)
    with pytest.raises(claude.ClaudeUnavailable, match="(?i)try again later"):
        icebreakers.write(conn, pid, FakeWeb(), today=TODAY)
    assert icebreakers.saved(conn, pid) == before


def test_pasted_text_is_used_when_it_is_there(person, monkeypatch):
    conn, pid = person
    db.update_person(conn, pid, pasted_linkedin_text="We just hired our 10th person at Acme Growth.")
    facts = icebreakers.facts_for(conn, pid)
    pasted = next(f for f in facts if f["source"] == "pasted")
    assert "10th person" in pasted["text"] and pasted["by_them"] and facts[0] is pasted     # their own words first


def test_deleting_a_person_removes_their_ice_breakers_and_facts(person, monkeypatch):
    conn, pid = person
    claude_says(monkeypatch, GOOD)
    icebreakers.write(conn, pid, FakeWeb(), today=TODAY)
    db.delete_person(conn, pid)
    for table in ("icebreakers", "facts WHERE person_id IS NOT NULL", "research WHERE person_id IS NOT NULL"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table


# ---- The panel and the command ---------------------------------------------------------------------

def panel(pid):
    from gtm import panels
    panels.icebreaker_panel(pid, "test")


def test_the_panel_says_the_cost_first_then_shows_copy_and_used(person, monkeypatch):
    conn, pid = person
    at = AppTest.from_function(panel, args=(pid,), default_timeout=30).run()
    assert not at.exception
    assert any("May spend up to 3 Tavily credits" in c.value for c in at.caption)
    at.toggle[0].set_value(True).run()                                          # No Tavily credits
    assert any("No Tavily credits" in c.value and "May spend" not in c.value for c in at.caption)
    claude_says(monkeypatch, GOOD)
    monkeypatch.setattr(research.web, "session", lambda: FakeWeb())
    at.toggle[0].set_value(False).run()
    next(b for b in at.button if b.label == "Write ice breakers").click().run()
    assert not at.exception
    assert len(at.code) == 3 and "50 good emails" in at.code[0].value              # each has a copy button
    assert any("Tavily credits used: 3" in s.value for s in at.success)
    used = next(c for c in at.checkbox if c.label == "Used")
    used.check().run()
    assert icebreakers.saved(conn, pid)[2]["used"] == 1
    assert any("No Tavily credits: uses the facts already saved" in c.value for c in at.caption)


def test_the_command_says_the_cost_and_prints_sources(person, monkeypatch, capsys):
    from gtm import cli
    conn, pid = person
    claude_says(monkeypatch, GOOD)
    monkeypatch.setattr(research.web, "session", lambda: FakeWeb())
    args = type("A", (), {"person": "jane", "no_search": False, "refresh": False})()
    cli.cmd_icebreaker(args, conn, {})
    out = capsys.readouterr().out
    assert out.index("may spend up to 3 Tavily credits") < out.index("[Comment on a post]")
    assert "source: By them · Tavily search, 2026-12-10 https://pod.example/ep12" in out
    assert "removed by the rules check" in out


# ---- Tighter rules: every number and name must be in the cited fact; "by them" first ---------------

LAUNCH = ("[post] We just opened Brightloom Notes to everyone: $9 a month per seat "
          "| Ruth Abara | 41 comments")


def test_a_number_or_name_not_in_the_cited_fact_drops_the_line():
    facts = [{"id": "F1", "text": LAUNCH, "url": "https://g.example", "date": "", "source": "linkedin_snippet",
              "kind": "post", "by_them": True}]
    reply = {"cares_about": [], "thin": "", "icebreakers": [
        {"kind": "question", "fact": "F1", "angle": "first customers",
         "text": "Saw the Brightloom Notes launch at $9 a month. How did you find your first customers?"},
        {"kind": "comment", "fact": "F1", "angle": "growth",
         "text": "Getting 1,000 customers in the first month is wild."},                   # 1,000 is not in F1
        {"kind": "question", "fact": "F1", "angle": "",
         "text": "Did Nvidia help with the launch?"},                                       # Nvidia is not in F1
    ]}
    w = icebreakers.parse_reply(json.dumps(reply), facts, allowed="Ruth Abara Brightloom GTM RevOps")
    assert [i["text"][:20] for i in w.icebreakers] == ["Saw the Brightloom N"]
    assert "uses 1000, which its fact (F1) does not say" in " ".join(w.dropped)
    assert "uses Nvidia" in " ".join(w.dropped)


def test_none_written_from_my_angle_is_flagged():
    facts = [{"id": "F1", "text": LAUNCH, "url": "", "date": "", "source": "linkedin_snippet", "kind": "post",
              "by_them": True}]
    reply = {"icebreakers": [{"kind": "question", "fact": "F1", "angle": "", "text": "How is the launch going?"}]}
    w = icebreakers.parse_reply(json.dumps(reply), facts)
    assert "none of the ice breakers connects to your field" in " ".join(w.dropped)


@pytest.mark.parametrize("source, kind, title, url, mine", [
    ("linkedin_snippet", "post", LAUNCH.removeprefix("[post] "), "", True),                  # their post
    ("linkedin_snippet", "post", "Ruth Abara - Brightloom | LinkedIn", "", True),   # their profile
    ("linkedin_snippet", "post", "I'm cheering for this team. | Tom Becker: Customers", "", False),
    ("tavily", "talk", "ruth abara: research", "https://ruthabara.example", True),  # their own site
    ("tavily", "interview", "Ruth Abara on building note apps", "https://pod.example", True),
    ("tavily", "article", "Brightloom - Wiki", "https://wiki.example/wiki/Brightloom", False),
    ("signal", "funding", "Raised from Y Combinator", "", False),
    ("pasted", "post", "anything", "", True),
])
def test_by_them_or_about_them(source, kind, title, url, mine):
    assert icebreakers.by_them(source, kind, title, url, "Ruth Abara") is mine


def test_the_prompt_marks_facts_and_asks_for_my_angle(person, monkeypatch):
    conn, pid = person
    research.gather(conn, pid, FakeWeb(), today=TODAY)
    facts = icebreakers.facts_for(conn, pid)
    prompt = icebreakers.build_prompt(conn, pid, facts)
    assert "F1 (BY THEM" in prompt and "(ABOUT THEM, Saved role)" in prompt
    assert "EVERY number, name and claim in the line must appear in the text of the fact it cites" in prompt
    assert "at least one ice breaker connects the fact to\n  the sender's own field" in prompt
    assert "deep technical question" in prompt and "different person or thing with the same name" in prompt
