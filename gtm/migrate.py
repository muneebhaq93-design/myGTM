"""One-time upgrade from the old job-hunt database to the My GTM layout.

db.connect() calls this automatically when it sees the old tables.
Before changing anything it saves a full copy to data/pipeline-backup-before-my-gtm.db.

Old -> new
  companies (with stage, priority...)  -> companies (type, country, headcount, funding...)
  founders                             -> people (approved, status from the old stage)
  signals                              -> signals (same)
  activities                           -> history of the company's first person
  priority, city and "remote fit"      -> dropped / kept in research_notes (still in the backup)
"""
import sqlite3
from pathlib import Path

BACKUP_NAME = "pipeline-backup-before-my-gtm.db"
TYPES_BACKUP_NAME = "pipeline-backup-before-profile-types.db"
PROFILES_BACKUP_NAME = "pipeline-backup-before-profiles.db"


def needs_migration(conn) -> bool:
    """The old layout had a 'stage' column on companies."""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(companies)")]
    return "stage" in cols


def update_columns(conn, path=None) -> None:
    """Small changes to the people table made after the first version. Safe to run every time.
    - adds skip_reason (why someone is "Not a fit")
    - removes the old review column (the Review step was dropped); skipped ones become Skip
    - old built-in type names -> profile type keys; old signal kind agency_news -> new_service"""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(people)")]
    if "skip_reason" not in cols:
        conn.execute("ALTER TABLE people ADD COLUMN skip_reason TEXT")
    if "review" in cols:
        conn.execute("UPDATE people SET status = 'Skip' WHERE review = 'skipped'")
        conn.execute("ALTER TABLE people DROP COLUMN review")
    # Types now come from the ICP profile, where a person has the same key as their company.
    # Save a full copy first, the first time there is anything to rename.
    old = conn.execute("SELECT COUNT(*) FROM people WHERE person_type IN ('agency_owner', 'saas_founder')"
                       ).fetchone()[0]
    if old and path and str(path) != ":memory:":
        backup = Path(path).with_name(TYPES_BACKUP_NAME)
        if not backup.exists():
            dest = sqlite3.connect(backup)
            conn.backup(dest)
            dest.close()
            print(f"My GTM: saved a backup to {backup} before renaming person types")
    conn.execute("UPDATE people SET person_type = 'agency' WHERE person_type = 'agency_owner'")
    conn.execute("UPDATE people SET person_type = 'saas' WHERE person_type = 'saas_founder'")
    conn.execute("UPDATE signals SET kind = 'new_service' WHERE kind = 'agency_news'")
    # Domains, so the same company is never added twice.
    from . import clean
    if "domain" not in [r[1] for r in conn.execute("PRAGMA table_info(companies)")]:
        conn.execute("ALTER TABLE companies ADD COLUMN domain TEXT")
        for row in conn.execute("SELECT id, website FROM companies").fetchall():
            conn.execute("UPDATE companies SET domain = ? WHERE id = ?", (clean.domain(row[1]), row[0]))
    conn.execute("CREATE INDEX IF NOT EXISTS companies_domain ON companies(domain)")
    if "boards_checked_on" not in [r[1] for r in conn.execute("PRAGMA table_info(companies)")]:
        conn.execute("ALTER TABLE companies ADD COLUMN boards_checked_on TEXT")
    if "researched_on" not in [r[1] for r in conn.execute("PRAGMA table_info(people)")]:
        conn.execute("ALTER TABLE people ADD COLUMN researched_on TEXT")
    if "kind" not in [r[1] for r in conn.execute("PRAGMA table_info(runs)")]:
        conn.execute("ALTER TABLE runs ADD COLUMN kind TEXT DEFAULT 'find'")   # a run log made before kinds
    if "request_sent_at" not in [r[1] for r in conn.execute("PRAGMA table_info(people)")]:
        conn.execute("ALTER TABLE people ADD COLUMN request_sent_at TEXT")   # times are never guessed
    if "site_checked_on" not in [r[1] for r in conn.execute("PRAGMA table_info(companies)")]:
        conn.execute("ALTER TABLE companies ADD COLUMN site_checked_on TEXT")
    conn.commit()
    add_profile_ids(conn, path)


def _backup(conn, path, name: str) -> None:
    """A full copy next to the database, the first time only (never for a test's in-memory one)."""
    if path and str(path) != ":memory:":
        backup = Path(path).with_name(name)
        if not backup.exists():
            dest = sqlite3.connect(backup)
            conn.backup(dest)
            dest.close()
            print(f"My GTM: saved a backup to {backup}")


def add_profile_ids(conn, path=None, profile_id: str | None = None) -> None:
    """Separate workspaces per profile: give companies, people, signals and looked_at a
    profile_id. Everything already saved goes to the ACTIVE profile (so nothing changes on
    screen); splitting it into several profiles is a separate, later step.

    SQLite cannot change a UNIQUE rule in place, so the companies table is rebuilt: a new
    table with the new rules, every row copied, the old one dropped, the new one renamed.
    The other tables point at companies by name, so they keep working."""
    from . import db, profiles
    company_cols = [r[1] for r in conn.execute("PRAGMA table_info(companies)")]
    if "profile_id" not in company_cols:
        _backup(conn, path, PROFILES_BACKUP_NAME)
        pid = profile_id or profiles.active_id()
        conn.commit()
        conn.execute("PRAGMA foreign_keys = OFF")   # so dropping the old table removes nobody
        new_table = db.COMPANIES_TABLE.replace("CREATE TABLE IF NOT EXISTS companies (",
                                               "CREATE TABLE companies_new (")
        conn.execute(new_table)
        conn.execute(f"INSERT INTO companies_new (profile_id, {', '.join(company_cols)}) "
                     f"SELECT ?, {', '.join(company_cols)} FROM companies", (pid,))
        conn.execute("DROP TABLE companies")
        conn.execute("ALTER TABLE companies_new RENAME TO companies")
        for table in ("people", "signals"):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN profile_id TEXT NOT NULL DEFAULT ''")
            conn.execute(f"UPDATE {table} SET profile_id = (SELECT profile_id FROM companies c "
                         f"WHERE c.id = {table}.company_id)")
        # looked_at: a short memory of companies that did not fit; now one per profile.
        conn.execute("ALTER TABLE looked_at RENAME TO looked_at_old")
        conn.execute(db.LOOKED_AT_TABLE)
        conn.execute("INSERT OR IGNORE INTO looked_at (profile_id, key, name, reason, checked_on) "
                     "SELECT ?, key, name, reason, checked_on FROM looked_at_old", (pid,))
        conn.execute("DROP TABLE looked_at_old")
        conn.commit()
        conn.execute("PRAGMA foreign_keys = ON")
        print(f"My GTM: every company, person and signal now belongs to the profile '{pid}'")
    for sql in ("CREATE INDEX IF NOT EXISTS companies_profile ON companies(profile_id)",
                "CREATE INDEX IF NOT EXISTS people_profile ON people(profile_id)",
                "CREATE INDEX IF NOT EXISTS signals_profile ON signals(profile_id)"):
        conn.execute(sql)
    conn.commit()


def run(conn, path) -> None:
    from . import db, importer  # imported here to avoid a circular import

    # 1. Backup (skipped for in-memory test databases).
    if str(path) != ":memory:":
        backup = Path(path).with_name(BACKUP_NAME)
        dest = sqlite3.connect(backup)
        conn.backup(dest)
        dest.close()
        print(f"My GTM: saved a backup of your old data to {backup}")

    # 2. Read everything from the old tables.
    rows = lambda sql: [dict(r) for r in conn.execute(sql)]
    old_companies = rows("SELECT * FROM companies ORDER BY id")
    old_signals = rows("SELECT * FROM signals ORDER BY id")
    old_founders = rows("SELECT * FROM founders ORDER BY id")
    old_activities = rows("SELECT * FROM activities ORDER BY id")

    from . import profiles
    pid = profiles.active_id()   # the old data goes to the active profile

    # 3. Remove the old tables and create the new ones.
    conn.executescript("""
        DROP TABLE IF EXISTS activities; DROP TABLE IF EXISTS founders;
        DROP TABLE IF EXISTS signals;    DROP TABLE IF EXISTS companies;
    """)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(db.SCHEMA)

    # 4. Copy the data across.
    for c in old_companies:
        sigs = [s for s in old_signals if s["company_id"] == c["id"]]
        first = sigs[0] if sigs else {}
        remote = c.get("remote_fit") or ""
        new_id = importer.save_company(conn, profile_id=pid, rec={
            "name": c["name"], "website": c["website"], "hq": c["hq"],
            "team_size": c["team_size"], "what_they_do": c["what_they_do"],
            "signal": first.get("title"), "source": first.get("url"),
            "signal_date": first.get("signal_date"),
            "engagement_angles": c["engagement_angles"], "notes": c["notes"], "brief": c["brief"],
            "remote_fit": "" if remote.lower().startswith("unknown") else remote,
            "date_found": (c["created_at"] or "")[:10] or None,
        })
        for s in sigs[1:]:
            db.add_signal(conn, new_id, s["kind"], s["title"], s["detail"] or "", s["url"] or "",
                          s["signal_date"] or "", s["source"] or "")

        person_ids = []
        for f in (f for f in old_founders if f["company_id"] == c["id"]):
            person_ids.append(importer.save_person(
                conn, new_id, f["name"], f["role"] or "", source=first.get("url") or "",
                linkedin_url=f["linkedin_url"] or "", stage=c["stage"],
                next_follow_up=c["next_step_due"] or "",
                date_added=(c["created_at"] or "")[:10]))

        # Old history was per company; attach it to the company's first person.
        for a in (a for a in old_activities if a["company_id"] == c["id"]):
            if person_ids:
                db.log_history(conn, person_ids[0], a["action"], a["note"] or "", on=a["happened_on"])
    conn.commit()
    print(f"My GTM: moved {len(old_companies)} companies and {len(old_founders)} founders to the new layout")
