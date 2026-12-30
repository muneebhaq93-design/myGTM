"""Turn one company record (a CSV row, or a row from the old database) into
companies + people + signals + facts. Used by `python -m gtm import-csv` and by migrate.py."""
import re
from datetime import date

from . import db, profiles
from .clean import country_from_hq, normalize_headcount

# Old job-hunt stages -> new person statuses.
STAGE_TO_STATUS = {
    "Not started": "To connect",
    "Following": "To connect",
    "Engaging": "Engaging",
    "Connected": "Connected",
    "Talking": "In conversation",
    "Role discussed": "In conversation",
    "Parked": "Skip",
}


def split_founders(text: str) -> list[tuple[str, str]]:
    """Turn "Jane Doe (CEO; ex-Google); John Roe (CTO)" into [(name, role), ...].

    People are separated by ";" or " and ". A ";" inside brackets belongs to the role,
    so we only split on a ";" that is NOT followed by a ")" before the next "(".
    (This fixes the old bug that split "Omar Haddad (co-founder; ex-COO ...)" in two.)
    """
    people = []
    for part in re.split(r";(?![^()]*\))", text or ""):
        m = re.match(r"\s*(.+?)\s*\((.+)\)\s*$", part)  # "Name (role)"
        names, role = (m.group(1), m.group(2).strip()) if m else (part.strip(), "")
        for person in re.split(r"\s+and\s+", names):
            if person.strip():
                people.append((person.strip(), role))
    return people


def guess_company_type(what_they_do: str) -> str:
    """Our own guess (so it is stored as low confidence), using the active ICP profile's
    company type keywords. See profiles.guess_company_type."""
    return profiles.guess_company_type(profiles.active(), what_they_do)


def save_company(conn, rec: dict, profile_id: str) -> int:
    """Save a company into one profile's workspace, from a dict with keys like the seed CSV:
    name, website, hq, team_size, what_they_do, signal, source, engagement_angles,
    remote_fit, notes, brief, company_type. Returns the company id."""
    source = rec.get("source") or ""
    signal = (rec.get("signal") or "").strip()
    is_hiring = bool(re.search(r"hiring", signal, re.I))
    company_type = rec.get("company_type") or guess_company_type(rec.get("what_they_do"))
    size_text = (rec.get("team_size") or "").strip()
    headcount, size_guessed = normalize_headcount(size_text)

    # Keep your own research text in one notes field (nothing is thrown away).
    remote = rec.get("remote_fit") or ""
    notes = [rec.get("engagement_angles"), rec.get("notes"), rec.get("brief"),
             f"Remote fit (from the job-hunt version): {remote}" if remote else None]

    cid = db.upsert_company(
        conn, rec["name"], profile_id=profile_id,
        website=rec.get("website"),
        company_type=company_type,
        country=country_from_hq(rec.get("hq")),
        headcount=headcount,
        funding_status="funded" if signal and not is_hiring else "unknown",
        last_funding=signal if signal and not is_hiring else None,
        what_they_do=rec.get("what_they_do"),
        research_notes="\n\n".join(n.strip() for n in notes if n and n.strip()),
        date_found=rec.get("date_found"),
    )

    # Facts behind the row, each with its source and confidence.
    db.add_fact(conn, cid, "company_type", company_type, source, inferred=not rec.get("company_type"))
    db.add_fact(conn, cid, "country", country_from_hq(rec.get("hq")), source)
    # Headcount: the clean value (low confidence if we guessed it) plus the original wording.
    db.add_fact(conn, cid, "headcount", headcount, source, inferred=size_guessed)
    if size_text and size_text != headcount:
        db.add_fact(conn, cid, "headcount_as_found", size_text, source)
    if signal and not is_hiring:
        db.add_fact(conn, cid, "last_funding", signal, source)

    if signal:
        db.add_signal(conn, cid, "hiring" if is_hiring else "funding", signal,
                      url=source, signal_date=rec.get("signal_date") or "", source="import")
    return cid


def save_person(conn, company_id: int, name: str, role: str = "", source: str = "",
                linkedin_url: str = "", stage: str = "Not started", next_follow_up: str = "",
                date_added: str = "") -> int:
    """Add a person you chose yourself; they join that day's list (date_added)."""
    ctype = conn.execute("SELECT company_type FROM companies WHERE id = ?", (company_id,)).fetchone()[0]
    day = date_added or date.today().isoformat()
    pid, new = db.add_person(
        conn, company_id, name, role=role,
        person_type=ctype,   # a person's type is their company's type
        linkedin_url=linkedin_url,
        status=STAGE_TO_STATUS.get(stage or "Not started", "To connect"),
        next_follow_up=next_follow_up or None, date_added=day)
    if role:
        db.add_fact(conn, company_id, "role", role, source, person_id=pid)
    return pid
