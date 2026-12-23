from gtm import db, queries

TODAY = "2026-12-23"


def setup(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    cid = db.upsert_company(conn, "Acme Agency", company_type="agency")
    add = lambda name, **f: db.add_person(conn, cid, name, **f)[0]
    ids = {
        "new": add("New Today", date_added=TODAY),
        "notfit": add("Not A Fit Today", date_added=TODAY),
        "waiting": add("Found Waiting", date_added=None),   # found, no free slot yet
        "due": add("Due Back", date_added="2026-12-01", next_follow_up="2026-12-22", status="Connected"),
        "later": add("Due Later", date_added="2026-12-01", next_follow_up="2026-12-30"),
        "old": add("Old Not Sent", date_added="2026-12-21"),
        "skip": add("Skipped Due", date_added="2026-12-01", next_follow_up="2026-12-20", status="Skip"),
    }
    return conn, ids


def names(rows):
    return [r["name"] for r in rows]


def test_today_lists(tmp_path):
    conn, ids = setup(tmp_path)
    db.mark_not_fit(conn, ids["notfit"], "Wrong size")
    assert names(queries.todays_people(conn, TODAY)) == ["New Today"]   # not-a-fit and waiting are not
    assert names(queries.follow_ups_due(conn, TODAY)) == ["Due Back"]           # skipped and later are not
    assert "Old Not Sent" in names(queries.earlier_not_sent(conn, TODAY))
    assert queries.todays_people(conn, TODAY)[0]["company"] == "Acme Agency"    # company joined in

    db.set_request_sent(conn, ids["old"], True)   # sent today (the real date)...
    from datetime import date
    real_today = date.today().isoformat()
    assert "Old Not Sent" in names(queries.earlier_not_sent(conn, real_today))   # ...stays today, so you can undo
    assert "Old Not Sent" not in names(queries.earlier_not_sent(conn, "2099-01-01"))  # gone on later days


def test_today_stats(tmp_path):
    conn, ids = setup(tmp_path)
    db.mark_not_fit(conn, ids["notfit"])        # not a fit: no longer counted
    db.set_request_sent(conn, ids["new"], True)
    db.set_status(conn, ids["due"], "In conversation")
    s = queries.today_stats(conn, TODAY)
    assert s == {"added_today": 1, "total": 5, "requests_sent": 1, "waiting": 1, "in_conversation": 1}
    actions = [h["action"] for h in conn.execute("SELECT action FROM history WHERE person_id = ?", (ids["due"],))]
    assert actions == ["Status set to In conversation"]


def test_not_a_fit_and_restore(tmp_path):
    conn, ids = setup(tmp_path)
    pid = ids["new"]
    db.set_status(conn, pid, "Connected")
    old = db.mark_not_fit(conn, pid, "Wrong region")
    row = lambda: dict(conn.execute("SELECT * FROM people WHERE id = ?", (pid,)).fetchone())
    assert old == "Connected" and row()["status"] == "Skip" and row()["skip_reason"] == "Wrong region"
    assert pid not in [p["id"] for p in queries.todays_people(conn, TODAY)]   # gone from Today at once
    assert db.add_person(conn, row()["company_id"], "New Today")[1] is False   # never added again

    db.restore(conn, pid, old)
    assert row()["status"] == "Connected" and row()["skip_reason"] is None
    assert pid in [p["id"] for p in queries.todays_people(conn, TODAY)]


def test_low_signals_by_company(tmp_path):
    conn, ids = setup(tmp_path)
    cid = conn.execute("SELECT id FROM companies").fetchone()[0]
    db.add_signal(conn, cid, "hiring", "Hiring SDR", url="https://x.com/job")
    sid = conn.execute("SELECT id FROM signals").fetchone()[0]
    db.save_date_check(conn, sid, None, "low", "source not reachable (404, page is gone)")
    assert queries.low_signals_by_company(conn)[cid][0]["date_check"].startswith("source not reachable")


def test_follow_up_can_be_cleared_and_sent_toggle_leaves_it_alone(tmp_path):
    conn, ids = setup(tmp_path)
    pid = ids["old"]
    due = lambda: [p["name"] for p in queries.follow_ups_due(conn, TODAY)]
    follow_up = lambda: conn.execute("SELECT next_follow_up FROM people WHERE id = ?", (pid,)).fetchone()[0]

    db.set_follow_up(conn, pid, TODAY)
    assert "Old Not Sent" in due()
    # The Sent switch never sets or removes a follow-up date, on or off.
    db.set_request_sent(conn, pid, True)
    db.set_request_sent(conn, pid, False)
    assert follow_up() == TODAY and "Old Not Sent" in due()
    # Clearing the date takes them off "Follow-ups due".
    db.set_follow_up(conn, pid, None)
    assert follow_up() is None and "Old Not Sent" not in due()
