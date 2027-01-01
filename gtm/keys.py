"""python -m gtm check-keys: test each free key in .env with one cheap call, and check that
Claude Code is installed (the Define ICP page and the ice breakers use it).

No call here uses up a Tavily search: Tavily is tested with its free usage endpoint.
Keys are never printed."""
import json
import shutil
import subprocess

from . import env
from .sources import SkipSource, companies_house, sec, tavily, web


def check_tavily(http, conn=None) -> tuple[str, str]:
    """With a database (conn), the count also includes searches My GTM made that your Tavily
    account does not show yet (its count lags behind)."""
    if not env.key("TAVILY_API_KEY"):
        return "missing", "add TAVILY_API_KEY to .env (free plan: app.tavily.com)"
    try:
        usage = tavily.account_usage(http)
    except Exception as e:
        return "failed", f"could not reach Tavily ({type(e).__name__})"
    if not usage:
        return "failed", "Tavily refused the key (check it in .env)"
    if conn is not None:
        from . import engine
        status = engine.tavily_status(conn, http)
        return "ok", f"{engine.tavily_used_text(status)} of {status['limit']} searches used this month"
    return "ok", f"{usage[0]} of {usage[1]} searches used this month"


def check_companies_house(http) -> tuple[str, str]:
    if not env.key("COMPANIES_HOUSE_API_KEY"):
        return "missing", "add COMPANIES_HOUSE_API_KEY to .env (free: developer.company-information.service.gov.uk)"
    try:
        r = web.get(http, f"{companies_house.API}/search/companies", params={"q": "test", "items_per_page": 1},
                    auth=companies_house._auth())
    except Exception as e:
        return "failed", f"could not reach Companies House ({type(e).__name__})"
    if r.status_code == 401:
        return "failed", "Companies House refused the key (check it in .env)"
    return ("ok", "the key works") if r.ok else ("failed", f"Companies House answered {r.status_code}")


def check_sec(http) -> tuple[str, str]:
    try:
        headers = sec.headers()
    except SkipSource:
        return "missing", "add SEC_CONTACT_EMAIL to .env (the SEC asks automated tools for a contact email)"
    url = sec.DAILY_INDEX_HOME   # one small page under /Archives, which the SEC's robots.txt allows
    try:
        r = web.get(http, url, headers=headers)
    except Exception as e:
        return "failed", f"could not reach the SEC ({type(e).__name__}) at {url}"
    if r.ok:
        return "ok", f"the SEC accepts our requests ({url})"
    why = " ".join((getattr(r, "text", "") or "").split())[:150]
    return "failed", f"the SEC answered {r.status_code} for {url}" + (f": {why}" if why else "")


CLAUDE_LINK = "https://claude.com/claude-code"
CLAUDE_INSTALL = {"Windows (PowerShell)": "irm https://claude.ai/install.ps1 | iex",
                  "Mac / Linux": "curl -fsSL https://claude.ai/install.sh | bash"}
CLAUDE_SIGN_IN = "claude auth login"


def check_claude() -> tuple[str, str]:
    """Is Claude Code installed AND signed in? (`claude auth status` is free and private: we only
    read whether you are signed in and your plan, never your email.)"""
    exe = shutil.which("claude")
    if not exe:
        return "missing", f"Claude Code is not installed (needed for Define ICP's plain-English box). Get it: {CLAUDE_LINK}"
    try:
        version = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30)
        status = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        return "failed", f"Claude Code did not answer ({type(e).__name__})"
    if version.returncode != 0:
        return "failed", (version.stderr or "").strip()[:120]
    try:
        auth = json.loads(status.stdout)
    except ValueError:
        auth = {}
    if not auth.get("loggedIn"):
        return "failed", f"Claude Code is installed but not signed in. Run: {CLAUDE_SIGN_IN}"
    plan = auth.get("subscriptionType") or auth.get("authMethod") or ""
    return "ok", f"{version.stdout.strip() or 'installed'}, signed in" + (f" ({plan} plan)" if plan else "")


def check_all(http=None, conn=None) -> list[tuple[str, str, str]]:
    http = http or web.session()
    return [("Tavily", *check_tavily(http, conn)), ("Companies House", *check_companies_house(http)),
            ("SEC contact email", *check_sec(http)), ("Claude Code", *check_claude())]
