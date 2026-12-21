from pathlib import Path

from gtm.sources import ats, funding

FIX = Path(__file__).parent / "fixtures"
ANY = ["anywhere", "worldwide", "global"]
REM = ["remote"]


def test_funding_headlines():
    items = funding.parse_feed(str(FIX / "funding.xml"))
    by_name = {i.company: i for i in items}
    assert set(by_name) == {"Kettlebrook", "Dunefold", "Bigco"}
    assert by_name["Kettlebrook"].amount == "$3.2M"
    assert by_name["Kettlebrook"].round == "Seed"
    assert funding.early_stage(by_name["Dunefold"])
    assert not funding.early_stage(by_name["Bigco"])
    assert funding.in_target_region(by_name["Kettlebrook"], ["uk"])
    assert not funding.in_target_region(by_name["Bigco"], ["uk", "uae"])


def test_greenhouse_parse_and_filters():
    data = {"jobs": [
        {"title": "Revenue Operations Manager", "location": {"name": "Remote - Anywhere"},
         "absolute_url": "u1", "updated_at": "2026-12-01T00:00:00Z"},
        {"title": "Software Engineer", "location": {"name": "London"}, "absolute_url": "u2"},
    ]}
    jobs = ats.parse_greenhouse("acme", data)
    assert len(jobs) == 2
    rel = [j for j in jobs if ats.matches_role(j.title, ["revenue operations"])]
    assert [j.title for j in rel] == ["Revenue Operations Manager"]
    assert ats.remote_fit(rel[0].location, ANY, REM) == "Remote, open internationally"
    assert ats.remote_fit("London", ANY, REM) == "On-site or hybrid"


def test_lever_and_ashby_parse():
    lever = ats.parse_lever("acme", [{"text": "GTM Engineer", "categories": {"location": "Remote"},
                                      "workplaceType": "remote", "hostedUrl": "h", "createdAt": 1764547200000}])
    assert lever[0].title == "GTM Engineer" and lever[0].posted.startswith("2025")
    ashby = ats.parse_ashby("acme", {"jobs": [{"title": "RevOps Lead", "location": "Toronto", "isRemote": True,
                                                "jobUrl": "j", "publishedAt": "2026-11-30T00:00:00Z"}]})
    assert ashby[0].location == "Toronto (Remote)"
