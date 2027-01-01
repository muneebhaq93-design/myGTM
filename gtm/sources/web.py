"""One polite way to read public web pages and free APIs.

- Never opens linkedin.com (it refuses, whatever the caller asks).
- Says who we are in the User-Agent, waits for slow sites (20 s), and keeps going on errors.
"""
import time
from urllib.parse import urlparse

import requests

TIMEOUT = 20
USER_AGENT = "Mozilla/5.0 (compatible; my-gtm/0.2; personal research tool)"


# Seconds to wait between two requests to the same site: what a site's robots.txt Crawl-delay asks
# for (added by access.robots_allows), and fixed ones for sites with rate rules.
HOST_DELAYS: dict[str, float] = {"api.lever.co": 1.0, "www.sec.gov": 0.15}
_last: dict[str, float] = {}


def wait(seconds: float) -> None:
    time.sleep(seconds)


class LinkedInBlocked(Exception):
    pass


def session() -> requests.Session:
    """A web session. In demo mode a made-up one (gtm/offline.py): nothing goes online."""
    from .. import config
    if config.DEMO:
        from ..offline import DemoWeb
        return DemoWeb()
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    return s


def is_linkedin(url: str) -> bool:
    host = (urlparse(url if "://" in url else f"https://{url}").hostname or "").lower()
    return host == "linkedin.com" or host.endswith(".linkedin.com") or host == "lnkd.in"


def get(http, url: str, **kwargs) -> requests.Response:
    """http.get(url) with our timeout, refusing LinkedIn."""
    if is_linkedin(url):
        raise LinkedInBlocked("My GTM never opens LinkedIn pages")
    host = (urlparse(url).hostname or "").lower()
    delay = HOST_DELAYS.get(host, 0)
    if delay:   # the site asked for a pause between requests (e.g. Lever's Crawl-delay: 1)
        left = delay - (time.monotonic() - _last.get(host, -1e9))
        if left > 0:
            wait(left)
        _last[host] = time.monotonic()
    kwargs.setdefault("timeout", TIMEOUT)
    return http.get(url, **kwargs)
