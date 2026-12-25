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
    if "site_checked_on" not in [r[1] for r in conn.execute("PRAGMA table_info(companies)")]:
        conn.execute("ALTER TABLE companies ADD COLUMN site_checked_on TEXT")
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
        new_id = importer.save_company(conn, {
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
