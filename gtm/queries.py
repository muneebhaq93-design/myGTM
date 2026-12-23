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
    """Approved people who joined the list today (the daily 20)."""
    return _rows(conn, "p.review = 'approved' AND p.date_added = ?", (_today(today),))


def follow_ups_due(conn, today: str | None = None) -> list[dict]:
    """Anyone whose follow-up date is today or earlier (not skipped), oldest first."""
    return _rows(conn, "p.review = 'approved' AND p.status != 'Skip' "
                       "AND p.next_follow_up IS NOT NULL AND p.next_follow_up <= ?",
                 (_today(today),), order="p.next_follow_up, p.id")


def earlier_not_sent(conn, today: str | None = None) -> list[dict]:
    """People from earlier days you have not sent a request to yet, newest day first.
    So nobody drops off the radar if you did not finish a day's list.
    Anyone you changed TODAY (request sent, status, follow-up) stays in the list until
    tomorrow, so a row never vanishes while you are working on it and you can undo."""
    t = _today(today)
    changed_today = "EXISTS (SELECT 1 FROM history h WHERE h.person_id = p.id AND h.happened_on = ?)"
    return _rows(conn, "p.review = 'approved' AND p.date_added < ? "
                       f"AND ((p.request_sent = 0 AND p.status = 'To connect') OR {changed_today})",
                 (t, t), order="p.date_added DESC, c.score DESC, p.id")


def today_stats(conn, today: str | None = None) -> dict:
    """The numbers for the stat cards on the Today page."""
    one = lambda sql, *params: conn.execute(sql, params).fetchone()[0]
    t = _today(today)
    return {
        "added_today": one("SELECT COUNT(*) FROM people WHERE review = 'approved' AND date_added = ?", t),
        "total": one("SELECT COUNT(*) FROM people WHERE review = 'approved'"),
        "requests_sent": one("SELECT COUNT(*) FROM people WHERE request_sent = 1"),
        "waiting": one("SELECT COUNT(*) FROM people WHERE status = 'Request sent'"),
        "in_conversation": one("SELECT COUNT(*) FROM people WHERE status = 'In conversation'"),
    }
