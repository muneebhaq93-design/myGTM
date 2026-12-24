"""One polite way to read public web pages and free APIs.

- Never opens linkedin.com (it refuses, whatever the caller asks).
- Says who we are in the User-Agent, waits for slow sites (20 s), and keeps going on errors.
"""
from urllib.parse import urlparse

import requests

TIMEOUT = 20
USER_AGENT = "Mozilla/5.0 (compatible; my-gtm/0.2; personal research tool)"


class LinkedInBlocked(Exception):
    pass


def session() -> requests.Session:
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
    kwargs.setdefault("timeout", TIMEOUT)
    return http.get(url, **kwargs)
