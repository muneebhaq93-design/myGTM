"""Safety rules for EVERY test (pytest runs this file first, automatically).

1. Your real .env and API keys are never read: the .env file is swapped for an empty one in a
   temp folder, and the key names are removed from the environment. So no test can use your
   Tavily, Companies House or SEC settings, and none can spend a credit.
2. No test can reach the internet or start a program: any web request, any connection that
   leaves this computer and any subprocess (such as `claude` or `git`) fails AT ONCE with a
   clear message, so a test can never sit waiting on the network, a program or Claude.
   (Connections to 127.0.0.1 stay allowed: Streamlit's test runner uses them internally.)
   Tests use fake answers instead (see FakeHttp / FakeBoards in the tests).
3. Your own ICP profiles are never read: profiles.PROFILES_DIR is swapped for a temp folder
   that holds only a copy of the shipped example (profiles/example.yaml), made active.
4. Your real database (data/pipeline.db) can never be opened: db.connect refuses it at once
   with a clear message, even when a test forgets to give a temp database. (A page or button
   that opens "the" database must be pointed at a temp one by the test.)
5. No test runs Claude: "Fill the filters with Claude" and every `claude -p` call (ice breakers)
   are replaced by stubs that say so.
   A test that needs Claude's answer fakes it (tests/fixtures/claude_dental_reply.txt).
"""
import shutil
import socket
from pathlib import Path
import subprocess

import pytest
import requests

from gtm import claude, db, env, icp_ai, profiles
from gtm.config import ROOT

REAL_DB = (ROOT / "data" / "pipeline.db").resolve()

KEY_NAMES = ["TAVILY_API_KEY", "COMPANIES_HOUSE_API_KEY", "SEC_CONTACT_EMAIL"]


LOCAL = {"127.0.0.1", "::1", "localhost"}


class InternetBlocked(RuntimeError):
    pass


class ProgramBlocked(RuntimeError):
    pass


class RealDatabaseBlocked(RuntimeError):
    pass


@pytest.fixture(autouse=True)
def no_real_keys_no_internet_no_claude(tmp_path_factory, monkeypatch):
    monkeypatch.setattr(env, "ENV_FILE", tmp_path_factory.mktemp("env") / ".env")   # an empty, made-up .env
    for name in KEY_NAMES:
        monkeypatch.delenv(name, raising=False)

    folder = tmp_path_factory.mktemp("profiles")   # only the example profile, never yours
    shutil.copy(ROOT / "profiles" / "example.yaml", folder / "example.yaml")
    (folder / "active.txt").write_text("example.yaml\n", encoding="utf-8")
    monkeypatch.setattr(profiles, "PROFILES_DIR", folder)

    # No test ever waits for a site's pause between requests, and robots.txt is read afresh.
    from gtm.sources import access, web
    monkeypatch.setattr(web, "wait", lambda seconds: None)
    monkeypatch.setattr(access, "_robots", {})

    real_db_connect = db.connect

    def guarded_connect(path=db.DB_PATH, *a, **kw):
        if str(path) != ":memory:" and Path(path).resolve() == REAL_DB:
            raise RealDatabaseBlocked("Tests must never open data/pipeline.db; give this test a temp database")
        return real_db_connect(path, *a, **kw)
    monkeypatch.setattr(db, "connect", guarded_connect)

    def blocked(self, request, **kw):
        raise InternetBlocked(f"Tests must not use the internet (tried {request.url})")
    monkeypatch.setattr(requests.Session, "send", blocked)

    real_connect, real_lookup = socket.socket.connect, socket.getaddrinfo

    def connect(self, address):
        if isinstance(address, tuple) and address[0] not in LOCAL:
            raise InternetBlocked(f"Tests must not use the internet (tried {address[0]})")
        return real_connect(self, address)

    def lookup(host, *args, **kw):
        if host not in LOCAL and host is not None:
            raise InternetBlocked(f"Tests must not use the internet (looked up {host})")
        return real_lookup(host, *args, **kw)
    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "getaddrinfo", lookup)

    def no_programs(self, args, *a, **kw):
        raise ProgramBlocked(f"Tests must not start programs (tried {str(args)[:80]}); fake it instead")
    monkeypatch.setattr(subprocess.Popen, "__init__", no_programs)

    def no_claude(goal, description):
        raise icp_ai.ClaudeUnavailable("Tests never run Claude.")
    monkeypatch.setattr(icp_ai, "fill_filters", no_claude)

    def no_claude_at_all(prompt, **kw):
        raise claude.ClaudeUnavailable("Tests never run Claude.")
    monkeypatch.setattr(claude, "ask", no_claude_at_all)
