"""The lists and numbers the pages show. Kept out of the pages so they can be tested.

Every function returns plain dicts, with the person's company name, country and
type joined in, so a page can show a row without asking the database again.
"""
from datetime import date

# One person row with the company columns pages need. Used by every query below.
_PERSON_SQL = """
    SELECT p.*, c.name AS company, c.country, c.company_type, c.score
    FROM people p JOIN companies c ON c.id = p.company_id
"""


def _today(today: str | None) -> str:
    return today or date.today().isoformat()


def _rows(conn, where: str, params=(), order: str = "c.score DESC, p.id") -> list[dict]:
    sql = f"{_PERSON_SQL} WHERE {where} ORDER BY {order}"
    return [dict(r) for r in conn.execute(sql, params)]


def todays_people(conn, today: str | None = None) -> list[dict]:
    """People who joined the list today (the daily 20), minus anyone marked Not a fit."""
    return _rows(conn, "p.date_added = ? AND p.status != 'Skip'", (_today(today),))


def follow_ups_due(conn, today: str | None = None) -> list[dict]:
    """Anyone whose follow-up date is today or earlier (not skipped), oldest first."""
    return _rows(conn, "p.status != 'Skip' "
                       "AND p.next_follow_up IS NOT NULL AND p.next_follow_up <= ?",
                 (_today(today),), order="p.next_follow_up, p.id")


def earlier_not_sent(conn, today: str | None = None) -> list[dict]:
    """People from earlier days you have not sent a request to yet, newest day first.
    So nobody drops off the radar if you did not finish a day's list.
    Anyone you changed TODAY (request sent, status, follow-up) stays in the list until
    tomorrow, so a row never vanishes while you are working on it and you can undo."""
    t = _today(today)
    changed_today = "EXISTS (SELECT 1 FROM history h WHERE h.person_id = p.id AND h.happened_on = ?)"
    return _rows(conn, "p.date_added < ? AND p.status != 'Skip' "
                       f"AND ((p.request_sent = 0 AND p.status = 'To connect') OR {changed_today})",
                 (t, t), order="p.date_added DESC, c.score DESC, p.id")


def today_stats(conn, today: str | None = None) -> dict:
    """The numbers for the stat cards on the Today page."""
    one = lambda sql, *params: conn.execute(sql, params).fetchone()[0]
    t = _today(today)
    return {
        "added_today": one("SELECT COUNT(*) FROM people WHERE date_added = ? AND status != 'Skip'", t),
        "total": one("SELECT COUNT(*) FROM people WHERE status != 'Skip'"),
        "requests_sent": one("SELECT COUNT(*) FROM people WHERE request_sent = 1"),
        "waiting": one("SELECT COUNT(*) FROM people WHERE status = 'Request sent'"),
        "in_conversation": one("SELECT COUNT(*) FROM people WHERE status = 'In conversation'"),
    }


def low_signals_by_company(conn) -> dict[int, list[dict]]:
    """Low-confidence signals, grouped by company id, so cards can show them with the reason."""
    groups: dict[int, list[dict]] = {}
    for r in conn.execute("SELECT * FROM signals WHERE confidence = 'low' ORDER BY id"):
        groups.setdefault(r["company_id"], []).append(dict(r))
    return groups


def all_people(conn) -> list[dict]:
    """Everyone, newest first (People page). Filtering happens on the page."""
    return _rows(conn, "1 = 1", order="COALESCE(p.date_added, '') DESC, p.id DESC")


def history(conn, person_id: int) -> list[dict]:
    """A person's history, newest first."""
    return [dict(r) for r in conn.execute(
        "SELECT * FROM history WHERE person_id = ? ORDER BY happened_on DESC, id DESC", (person_id,))]


def company_signals(conn, company_id: int) -> list[dict]:
    """A company's signals, newest first."""
    return [dict(r) for r in conn.execute(
        "SELECT * FROM signals WHERE company_id = ? ORDER BY COALESCE(signal_date, '') DESC, id DESC",
        (company_id,))]


def all_companies(conn) -> list[dict]:
    """Every company with how many people and signals it has, and its top signal as one line.
    Best score first, then newest found."""
    from .db import top_signal, why_now_text   # small helpers that live in db.py
    companies = [dict(r) for r in conn.execute(
        "SELECT c.*, "
        "(SELECT COUNT(*) FROM people p WHERE p.company_id = c.id AND p.status != 'Skip') AS people_count, "
        "(SELECT COUNT(*) FROM signals s WHERE s.company_id = c.id) AS signal_count "
        "FROM companies c ORDER BY COALESCE(c.score, -1) DESC, COALESCE(c.date_found, '') DESC, c.name")]
    for c in companies:
        sigs = conn.execute("SELECT * FROM signals WHERE company_id = ?", (c["id"],)).fetchall()
        c["top_signal"] = why_now_text(top_signal(sigs))
    return companies


def company_people(conn, company_id: int) -> list[dict]:
    """The people at one company (skipped ones last)."""
    return _rows(conn, "p.company_id = ?", (company_id,), order="p.status = 'Skip', p.id")
