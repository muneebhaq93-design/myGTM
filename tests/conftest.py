"""Safety rules for EVERY test (pytest runs this file first, automatically).

1. Your real .env and API keys are never read: the .env file is swapped for an empty one in a
   temp folder, and the key names are removed from the environment. So no test can use your
   Tavily, Companies House or SEC settings, and none can spend a credit.
2. No test can reach the internet: any real web request fails at once with a clear message.
   Tests use fake answers instead (see FakeHttp / FakeBoards in the tests).
3. No test runs Claude: "Fill the filters with Claude" is replaced by a stub that says so.
   A test that needs Claude's answer fakes it (tests/fixtures/claude_dental_reply.txt).
"""
import pytest
import requests

from gtm import env, icp_ai

KEY_NAMES = ["TAVILY_API_KEY", "COMPANIES_HOUSE_API_KEY", "SEC_CONTACT_EMAIL"]


class InternetBlocked(RuntimeError):
    pass


@pytest.fixture(autouse=True)
def no_real_keys_no_internet_no_claude(tmp_path_factory, monkeypatch):
    monkeypatch.setattr(env, "ENV_FILE", tmp_path_factory.mktemp("env") / ".env")   # an empty, made-up .env
    for name in KEY_NAMES:
        monkeypatch.delenv(name, raising=False)

    def blocked(self, request, **kw):
        raise InternetBlocked(f"Tests must not use the internet (tried {request.url})")
    monkeypatch.setattr(requests.Session, "send", blocked)

    def no_claude(goal, description):
        raise icp_ai.ClaudeUnavailable("Tests never run Claude.")
    monkeypatch.setattr(icp_ai, "fill_filters", no_claude)
