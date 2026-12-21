from gtm import cli, db
from gtm.scoring import score


def test_import_and_score(tmp_path, monkeypatch):
    path = tmp_path / "t.db"
    monkeypatch.setattr(db, "DB_PATH", path)
    real_connect = db.connect
    monkeypatch.setattr(db, "connect", lambda p=path: real_connect(p))
    cli.main(["import-csv", "data/seed_companies.csv"])
    conn = real_connect(path)
    names = [r["name"] for r in conn.execute("SELECT name FROM companies")]
    assert "Lumenfold" in names and len(names) == 9
    f = conn.execute("SELECT f.name FROM founders f JOIN companies c ON c.id=f.company_id "
                     "WHERE c.name='Quietdesk (YC)' ORDER BY f.name").fetchall()
    assert [r["name"] for r in f] == ["Mira Lang", "Theo Lang"]
    c = dict(conn.execute("SELECT * FROM companies WHERE name='Lumenfold'").fetchone())
    sigs = [dict(r) for r in conn.execute("SELECT * FROM signals WHERE company_id=?", (c["id"],))]
    s = score(c, sigs, {"size_sweet_spot": [20, 30], "size_max": 100})
    assert 0 < s <= 100


def test_split_founders_keeps_semicolons_inside_brackets():
    text = "Omar Haddad (co-founder; ex-COO Acme Media); Lucy Tran (co-founder, product/tech)"
    assert cli.split_founders(text) == [
        ("Omar Haddad", "co-founder; ex-COO Acme Media"),
        ("Lucy Tran", "co-founder, product/tech"),
    ]
    assert cli.split_founders("Mira Lang and Theo Lang (founders)") == [
        ("Mira Lang", "founders"), ("Theo Lang", "founders")]
