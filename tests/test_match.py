"""The engine's rules (gtm/match.py and the helpers in gtm/clean.py)."""
from gtm import clean, match, profiles

TODAY = "2026-12-23"


def mine():
    return profiles.load("job-seeker-gtm-agencies-and-us-saas.yaml")


def agency(**over):
    return {"name": "Acme", "what_they_do": "A Clay agency for B2B teams", "country": "UK",
            "headcount": "12", "funding_status": "bootstrapped", **over}


def sig(kind, day, **over):
    return {"kind": kind, "title": "x", "url": "https://x.example", "signal_date": day, **over}


def test_clean_helpers():
    assert clean.domain("https://www.Acme.com/about?x=1") == "acme.com"
    assert clean.domain("acme.io") == "acme.io" and clean.domain("") is None
    assert clean.mentions_region("London, England, United Kingdom", ["US", "UK"]) == "UK"
    assert clean.mentions_region("Tell us about it", ["US"]) is None          # "us" is not the US
    assert clean.mentions_region("Stockholm, Sweden", ["Nordics"]) == "Nordics"
    assert clean.funding_stage("funded", "$4M seed (Dec 2026)") == "seed"
    assert clean.funding_stage("funded", "$3M pre-seed") == "pre_seed"
    assert clean.funding_stage("funded", "Raised $2M (SEC Form D)") == "funded_other"
    assert clean.funding_stage("unknown", None) == "unknown"


def test_decision_makers_only():
    p = {**mine(), "seniority": ["owner", "founder", "ceo", "vp", "head"],
         "functions": ["sales", "marketing", "growth", "revops"]}             # set here, not read from your file
    yes = ["Founder & CEO", "Co-founder", "Managing Director", "Owner", "Head of Sales", "VP Marketing",
           "Head of Revenue Operations", "Company director", "Managing Partner", "Co-founder & Head of GTM",
           "Executive officer"]   # SEC Form D label: CEO-level
    no = ["Head of Engineering", "Director of Sales", "Software Engineer", "Principal engineer", "", None,
          "Partner", "Partner & General Manager", "CTO"]   # a plain partner is not an owner
    assert all(match.is_decision_maker(p, t) for t in yes)
    assert not any(match.is_decision_maker(p, t) for t in no)
    assert match.looks_like_a_name("Jane Doe") and not match.looks_like_a_name("Founding Engineer")
    assert not match.looks_like_a_name("Nadia Okafor Co")


def test_my_rule_head_or_vp_of_growth_or_sales_only():
    p = {**mine(), "seniority": ["owner", "founder", "ceo", "vp", "head"], "functions": ["sales", "growth"]}
    assert match.is_decision_maker(p, "VP Growth") and match.is_decision_maker(p, "Head of Sales")
    assert not match.is_decision_maker(p, "Partner & Head of ABM") and not match.is_decision_maker(p, "VP Marketing")
    ranked = sorted(["Head of Sales", "Co-founder & Head of GTM", "Founder & CEO", "Managing Partner"],
                    key=lambda t: match.title_rank(p, t))
    assert ranked == ["Managing Partner", "Founder & CEO", "Co-founder & Head of GTM", "Head of Sales"]


def test_an_older_profile_with_c_level_keeps_its_ceos():
    from gtm import profiles
    p = profiles.with_defaults({"name": "x", "goal": "custom", "seniority": ["founder", "c_level"]})
    assert p["seniority"] == ["founder", "ceo", "c_level"] and match.is_decision_maker(p, "CEO")


def test_company_filters():
    p = mine()
    t = profiles.company_type(p, "agency")
    assert match.fit_problems(p, t, agency(), []) == []
    assert match.fit_problems(p, t, agency(country="Germany"), [])[0].startswith("country Germany")
    assert match.fit_problems(p, t, agency(country="Oslo, Norway"), []) == []        # Nordics
    assert "too big (200)" in match.fit_problems(p, t, agency(headcount="200"), [])
    assert "too small (2)" in match.fit_problems(p, t, agency(headcount="2"), [])
    assert match.fit_problems(p, t, agency(headcount="11-50"), []) == []             # a range that overlaps
    assert match.fit_problems(p, t, agency(headcount=""), []) == []                  # unknown size kept
    assert match.fit_problems(p, {**t, "include_unknown_size": False}, agency(headcount=""), []) == ["size unknown"]
    assert "excluded word 'staffing'" in match.fit_problems(p, t, agency(what_they_do="Clay agency and staffing"), [])
    # The standard filters a profile can switch on.
    strict = {**t, "raised_within_months": 6, "hiring_now": True, "founded_from": 2020, "tech_stack": ["HubSpot"]}
    issues = match.fit_problems(p, strict, agency(founded_year=2015), [], TODAY)
    assert issues == ["no funding in the last 6 months", "not hiring now", "founded 2015, before 2020",
                      "does not use HubSpot"]
    ok = agency(founded_year=2021, tech_stack="HubSpot, Clay")
    assert match.fit_problems(p, strict, ok, [sig("funding", "2026-10-01"), sig("hiring", "2026-12-10")], TODAY) == []
    saas = profiles.company_type(p, "saas")
    assert "funding stage funding unknown not wanted" in match.fit_problems(
        p, saas, {"name": "S", "what_they_do": "SaaS", "country": "US", "funding_status": "unknown"}, [])


def test_freshness_windows_and_score():
    p = mine()
    assert match.freshness(p, sig("hiring", "2026-12-23"), TODAY) == 1.0
    assert match.freshness(p, sig("hiring", "2026-11-23"), TODAY) == 0.5           # 30 days: end of window
    assert match.freshness(p, sig("hiring", "2026-11-20"), TODAY) is None          # too old
    assert match.freshness(p, sig("funding", "2026-07-01"), TODAY) is not None     # within 6 months
    assert match.freshness(p, sig("news", "2026-10-01"), TODAY) is None            # older than 60 days
    assert match.freshness(p, sig("news", ""), TODAY) is None                      # no real date = no signal
    # Fresher scores higher; low confidence counts half; misfits score 0.
    new, old = match.score(p, agency(), [sig("hiring", "2026-12-22")], TODAY)[0], \
        match.score(p, agency(), [sig("hiring", "2026-12-01")], TODAY)[0]
    assert new > old > match.score(p, agency(), [], TODAY)[0] == 30
    low = match.score(p, agency(), [sig("hiring", "2026-12-22", confidence="low")], TODAY)[0]
    assert low < new
    assert match.score(p, agency(country="France"), [sig("hiring", "2026-12-22")], TODAY)[0] == 0
    assert match.score(p, agency(country=""), [], TODAY, lenient=True)[0] == 30      # still to look up
    best = match.best_signal(p, [sig("news", "2026-12-20", title="n"), sig("funding", "2026-12-01", title="f")], TODAY)
    assert best["title"] == "f"


def test_abm_and_account_based_count_as_marketing():
    p = {**mine(), "seniority": ["owner", "founder", "ceo", "vp", "head"], "functions": ["marketing"]}
    assert match.is_decision_maker(p, "Partner & Head of ABM")
    assert match.is_decision_maker(p, "VP, Account-Based Marketing")
    assert not match.is_decision_maker({**p, "functions": ["sales"]}, "Head of ABM")
