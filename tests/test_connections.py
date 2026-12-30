"""The shared 24-hour connection counter (gtm/connections.py): one LinkedIn account, so it counts
every profile, over a rolling 24 hours. Made-up people in temp databases; times are fixed, so the
tests never depend on the clock."""
from datetime import datetime, timedelta, timezone

from streamlit.testing.v1 import AppTest

from gtm import connections, db, profiles

NOW = datetime(2026, 12, 30, 18, 0, tzinfo=timezone.utc)
CFG = {"connections": {"limit_per_24h": 20, "warn_at": 15}}


def setup(tmp_path, folder=None):
    """Two workspaces (Agencies, SaaS) with people waiting to be contacted."""
    folder = folder or profiles.PROFILES_DIR
    base = profiles.load("example.yaml")
    base.pop("file")
    for pid, short in (("agencies", "Agencies"), ("saas", "SaaS")):
        profiles.save({**base, "id": pid, "name": f"{short} profile", "short_name": short}, folder)
    conn = db.connect(tmp_path / "t.db")
    people = {}
    for pid in ("agencies", "saas"):
        cid = db.upsert_company(conn, f"{pid} Co", profile_id=pid, company_type="agency")
        for i in range(25):
            people[(pid, i)], _ = db.add_person(conn, cid, f"Person {pid} {i}", role="Founder", person_type="agency")
    return conn, people


def sent(conn, pid, hours_ago):
    db.set_request_sent(conn, pid, True, at=(NOW - timedelta(hours=hours_ago)).isoformat())


def test_rolling_24_hours_across_every_profile(tmp_path):
    conn, people = setup(tmp_path)
    sent(conn, people[("agencies", 0)], 1)
    sent(conn, people[("agencies", 1)], 23.9)
    sent(conn, people[("saas", 0)], 5)
    sent(conn, people[("saas", 1)], 30)               # yesterday afternoon: out of the window
    s = connections.status(conn, CFG, NOW)
    assert s["count"] == 3 and s["by_profile"] == [("Agencies", 2), ("SaaS", 1)]
    assert connections.line(s) == "Connections sent in the last 24 hours: 3 / 20 (Agencies 2 · SaaS 1)"
    assert [x["name"] for x in s["sent"]] == ["Person agencies 0", "Person saas 0", "Person agencies 1"]  # newest first
    # Rolling, not the calendar day: 7 minutes later the 23.9-hour-old one has left.
    assert connections.status(conn, CFG, NOW + timedelta(minutes=7))["count"] == 2


def test_exactly_24_hours_old_no_longer_counts(tmp_path):
    conn, people = setup(tmp_path)
    sent(conn, people[("agencies", 0)], 24)
    sent(conn, people[("agencies", 1)], 24 - 1 / 3600)  # one second younger
    assert connections.status(conn, CFG, NOW)["count"] == 1


def test_off_then_on_counts_once_with_the_new_time(tmp_path):
    conn, people = setup(tmp_path)
    pid = people[("saas", 3)]
    sent(conn, pid, 2)
    db.set_request_sent(conn, pid, False)                # undo: the entry is removed
    row = conn.execute("SELECT request_sent_at, request_sent FROM people WHERE id = ?", (pid,)).fetchone()
    assert tuple(row) == (None, 0) and connections.status(conn, CFG, NOW)["count"] == 0
    sent(conn, pid, 0.5)                                  # on again: counts once, at the new time
    s = connections.status(conn, CFG, NOW)
    assert s["count"] == 1 and s["sent"][0]["at"] == NOW - timedelta(hours=0.5)


def test_the_time_is_saved_in_utc():
    stamp = db.utc_now()
    assert stamp.endswith("+00:00") and abs(datetime.fromisoformat(stamp) - datetime.now(timezone.utc)) < timedelta(minutes=1)


def test_colours_limit_and_next_free_slot(tmp_path):
    conn, people = setup(tmp_path)
    for i in range(14):
        sent(conn, people[("agencies", i)], 20 - i)       # the oldest was 20 hours ago
    assert connections.status(conn, CFG, NOW)["level"] == "normal"
    sent(conn, people[("saas", 0)], 1)
    assert connections.status(conn, CFG, NOW)["level"] == "amber"          # 15
    for i in range(1, 5):
        sent(conn, people[("saas", i)], 1)
    s = connections.status(conn, CFG, NOW)
    assert s["count"] == 19 and s["level"] == "amber" and s["next_free"] is None
    sent(conn, people[("saas", 5)], 0.1)
    s = connections.status(conn, CFG, NOW)
    assert s["count"] == 20 and s["level"] == "red" and connections.at_limit(conn, CFG, NOW)
    assert s["next_free"] == NOW - timedelta(hours=20) + timedelta(hours=24)  # the oldest turns 24 hours old


def test_requests_marked_before_the_counter_are_counted_apart_never_guessed(tmp_path):
    conn, people = setup(tmp_path)
    conn.execute("UPDATE people SET request_sent = 1, request_sent_on = '2026-12-20', request_sent_at = NULL "
                 "WHERE id IN (?, ?)", (people[("agencies", 0)], people[("saas", 0)]))
    conn.commit()
    s = connections.status(conn, CFG, NOW)
    assert s["count"] == 0 and s["untimed"] == 2


def test_the_limit_comes_from_config():
    assert connections.settings({"connections": {"limit_per_24h": 30, "warn_at": 25}}) == {"limit": 30, "warn_at": 25}
    assert connections.settings({}) == {"limit": 20, "warn_at": 15}
    from gtm.config import load_config
    assert connections.settings(load_config()) == {"limit": 20, "warn_at": 15}   # what config.yaml says


def test_today_at_the_limit_shows_red_and_asks_before_marking_sent(tmp_path, monkeypatch):
    conn, people = setup(tmp_path)
    profiles.set_active("agencies-profile.yaml")
    real = db.connect
    monkeypatch.setattr(db, "connect", lambda p=tmp_path / "t.db": real(p))
    from gtm import engine
    monkeypatch.setattr(engine, "tavily_status", lambda *a, **k: {
        "account": None, "pending": 0, "used": 0, "limit": 1000, "left": 950, "keep_spare": 50, "from_account": False})
    now = datetime.now(timezone.utc)
    for i in range(20):                                   # 20 sent in the last hour, in both profiles
        db.set_request_sent(conn, people[("saas" if i % 2 else "agencies", i)], True,
                            at=(now - timedelta(minutes=50 - i)).isoformat())
    from pathlib import Path
    at = AppTest.from_file(str(Path(__file__).parent.parent / "views" / "today.py"), default_timeout=30).run()
    assert not at.exception
    banner = next(m.value for m in at.markdown if 'class="gtm-counter' in m.value)
    assert "gtm-counter-red" in banner and "20 / 20 (Agencies 10 · SaaS 10)" in banner
    assert "Limit reached. Next free slot at" in banner
    # Switching Request sent on for someone else asks first, and saves nothing yet.
    waiting = people[("agencies", 21)]
    at.toggle(key=f"sent_{waiting}").set_value(True).run()
    assert conn.execute("SELECT request_sent FROM people WHERE id = ?", (waiting,)).fetchone()[0] == 0
    assert at.session_state["confirm_sent"] == waiting
    assert any("Mark as sent anyway" in m.value or "as sent anyway" in m.value for m in at.markdown)
    next(b for b in at.button if b.label == "Yes, mark as sent").click().run()
    assert conn.execute("SELECT request_sent FROM people WHERE id = ?", (waiting,)).fetchone()[0] == 1
