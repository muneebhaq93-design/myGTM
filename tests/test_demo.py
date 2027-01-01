"""Demo mode (gtm/demo.py): made-up data only, and the real database is never touched."""
import csv
from datetime import date, datetime, timezone

from gtm import cli, connections, db, demo, engine, profiles, queries
from gtm.config import DEMO_DIR

TODAY = date(2026, 12, 28)


def test_demo_builds_a_full_made_up_dataset(tmp_path, monkeypatch):
    now = datetime(2026, 12, 28, 18, 0, tzinfo=timezone.utc)
    counts = demo.build(tmp_path / "run", today=TODAY, now=now)
    assert counts["companies"] == 25 and counts["people"] >= 30 and counts["signals"] >= 25

    conn = db.connect(tmp_path / "run" / "demo.db")
    t = TODAY.isoformat()
    # Two separate workspaces (an agency one and a SaaS one), each with its own Today.
    for pid, companies in (("demo-agency-owners", 16), ("demo-saas-founders", 9)):
        assert len(queries.all_companies(conn, pid)) == companies
        assert len(queries.todays_people(conn, pid, t)) == 4                     # Today has people
        assert queries.follow_ups_due(conn, pid, t)                              # and follow-ups
        assert all(c["score"] > 0 for c in queries.all_companies(conn, pid))     # every company fits its profile
        assert len(engine.waiting_people(conn, pid)) >= 5                        # "Find new people" works with no search
    assert conn.execute("SELECT COUNT(*) FROM people WHERE status = 'Skip'").fetchone()[0] == 3
    folder = tmp_path / "run" / "profiles"
    assert (folder / "active.txt").read_text().strip() == "demo-agency-owners.yaml"
    assert [p["short_name"] for p in profiles.list_profiles(folder)] == ["Agencies", "SaaS", "Dental"]
    dental = profiles.load("demo-dental-seo.yaml", folder)              # the made-up profile outside GTM
    assert profiles.finders_on(dental) == [] and queries.all_companies(conn, "demo-dental-seo") == []
    assert (folder / "example.yaml").exists()                                     # the template for + New profile
    # A few logged connection requests for the shared 24-hour counter.
    monkeypatch.setattr(profiles, "PROFILES_DIR", folder)   # the counter names the demo profiles
    s = connections.status(conn, {}, now)
    assert s["count"] == 5 and s["by_profile"] == [("Agencies", 3), ("Dental", 0), ("SaaS", 2)] and s["untimed"] == 0
    assert "TAVILY" not in (tmp_path / "run" / ".env").read_text()   # no keys in demo mode


def test_demo_data_is_obviously_fake():
    """No real domains, emails or LinkedIn links in the shared demo files."""
    import re
    names = ["companies.csv", "people.csv", "signals.csv", "research.csv", "icebreakers.csv", "profiles.yaml",
             "dental_profile.yaml", "web.yaml", "claude.yaml"] + [f"web/{p.name}" for p in (DEMO_DIR / "web").iterdir()]
    for name in names:
        text = (DEMO_DIR / name).read_text(encoding="utf-8")
        assert "@" not in text and "linkedin" not in text.lower(), name
    # The made-up web and Claude answers only name example.com sites.
    for name in ["web.yaml", "claude.yaml"] + [n for n in names if n.startswith("web/")]:
        hosts = re.findall(r"https?://([a-z0-9.-]+)", (DEMO_DIR / name).read_text(encoding="utf-8"))
        assert hosts and all(h.endswith(".example.com") for h in hosts) or name.startswith("web/"), name
        assert all(h.endswith(".example.com") for h in hosts), (name, hosts)
    with open(DEMO_DIR / "companies.csv", encoding="utf-8") as f:
        assert all(r["website"].endswith(".example.com") for r in csv.DictReader(f))
    with open(DEMO_DIR / "signals.csv", encoding="utf-8") as f:
        assert all(".example.com/" in r["url"] for r in csv.DictReader(f))


def test_demo_command_never_opens_the_real_database(tmp_path, monkeypatch, capsys):
    opened = []
    monkeypatch.setattr(db, "connect", lambda *a, **k: opened.append(a) or (_ for _ in ()).throw(AssertionError))
    monkeypatch.setattr(demo, "build", lambda: {"companies": 25, "people": 34, "signals": 30, "icebreakers": 5})
    cli.main(["demo", "--build-only"])
    assert opened == [] and "were not touched" in capsys.readouterr().out
