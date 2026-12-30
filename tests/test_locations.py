"""Where a company is: its contact page, footer and phone number (free), the website cache, and
the "include unknown country" setting. Made-up pages, no internet."""
import pytest

from gtm import db, engine, match, profiles
from gtm.sources import site

from test_agency_finding import FakeWeb, agency_profile


@pytest.mark.parametrize("page, country", [
    ('<a href="tel:+353 1 234 5678">Call us</a>', "Ireland"),
    ("Phone: +31 20 123 4567", "Netherlands"),
    ("+46 8 123 456 78", "Sweden"),
    ("+1 (415) 555-0100", "US or Canada"),
    ("We have +12 clients", ""),                                     # not a phone number
])
def test_the_country_of_a_phone_number(page, country):
    assert site.phone_country(page) == country


def test_a_country_or_city_named_on_the_contact_page():
    assert site.place_in_text("Keizersgracht 1, 1015 Amsterdam, The Netherlands") == "Amsterdam"
    assert site.place_in_text("Visit us in Dublin") == "Dublin"
    assert site.place_in_text("Clay workflows for B2B teams") == ""


def test_the_website_reader_finds_a_location_on_the_contact_page_then_the_phone():
    home = "<title>Brightkeel</title><a href='/contact'>Contact</a><p>Clay agency.</p>"
    with_place = FakeWeb({"https://brightkeel.example": home,
                          "https://brightkeel.example/contact": "<p>Find us: Stockholm, Sweden</p>"})
    found = site.read(with_place, "https://brightkeel.example", "Brightkeel")
    assert found["location"] == "Stockholm" and found["location_from"] == "their contact page or footer"
    with_phone = FakeWeb({"https://brightkeel.example": home + "<footer>Call +353 1 234 5678</footer>"})
    found = site.read(with_phone, "https://brightkeel.example", "Brightkeel")
    assert found["location"] == "Ireland" and found["location_from"] == "the phone number on their site"


def test_a_website_is_read_once_a_week(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    web = FakeWeb({"https://brightkeel.example": "<title>Brightkeel</title><h3>Rosa Lindqvist</h3><p>Founder</p>"})
    first = engine.read_site(conn, web, "https://brightkeel.example", "Brightkeel", [])
    asked = len(web.asked)
    again = engine.read_site(conn, web, "https://brightkeel.example", "Brightkeel", [])
    assert len(web.asked) == asked and again["description"] == first["description"]          # from the cache


def test_include_unknown_country_keeps_them_with_a_lower_score():
    p = agency_profile()
    t = p["company_types"][0]
    known = {"name": "Brightkeel", "country": "US", "company_type": "agency", "funding_status": "unknown"}
    unknown = {**known, "country": None}
    assert match.score(p, unknown, [])[0] == 0                                    # off: rejected
    t["include_unknown_country"] = True
    assert match.score(p, unknown, [])[0] == match.score(p, known, [])[0] - 10    # on: kept, 10 lower
    assert match.fit_problems(p, t, {**known, "country": "France"}, [])          # a known country outside: still out


def test_the_setting_is_off_by_default():
    assert profiles.new_company_type("x", "X")["include_unknown_country"] is False
    assert profiles.load("example.yaml")["company_types"][0]["include_unknown_country"] is False
