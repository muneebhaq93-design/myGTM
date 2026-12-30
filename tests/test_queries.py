from gtm import db, queries

TODAY = "2026-12-23"


def setup(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    cid = db.upsert_company(conn, "Acme Agency", profile_id="example", company_type="agency")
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
    assert names(queries.todays_people(conn, "example", TODAY)) == ["New Today"]   # not-a-fit and waiting are not
    assert names(queries.follow_ups_due(conn, "example", TODAY)) == ["Due Back"]           # skipped and later are not
    assert "Old Not Sent" in names(queries.earlier_not_sent(conn, "example", TODAY))
    assert queries.todays_people(conn, "example", TODAY)[0]["company"] == "Acme Agency"    # company joined in

    db.set_request_sent(conn, ids["old"], True)   # sent today (the real date)...
    from datetime import date
    real_today = date.today().isoformat()
    assert "Old Not Sent" in names(queries.earlier_not_sent(conn, "example", real_today))   # ...stays today, so you can undo
    assert "Old Not Sent" not in names(queries.earlier_not_sent(conn, "example", "2099-01-01"))  # gone on later days


def test_today_stats(tmp_path):
    conn, ids = setup(tmp_path)
    db.mark_not_fit(conn, ids["notfit"])        # not a fit: no longer counted
    db.set_request_sent(conn, ids["new"], True)
    db.set_status(conn, ids["due"], "In conversation")
    s = queries.today_stats(conn, "example", TODAY)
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
    assert pid not in [p["id"] for p in queries.todays_people(conn, "example", TODAY)]   # gone from Today at once
    assert db.add_person(conn, row()["company_id"], "New Today")[1] is False   # never added again

    db.restore(conn, pid, old)
    assert row()["status"] == "Connected" and row()["skip_reason"] is None
    assert pid in [p["id"] for p in queries.todays_people(conn, "example", TODAY)]


def test_low_signals_by_company(tmp_path):
    conn, ids = setup(tmp_path)
    cid = conn.execute("SELECT id FROM companies").fetchone()[0]
    db.add_signal(conn, cid, "hiring", "Hiring SDR", url="https://x.com/job")
    sid = conn.execute("SELECT id FROM signals").fetchone()[0]
    db.save_date_check(conn, sid, None, "low", "source not reachable (404, page is gone)")
    assert queries.low_signals_by_company(conn, "example")[cid][0]["date_check"].startswith("source not reachable")


def test_follow_up_can_be_cleared_and_sent_toggle_leaves_it_alone(tmp_path):
    conn, ids = setup(tmp_path)
    pid = ids["old"]
    due = lambda: [p["name"] for p in queries.follow_ups_due(conn, "example", TODAY)]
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


def test_all_people_newest_first_and_history(tmp_path):
    conn, ids = setup(tmp_path)
    everyone = queries.all_people(conn, "example")
    assert len(everyone) == 7 and everyone[0]["date_added"] == TODAY   # skipped included, newest first
    assert everyone[-1]["name"] == "Found Waiting"                     # no date yet: last
    db.set_status(conn, ids["new"], "Engaging")
    db.update_person(conn, ids["new"], notes="Likes Clay")
    assert [h["action"] for h in queries.history(conn, ids["new"])] == ["Status set to Engaging"]


def test_company_signals_newest_first(tmp_path):
    conn, ids = setup(tmp_path)
    cid = conn.execute("SELECT id FROM companies").fetchone()[0]
    db.add_signal(conn, cid, "news", "Old news", url="a", signal_date="2026-10-01")
    db.add_signal(conn, cid, "funding", "$2M seed", url="b", signal_date="2026-12-01")
    assert [s["title"] for s in queries.company_signals(conn, cid)] == ["$2M seed", "Old news"]


def test_all_companies_counts_and_top_signal(tmp_path):
    conn, ids = setup(tmp_path)
    cid = conn.execute("SELECT id FROM companies").fetchone()[0]
    db.add_signal(conn, cid, "hiring", "Hiring Head of Growth", url="j")
    db.add_signal(conn, cid, "funding", "$3M seed", url="f")
    db.mark_not_fit(conn, ids["new"])
    c = queries.all_companies(conn, "example")[0]
    assert c["name"] == "Acme Agency" and c["signal_count"] == 2
    assert c["people_count"] == 5                     # 7 people minus 2 skipped
    assert c["top_signal"] == "Raised $3M seed"       # funding beats hiring
    names_here = [p["name"] for p in queries.company_people(conn, cid)]
    assert set(names_here[-2:]) == {"New Today", "Skipped Due"}   # skipped people come last
