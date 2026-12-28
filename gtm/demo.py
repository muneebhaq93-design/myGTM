"""Demo mode: try My GTM with a made-up dataset, no keys and no real data.

    python -m gtm demo              build a fresh demo database and open the dashboard
    python -m gtm demo --build-only just build it (used by the tests)

The made-up data lives in data/demo/*.csv (shared on GitHub). build() turns it into a new
database in data/demo/run/demo.db, next to a copy of the example profile and an empty .env.
The dashboard is then started with MYGTM_DEMO=1, which points db.DB_PATH, profiles.PROFILES_DIR
and env.ENV_FILE at that folder (see gtm/config.py). Your real data/pipeline.db, your own
profiles and your .env are never opened.

Dates in the CSV files are "days ago", so the demo always looks fresh: people added 0 days ago
are on Today, people with no date are waiting for the "Find new people" button.
"""
import csv
import os
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from . import db, engine, profiles
from .config import DEMO_DIR, DEMO_RUN, ROOT

EXAMPLE_PROFILE = "example.yaml"
KEY_NAMES = ["TAVILY_API_KEY", "COMPANIES_HOUSE_API_KEY", "SEC_CONTACT_EMAIL"]


def _rows(name: str, data_dir: Path) -> list[dict]:
    with open(Path(data_dir) / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _day(days_ago: str, today: date, future: bool = False) -> str | None:
    """'3' -> the date 3 days before today ('-1' = yesterday's follow-up, in the past). '' -> None."""
    if (days_ago or "").strip() == "":
        return None
    n = int(days_ago)
    return (today + timedelta(days=n) if future else today - timedelta(days=n)).isoformat()


def build(run_dir: Path | str = DEMO_RUN, data_dir: Path | str = DEMO_DIR, today: date | None = None) -> dict:
    """Build a fresh demo folder (database, example profile, empty .env). Returns counts."""
    run_dir, today = Path(run_dir), today or date.today()
    if run_dir.resolve() in {(ROOT / "data").resolve(), ROOT.resolve()}:
        raise ValueError("The demo folder must be its own folder, never data/ itself.")
    if run_dir.exists():
        shutil.rmtree(run_dir)                       # always start from scratch
    (run_dir / "profiles").mkdir(parents=True)
    shutil.copy(ROOT / "profiles" / EXAMPLE_PROFILE, run_dir / "profiles" / EXAMPLE_PROFILE)
    profiles.set_active(EXAMPLE_PROFILE, run_dir / "profiles")
    (run_dir / ".env").write_text("# Demo mode: no keys, so nothing is searched or spent.\n", encoding="utf-8")

    conn = db.connect(run_dir / "demo.db")
    ids = {}
    for c in _rows("companies.csv", data_dir):
        ids[c["name"]] = cid = db.upsert_company(
            conn, c["name"], website=c["website"], company_type=c["company_type"], country=c["country"],
            headcount=c["headcount"], founded_year=int(c["founded_year"]) if c["founded_year"] else None,
            funding_status=c["funding_status"], last_funding=c["last_funding"], tech_stack=c["tech_stack"],
            what_they_do=c["what_they_do"], date_found=_day(c["found_days_ago"], today))
        # A few facts with their source, so the detail panels have something to show.
        for field in ("country", "headcount", "company_type"):
            db.add_fact(conn, cid, field, c[field], c["website"] + "/about")

    for s in _rows("signals.csv", data_dir):
        db.add_signal(conn, ids[s["company"]], s["kind"], s["title"], s["detail"], s["url"],
                      _day(s["days_ago"], today), s["source"])

    people = {}
    for p in _rows("people.csv", data_dir):
        cid = ids[p["company"]]
        kind = conn.execute("SELECT company_type FROM companies WHERE id = ?", (cid,)).fetchone()[0]
        sent_on = _day(p["request_sent_days_ago"], today)
        pid, _ = db.add_person(
            conn, cid, p["name"], p["role"], person_type=kind, date_added=_day(p["added_days_ago"], today),
            status=p["status"], skip_reason=p["skip_reason"] or None, notes=p["notes"] or None,
            request_sent=int(bool(sent_on)), request_sent_on=sent_on,
            next_follow_up=_day(p["follow_up_in_days"], today, future=True))
        people[p["name"]] = pid
        if sent_on:
            db.log_history(conn, pid, "Sent connection request", on=sent_on)

    for r in _rows("research.csv", data_dir):
        pid = people[r["person"]]
        cid = conn.execute("SELECT company_id FROM people WHERE id = ?", (pid,)).fetchone()[0]
        conn.execute("INSERT INTO research (company_id, person_id, kind, title, detail, url, info_date, source, found_on) "
                     "VALUES (?,?,?,?,?,?,?,?,?)", (cid, pid, r["kind"], r["title"], r["detail"], r["url"],
                                                   _day(r["days_ago"], today), r["source"], today.isoformat()))
        db.update_person(conn, pid, researched_on=today.isoformat())

    for i in _rows("icebreakers.csv", data_dir):
        pid = people[i["person"]]
        fact = conn.execute("SELECT detail, url FROM research WHERE person_id = ? AND title = ?",
                            (pid, i["fact_title"])).fetchone()
        conn.execute("INSERT INTO icebreakers (person_id, kind, text, fact, source_url, source_label, written_on) "
                     "VALUES (?,?,?,?,?,?,?)", (pid, i["kind"], i["text"], fact["detail"], fact["url"],
                                                i["source_label"], today.isoformat()))
        db.update_person(conn, pid, icebreakers_on=today.isoformat())
    conn.commit()

    # Scores come from the example profile, exactly as for real data.
    engine.rescore(conn, profiles.load(EXAMPLE_PROFILE, run_dir / "profiles"), today.isoformat())
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("companies", "people", "signals", "icebreakers")}
    conn.close()
    return counts


DEMO_PORT = 8502   # the real dashboard uses 8501, so the two never get mixed up


def open_dashboard() -> int:
    """Start the dashboard on the demo folder. Your keys are left out, so nothing is spent."""
    child = {k: v for k, v in os.environ.items() if k not in KEY_NAMES}
    child["MYGTM_DEMO"] = "1"
    return subprocess.call([sys.executable, "-m", "streamlit", "run", str(ROOT / "app.py"),
                            "--server.port", str(DEMO_PORT)], cwd=ROOT, env=child)
