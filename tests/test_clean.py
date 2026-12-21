from gtm import clean
from gtm.sources import pages


def test_headcount_becomes_number_or_range():
    assert clean.normalize_headcount("12") == ("12", False)
    assert clean.normalize_headcount("11-50") == ("11-50", False)
    assert clean.normalize_headcount("~30") == ("11-50", True)
    assert clean.normalize_headcount("Possibly over 30 ($45M raised)") == ("11-50", True)
    assert clean.normalize_headcount("Small (Series A)") == ("11-50", True)
    assert clean.normalize_headcount("") == ("", False)
    assert clean.headcount_range(8) == "1-10" and clean.headcount_range(120) == "51-200"


def test_dates_from_titles_and_links():
    assert clean.claimed_month("$8M Series A (Dec 2026); opening a second office") == "2026-12"
    assert clean.claimed_month("Hiring Head of RevOps (Nov 2026, remote Portugal)") == "2026-11"
    assert clean.claimed_month("Hiring Founding GTM Engineer") is None
    assert clean.date_from_url("https://news.example/2026/12/08/orchardly-raises-8m/") == "2026-12-08"
    assert clean.date_from_url("https://www.news.example/en/2026/06/bramblewick-raises/") == "2026-06"
    assert clean.date_from_url("https://wire.example/press/20261203116117/lumenfold/") == "2026-12-03"
    assert clean.date_from_url("https://news.example/lumenfold-expands/") is None


def test_signal_date_rule():
    assert clean.check_signal_date("$8M Series A (Dec 2026)", "2026-12-08")[0] == "medium"
    conf, note = clean.check_signal_date("$8M Series A (Dec 2026)", "2025-12-03")
    assert conf == "low" and "mismatch" in note          # a link from the wrong year
    assert clean.check_signal_date("Hiring GTM Engineer", None, "404, page is gone")[0] == "low"
    assert clean.check_signal_date("Hiring GTM Engineer", "2026-12-01")[0] == "medium"


class FakeResponse:
    def __init__(self, status, text=""):
        self.status_code, self.text, self.ok = status, text, status < 400


class FakeSession:
    def __init__(self, response):
        self.response = response

    def get(self, url, **kw):
        return self.response


def test_source_date_reads_page_or_link_and_never_linkedin():
    html = '<meta property="article:published_time" content="2026-12-02T10:00:00Z">'
    assert pages.source_date("https://betakit.com/a/", FakeSession(FakeResponse(200, html))) == ("2026-12-02", "")
    # Blocked (403), but the link holds the date.
    assert pages.source_date("https://x.com/20261203116117/a/", FakeSession(FakeResponse(403))) == ("2026-12-03", "")
    assert pages.source_date("https://y.com/job", FakeSession(FakeResponse(404)))[1].startswith("404")
    assert pages.source_date("https://www.linkedin.com/posts/x", FakeSession(FakeResponse(200, html)))[0] is None
