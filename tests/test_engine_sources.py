"""Each free source's parser, on small saved samples (no internet needed)."""
import json
from pathlib import Path

import pytest

from gtm.sources import ats, clay, companies_house, hn, hubspot, sec, site, tavily, web, yc

FIX = Path(__file__).parent / "fixtures"


def test_linkedin_is_never_fetched():
    for url in ["https://www.linkedin.com/in/jane", "linkedin.com/company/x", "https://lnkd.in/abc"]:
        assert web.is_linkedin(url)
        with pytest.raises(web.LinkedInBlocked):
            web.get(None, url)
    assert not web.is_linkedin("https://notlinkedin.example.com")


def test_yc_list_and_founders():
    leads = yc.parse_list([
        {"name": "Acme", "status": "Active", "website": "https://acme.dev", "team_size": 4, "batch": "Fall 2026",
         "all_locations": "San Francisco, CA, USA", "regions": ["United States of America"],
         "one_liner": "APIs for invoices", "industries": ["B2B"], "tags": ["SaaS"], "url": "https://www.ycombinator.com/companies/acme"},
        {"name": "Gone", "status": "Inactive"}])
    assert [l.name for l in leads] == ["Acme"]
    a = leads[0]
    assert a.headcount == "4" and "SaaS" in a.what_they_do and "United States of America" in a.country
    assert a.signals[0].date == "2026-09-01" and a.signals[0].title == "Raised from Y Combinator (Fall 2026 batch)"
    page = ('<div data-page="{&quot;props&quot;:{&quot;company&quot;:{&quot;founders&quot;:[{&quot;full_name&quot;:'
            '&quot;Jane Doe&quot;,&quot;title&quot;:&quot;Founder/CEO&quot;,&quot;linkedin_url&quot;:&quot;https://www.linkedin.com/in/jd&quot;}]}}}">')
    people = yc.parse_founders(page, "https://www.ycombinator.com/companies/acme")
    assert [(p.name, p.title) for p in people] == [("Jane Doe", "Founder/CEO")]
    assert "linkedin" not in people[0].source_url          # their LinkedIn link is not kept


def test_clay_directory_page_data():
    data = [{"x": 1}, {"title": 2, "slug": 3, "website": 4, "description": 5, "location": 6},
            "The Anvil 🔥", "the-anvil", "https://anvil.example", "<p>A GTM engineering agency.</p>", "US"]
    page = f'<script type="application/json" id="__NUXT_DATA__">{json.dumps(data)}</script>'
    lead = clay.parse_page(page)[0]
    assert (lead.name, lead.website, lead.country) == ("The Anvil", "https://anvil.example", "US")
    assert lead.what_they_do.startswith("Clay solutions partner. A GTM engineering agency.")


def test_sec_form_d():
    atom = """<feed xmlns="http://www.w3.org/2005/Atom">
      <entry><title>D - Halvorsen Analytics Inc. (0009876543) (Filer)</title>
        <link href="https://www.sec.gov/Archives/edgar/data/9876543/000987654326000007/0009876543-26-000007-index.htm"/>
        <summary>Filed: 2026-12-23</summary><updated>2026-12-23T17:27:30-05:00</updated></entry>
      <entry><title>D - Big Growth Fund II, LP (0000000001) (Filer)</title><link href="https://x/y-index.htm"/>
        <summary>Item 3C: Investment Company Act</summary><updated>2026-12-23T10:00:00-05:00</updated></entry>
    </feed>"""
    filings = sec.parse_latest(atom)
    assert [f["name"] for f in filings] == ["Halvorsen Analytics Inc."]         # the fund is left out
    assert filings[0]["doc_url"].endswith("/000987654326000007/primary_doc.xml")
    lead = sec.parse_form((FIX / "sec_form_d.xml").read_text(encoding="utf-8"), filings[0])
    assert lead.country == "Dover, DE, US" and lead.funding_status == "funded"
    assert [p.name for p in lead.people] == ["Nadia Brooks", "Owen Price"]   # executive officers only
    assert lead.signals[0].date == "2026-12-23" and lead.signals[0].confidence == "high"


def test_sec_needs_a_contact_email(monkeypatch):
    monkeypatch.setattr(sec.env, "key", lambda name: "")
    with pytest.raises(sec.SkipSource, match="SEC_CONTACT_EMAIL"):
        sec.headers()


def test_hacker_news_job_post():
    lead = hn.parse_comment({"id": 42, "created_at": "2026-12-01T16:02:00.000Z",
                             "text": 'Acme (Seed) | RevOps Manager | Remote (US) | Full-time<p>We build '
                                     '<a href="https://acme.dev">acme.dev</a>. Apply: <a href="https://jobs.lever.co/acme">x</a>'})
    assert lead.name == "Acme" and lead.website == "https://acme.dev" and lead.last_funding == "Seed"
    assert lead.signals[0].date == "2026-12-01" and "RevOps Manager" in lead.signals[0].title
    assert hn.matches_hiring_keywords(lead, ["revops"]) and not hn.matches_hiring_keywords(lead, ["designer"])


def test_job_boards_linked_on_a_careers_page():
    html = '<a href="https://boards.greenhouse.io/acme/jobs/1">x</a> <a href="https://jobs.ashbyhq.com/beta">y</a>'
    assert ats.boards_in(html) == [("greenhouse", "acme"), ("ashby", "beta")]
    jobs = [ats.Job("acme", "RevOps Lead", "Remote", "https://x/1", "2026-12-20", "greenhouse"),
            ats.Job("acme", "Designer", "Remote", "https://x/2", "2026-12-20", "greenhouse"),
            ats.Job("acme", "RevOps Analyst", "Remote", "https://x/3", "", "greenhouse")]
    assert [s.title for s in ats.hiring_signals(jobs, ["revops"])] == ["Hiring RevOps Lead"]   # no date, no signal


def test_tavily_linkedin_snippets_and_news():
    results = [{"title": "Jane Doe - Founder & CEO - Acme Growth | LinkedIn", "url": "https://uk.linkedin.com/in/janedoe",
                "content": "Founder at Acme Growth, a Clay agency"},
               {"title": "John Roe - Founder - Other Co | LinkedIn", "url": "https://linkedin.com/in/jr", "content": "x"},
               {"title": "Not a profile", "url": "https://blog.example/acme", "content": "Acme Growth"}]
    people = tavily.parse_people(results, "Acme Growth")
    assert [(p.name, p.title) for p in people] == [("Jane Doe", "Founder & CEO")]
    assert people[0].source_url.startswith("https://www.google.com/search")   # never the LinkedIn URL
    news = tavily.parse_news([
        {"title": "Acme Growth launches outbound service", "url": "https://n.example/1",
         "content": "Acme Growth...", "published_date": "Mon, 15 Dec 2026 10:00:00 GMT"},
        {"title": "Acme Growth case study", "url": "https://n.example/2", "content": "", "published_date": ""}],
        "Acme Growth")
    assert [(s.kind, s.date) for s in news] == [("new_service", "2026-12-15")]   # the undated one is dropped


def test_hubspot_partner_results():
    leads = hubspot.parse_results([
        {"title": "Acme Growth | HubSpot Solutions Directory", "content": "Agency in London, United Kingdom",
         "url": "https://ecosystem.hubspot.com/marketplace/solutions/acme-growth"},
        {"title": "HubSpot Solutions Directory", "url": "https://ecosystem.hubspot.com/marketplace/solutions"}], "UK")
    assert [(l.name, l.country) for l in leads] == [("Acme Growth", "UK")]


def test_companies_house_directors():
    people = companies_house.parse_officers({"items": [
        {"name": "DOE, Jane Mary", "officer_role": "director"},
        {"name": "ROE, John", "officer_role": "director", "resigned_on": "2020-01-01"},
        {"name": "SECRETARIES LTD", "officer_role": "secretary"}]}, "123")
    assert [(p.name, p.title) for p in people] == [("Jane Mary Doe", "Company director")]


def test_company_site_rules():
    assert site.founded_year("We were founded in 2019 in Leeds") == 2019
    assert site.team_size("A team of 14 GTM engineers") == "14"
    assert site.tech_stack('<script src="//js.hs-scripts.com/1.js"></script>') == ["HubSpot"]
    team = "<div><h3>Jane Doe</h3><p>Founder & CEO</p></div><div><h3>Sam Lee</h3><p>Head of Growth at Bigco</p></div>"
    assert [(p.name, p.title) for p in site.people(team, "https://acme.dev/team", "Acme")] == [("Jane Doe", "Founder & CEO")]
    blog = '<a href="/blog/2026/12/08/we-launch-a-new-clay-service">We launch a new Clay service</a>' \
           '<a href="/blog/how-to-cold-email">How to cold email well</a>'
    sigs = site.blog_signals(blog, "https://acme.dev/blog")
    assert [(s.kind, s.date) for s in sigs] == [("new_service", "2026-12-08")]
