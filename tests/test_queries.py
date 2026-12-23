from gtm import db, queries

TODAY = "2026-12-23"


def setup(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    cid = db.upsert_company(conn, "Acme Agency", company_type="agency")
    add = lambda name, **f: db.add_person(conn, cid, name, review=f.pop("review", "approved"), **f)[0]
    ids = {
        "new": add("New Today", date_added=TODAY),
        "pending": add("Waiting Review", date_added=TODAY, review="pending"),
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
    assert names(queries.todays_people(conn, TODAY)) == ["New Today"]          # pending is not on the list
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
    db.set_request_sent(conn, ids["new"], True)
    db.set_status(conn, ids["due"], "In conversation")
    s = queries.today_stats(conn, TODAY)
    assert s == {"added_today": 1, "total": 5, "requests_sent": 1, "waiting": 1, "in_conversation": 1}
    actions = [h["action"] for h in conn.execute("SELECT action FROM history WHERE person_id = ?", (ids["due"],))]
    assert actions == ["Status set to In conversation"]
