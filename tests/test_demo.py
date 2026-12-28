"""Demo mode (gtm/demo.py): made-up data only, and the real database is never touched."""
import csv
from datetime import date

from gtm import cli, db, demo, engine, queries
from gtm.config import DEMO_DIR

TODAY = date(2026, 12, 28)


def test_demo_builds_a_full_made_up_dataset(tmp_path):
    counts = demo.build(tmp_path / "run", today=TODAY)
    assert counts["companies"] == 25 and counts["people"] >= 30 and counts["signals"] >= 25

    conn = db.connect(tmp_path / "run" / "demo.db")
    t = TODAY.isoformat()
    assert len(queries.todays_people(conn, t)) == 8                  # Today has people
    assert queries.follow_ups_due(conn, t)                           # and follow-ups
    assert all(c["score"] > 0 for c in queries.all_companies(conn))  # every company fits the example profile
    assert conn.execute("SELECT COUNT(*) FROM people WHERE status = 'Skip'").fetchone()[0] == 3
    assert len(engine.waiting_people(conn)) >= 10                    # "Find new people" works with no search
    assert (tmp_path / "run" / "profiles" / "active.txt").read_text().strip() == "example.yaml"
    assert "TAVILY" not in (tmp_path / "run" / ".env").read_text()   # no keys in demo mode


def test_demo_data_is_obviously_fake():
    """No real domains, emails or LinkedIn links in the shared demo files."""
    for name in ("companies.csv", "people.csv", "signals.csv", "research.csv", "icebreakers.csv"):
        text = (DEMO_DIR / name).read_text(encoding="utf-8")
        assert "@" not in text and "linkedin" not in text.lower(), name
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
