import sqlite3

from gtm import cli, db, importer


def use_temp_db(tmp_path, monkeypatch):
    """Point the CLI at a fresh database file in a temp folder."""
    path = tmp_path / "t.db"
    real_connect = db.connect
    monkeypatch.setattr(db, "connect", lambda p=path: real_connect(p))
    return real_connect(path)


def test_import_csv_makes_companies_people_and_facts(tmp_path, monkeypatch):
    conn = use_temp_db(tmp_path, monkeypatch)
    cli.main(["import-csv", "tests/fixtures/sample_companies.csv"])
    names = [r["name"] for r in conn.execute("SELECT name FROM companies")]
    assert "Lumenfold" in names and len(names) == 9

    # "A and B (founders)" becomes two people with the same role.
    people = conn.execute("SELECT p.name, p.role FROM people p JOIN companies c ON c.id = p.company_id "
                          "WHERE c.name = 'Quietdesk (YC)' ORDER BY p.name").fetchall()
    assert [tuple(r) for r in people] == [("Mira Lang", "founders"), ("Theo Lang", "founders")]

    # The Bramblewick bug: one founder, not split in two at the ";" inside brackets.
    bramble = [r["name"] for r in conn.execute(
        "SELECT p.name FROM people p JOIN companies c ON c.id = p.company_id WHERE c.name LIKE 'Bramblewick%' ORDER BY p.id")]
    assert bramble == ["Omar Haddad", "Lucy Tran"]

    lumenfold = dict(conn.execute("SELECT * FROM companies WHERE name = 'Lumenfold'").fetchone())
    assert lumenfold["country"] == "Canada" and lumenfold["funding_status"] == "funded"
    grace = dict(conn.execute("SELECT * FROM people WHERE name = 'Grace Mbeki'").fetchone())
    assert grace["why_now"].startswith("Raised $5M Series A")
    assert grace["status"] == "To connect" and grace["date_added"]

    # Facts keep their source; a guessed company type is low confidence.
    facts = {f["field"]: f for f in db.facts_for(conn, lumenfold["id"])}
    assert facts["country"]["source_url"].startswith("https://news.example")
    assert facts["country"]["confidence"] == "medium"
    assert facts["company_type"]["confidence"] == "low"

    # Importing twice never adds duplicates.
    cli.main(["import-csv", "tests/fixtures/sample_companies.csv"])
    assert conn.execute("SELECT COUNT(*) FROM people").fetchone()[0] == 12  # 13 before the Bramblewick fix


def test_split_founders_keeps_semicolons_inside_brackets():
    text = "Omar Haddad (co-founder; ex-COO Acme Media); Lucy Tran (co-founder, product/tech)"
    assert importer.split_founders(text) == [
        ("Omar Haddad", "co-founder; ex-COO Acme Media"),
        ("Lucy Tran", "co-founder, product/tech"),
    ]


def test_confidence_two_sources_agree_is_high(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    cid = db.upsert_company(conn, "Acme", profile_id="example")
    db.add_fact(conn, cid, "headcount", "25", "https://acme.com/about")
    assert db.facts_for(conn, cid)[0]["confidence"] == "medium"
    db.add_fact(conn, cid, "headcount", "25", "https://news.example/acme")
    db.add_fact(conn, cid, "headcount", "25", "https://news.example/acme")  # same again: ignored
    facts = db.facts_for(conn, cid)
    assert len(facts) == 2 and {f["confidence"] for f in facts} == {"high"}


def test_request_sent_toggle_and_delete(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    cid = db.upsert_company(conn, "Acme", profile_id="example")
    db.add_signal(conn, cid, "hiring", "Hiring Head of Sales", url="https://acme.com/jobs")
    pid, new = db.add_person(conn, cid, "Jane Doe", role="CEO")
    assert new and not db.add_person(conn, cid, "jane doe")[1]  # duplicate (any case) is skipped

    p = conn.execute("SELECT * FROM people WHERE id = ?", (pid,)).fetchone()
    assert p["why_now"] == "Hiring Head of Sales" and p["why_now_url"] == "https://acme.com/jobs"
    assert db.linkedin_link(dict(p), "Acme").startswith("https://www.google.com/search?q=")

    db.set_request_sent(conn, pid, True)
    p = conn.execute("SELECT * FROM people WHERE id = ?", (pid,)).fetchone()
    assert p["request_sent"] == 1 and p["request_sent_on"] and p["status"] == "Request sent"
    db.set_request_sent(conn, pid, False)
    p = conn.execute("SELECT * FROM people WHERE id = ?", (pid,)).fetchone()
    assert p["request_sent"] == 0 and p["request_sent_on"] is None and p["status"] == "To connect"

    db.add_fact(conn, cid, "role", "CEO", "https://acme.com/team", person_id=pid)
    db.delete_person(conn, pid)
    for table in ("people", "history"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM facts WHERE person_id IS NOT NULL").fetchone()[0] == 0


def test_migrates_old_job_hunt_database(tmp_path):
    path = tmp_path / "pipeline.db"
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE companies (id INTEGER PRIMARY KEY, name TEXT, website TEXT, hq TEXT, team_size TEXT,
            what_they_do TEXT, remote_fit TEXT, priority TEXT, stage TEXT, last_action TEXT,
            next_step_due TEXT, notes TEXT, brief TEXT, engagement_angles TEXT, created_at TEXT, updated_at TEXT);
        CREATE TABLE signals (id INTEGER PRIMARY KEY, company_id INTEGER, kind TEXT, title TEXT,
            detail TEXT, url TEXT, signal_date TEXT, source TEXT);
        CREATE TABLE founders (id INTEGER PRIMARY KEY, company_id INTEGER, name TEXT, role TEXT, linkedin_url TEXT);
        CREATE TABLE activities (id INTEGER PRIMARY KEY, company_id INTEGER, happened_on TEXT, action TEXT, note TEXT);
        INSERT INTO companies VALUES (1, 'Orchardly', 'orchardly.example', 'Porto, Portugal', 'Small (Series A)',
            'Software for orchard growers', 'Remote in EU', 'A', 'Talking', NULL, '2026-12-30', 'Met at event',
            NULL, 'Grower angle', '2026-12-21T10:00:00', NULL);
        INSERT INTO signals VALUES (1, 1, 'funding', '$8M Series A (Dec 2026)', '', 'https://news.example/x', '', 'import');
        INSERT INTO founders VALUES (1, 1, 'Ines Duarte', 'CEO', 'https://www.linkedin.com/in/pasted');
        INSERT INTO activities VALUES (1, 1, '2026-12-20', 'Commented on post', NULL);
    """)
    old.commit(); old.close()

    conn = db.connect(path)  # migrates automatically
    assert (tmp_path / "pipeline-backup-before-my-gtm.db").exists()
    c = dict(conn.execute("SELECT * FROM companies").fetchone())
    assert c["country"] == "Portugal" and c["headcount"] == "11-50"  # was "Small (Series A)"
    assert "Grower angle" in c["research_notes"] and "Met at event" in c["research_notes"]
    facts = {f["field"]: f for f in db.facts_for(conn, c["id"])}
    assert facts["headcount"]["confidence"] == "low"                    # guessed range
    assert facts["headcount_as_found"]["value"] == "Small (Series A)"   # original text kept
    assert "Remote in EU" in c["research_notes"]
    p = dict(conn.execute("SELECT * FROM people").fetchone())
    assert p["name"] == "Ines Duarte" and p["status"] == "In conversation"
    assert p["linkedin_url"] == "https://www.linkedin.com/in/pasted"  # pasted URL kept
    assert p["next_follow_up"] == "2026-12-30" and p["date_added"] == "2026-12-21"
    h = conn.execute("SELECT action FROM history WHERE person_id = ?", (p["id"],)).fetchone()
    assert h["action"] == "Commented on post"
    # Connecting again does not migrate twice.
    conn.close()
    assert db.connect(path).execute("SELECT COUNT(*) FROM people").fetchone()[0] == 1


def test_update_columns_drops_review_and_adds_skip_reason(tmp_path):
    path = tmp_path / "t.db"
    conn = db.connect(path)
    conn.execute("ALTER TABLE people DROP COLUMN skip_reason")      # pretend: the Step 1 layout
    conn.execute("ALTER TABLE people ADD COLUMN review TEXT DEFAULT 'pending'")
    cid = db.upsert_company(conn, "Acme", profile_id="example")
    conn.execute("INSERT INTO people (company_id, name, review) VALUES (?, 'Old Skip', 'skipped')", (cid,))
    conn.commit(); conn.close()

    conn = db.connect(path)                                          # upgrades on connect
    cols = [r[1] for r in conn.execute("PRAGMA table_info(people)")]
    assert "review" not in cols and "skip_reason" in cols
    assert conn.execute("SELECT status FROM people WHERE name = 'Old Skip'").fetchone()[0] == "Skip"
