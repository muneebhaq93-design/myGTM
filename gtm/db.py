"""SQLite storage. One file, no server, free."""
import sqlite3
from datetime import date, datetime
from pathlib import Path

from .config import ROOT

DB_PATH = ROOT / "data" / "pipeline.db"

STAGES = [
    "Not started",
    "Following",
    "Engaging",
    "Connected",
    "Talking",
    "Role discussed",
    "Parked",
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    website TEXT, hq TEXT, team_size TEXT, what_they_do TEXT,
    remote_fit TEXT, priority TEXT DEFAULT 'C',
    stage TEXT DEFAULT 'Not started',
    last_action TEXT, next_step_due TEXT, notes TEXT,
    brief TEXT, engagement_angles TEXT,
    created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,          -- 'hiring' | 'funding'
    title TEXT NOT NULL,
    detail TEXT, url TEXT, signal_date TEXT, source TEXT,
    UNIQUE(company_id, kind, title, url)
);
CREATE TABLE IF NOT EXISTS founders (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    name TEXT NOT NULL, role TEXT,
    linkedin_url TEXT,           -- pasted by you; never scraped
    UNIQUE(company_id, name)
);
CREATE TABLE IF NOT EXISTS activities (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    happened_on TEXT NOT NULL, action TEXT NOT NULL, note TEXT
);
"""


def connect(path: Path | str = DB_PATH) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def upsert_company(conn, name: str, **fields) -> int:
    """Create the company if new; fill in only fields that are currently empty."""
    name = name.strip()
    row = conn.execute("SELECT * FROM companies WHERE name = ?", (name,)).fetchone()
    fields = {k: v for k, v in fields.items() if v not in (None, "")}
    if row is None:
        cols = ["name", "created_at", "updated_at", *fields]
        vals = [name, _now(), _now(), *fields.values()]
        cur = conn.execute(
            f"INSERT INTO companies ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals
        )
        conn.commit()
        return cur.lastrowid
    empty = {k: v for k, v in fields.items() if not row[k]}
    if empty:
        sets = ", ".join(f"{k} = ?" for k in empty)
        conn.execute(f"UPDATE companies SET {sets}, updated_at = ? WHERE id = ?",
                     [*empty.values(), _now(), row["id"]])
        conn.commit()
    return row["id"]


def update_company(conn, company_id: int, **fields) -> None:
    if not fields:
        return
    sets = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(f"UPDATE companies SET {sets}, updated_at = ? WHERE id = ?",
                 [*fields.values(), _now(), company_id])
    conn.commit()


def add_signal(conn, company_id: int, kind: str, title: str, detail: str = "",
               url: str = "", signal_date: str = "", source: str = "") -> bool:
    cur = conn.execute(
        "INSERT OR IGNORE INTO signals (company_id, kind, title, detail, url, signal_date, source) "
        "VALUES (?,?,?,?,?,?,?)",
        (company_id, kind, title, detail, url, signal_date, source),
    )
    conn.commit()
    return cur.rowcount > 0


def add_founder(conn, company_id: int, name: str, role: str = "", linkedin_url: str = "") -> None:
    conn.execute(
        "INSERT OR IGNORE INTO founders (company_id, name, role, linkedin_url) VALUES (?,?,?,?)",
        (company_id, name.strip(), role.strip(), linkedin_url.strip()),
    )
    conn.commit()


def log_activity(conn, company_id: int, action: str, note: str = "", on: str | None = None) -> None:
    on = on or date.today().isoformat()
    conn.execute("INSERT INTO activities (company_id, happened_on, action, note) VALUES (?,?,?,?)",
                 (company_id, on, action, note))
    conn.execute("UPDATE companies SET last_action = ?, updated_at = ? WHERE id = ?",
                 (f"{on}: {action}", _now(), company_id))
    conn.commit()
