"""Read the publish date of a public web page (news articles, press releases, job posts).
Never used for linkedin.com."""
import requests

from ..clean import date_from_html, date_from_url

TIMEOUT = 20
HEADERS = {"User-Agent": "Mozilla/5.0 (my-gtm/0.1; personal use)"}


def source_date(url: str, session=None) -> tuple[str | None, str]:
    """Returns (date, error). The date comes from the page's HTML, or else from the link itself.
    error is e.g. '404' when the page is gone, or '' when all went fine."""
    if "linkedin.com" in url.lower():
        return None, "LinkedIn is never fetched"
    if session is None:   # the shared session (in demo mode the made-up web, never the internet)
        from .web import session as new_session
        session = new_session()
    error, html = "", ""
    try:
        r = session.get(url, timeout=TIMEOUT, headers=HEADERS)
        if r.status_code == 404:
            return None, "404, page is gone"
        if r.ok:
            html = r.text
        else:
            error = str(r.status_code)
    except requests.RequestException as e:
        error = type(e).__name__
    found = date_from_html(html) or date_from_url(url)
    # If the page blocked us but the link holds a date, that is good enough.
    return found, "" if found else error
