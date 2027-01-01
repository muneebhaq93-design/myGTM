"""The lists and numbers the pages show. Kept out of the pages so they can be tested.

Every function returns plain dicts, with the person's company name, country and
type joined in, so a page can show a row without asking the database again.

Every list is for ONE profile (profile_id): a profile only ever sees its own workspace.
"""
from datetime import date

# One person row with the company columns pages need. Used by every query below.
_PERSON_SQL = """
    SELECT p.*, c.name AS company, c.country, c.company_type, c.score, c.website AS company_website
    FROM people p JOIN companies c ON c.id = p.company_id
"""


def _today(today: str | None) -> str:
    return today or date.today().isoformat()


def _rows(conn, profile_id: str, where: str, params=(), order: str = "c.score DESC, p.id") -> list[dict]:
    sql = f"{_PERSON_SQL} WHERE p.profile_id = ? AND {where} ORDER BY {order}"
    return [dict(r) for r in conn.execute(sql, (profile_id, *params))]


def todays_people(conn, profile_id: str, today: str | None = None) -> list[dict]:
    """People who joined the list today, minus anyone marked Not a fit."""
    return _rows(conn, profile_id, "p.date_added = ? AND p.status != 'Skip'", (_today(today),))


def follow_ups_due(conn, profile_id: str, today: str | None = None) -> list[dict]:
    """Anyone whose follow-up date is today or earlier (not skipped), oldest first."""
    return _rows(conn, profile_id, "p.status != 'Skip' "
                                   "AND p.next_follow_up IS NOT NULL AND p.next_follow_up <= ?",
                 (_today(today),), order="p.next_follow_up, p.id")


def earlier_not_sent(conn, profile_id: str, today: str | None = None) -> list[dict]:
    """People from earlier days you have not sent a request to yet, newest day first.
    So nobody drops off the radar if you did not finish a day's list.
    Anyone you changed TODAY (request sent, status, follow-up) stays in the list until
    tomorrow, so a row never vanishes while you are working on it and you can undo."""
    t = _today(today)
    changed_today = "EXISTS (SELECT 1 FROM history h WHERE h.person_id = p.id AND h.happened_on = ?)"
    return _rows(conn, profile_id, "p.date_added < ? AND p.status != 'Skip' "
                       f"AND ((p.request_sent = 0 AND p.status = 'To connect') OR {changed_today})",
                 (t, t), order="p.date_added DESC, c.score DESC, p.id")


def today_stats(conn, profile_id: str, today: str | None = None) -> dict:
    """The numbers for the stat cards on the Today page (this profile only)."""
    one = lambda where, *params: conn.execute(f"SELECT COUNT(*) FROM people WHERE profile_id = ? AND {where}",
                                              (profile_id, *params)).fetchone()[0]
    t = _today(today)
    return {
        "added_today": one("date_added = ? AND status != 'Skip'", t),
        "total": one("status != 'Skip'"),
        "requests_sent": one("request_sent = 1"),
        "waiting": one("status = 'Request sent'"),
        "in_conversation": one("status = 'In conversation'"),
    }


def low_signals_by_company(conn, profile_id: str) -> dict[int, list[dict]]:
    """Low-confidence signals, grouped by company id, so cards can show them with the reason."""
    groups: dict[int, list[dict]] = {}
    for r in conn.execute("SELECT * FROM signals WHERE profile_id = ? AND confidence = 'low' ORDER BY id",
                          (profile_id,)):
        groups.setdefault(r["company_id"], []).append(dict(r))
    return groups


def all_people(conn, profile_id: str) -> list[dict]:
    """Everyone in this profile, newest first (People page). Filtering happens on the page."""
    return _rows(conn, profile_id, "1 = 1", order="COALESCE(p.date_added, '') DESC, p.id DESC")


def history(conn, person_id: int) -> list[dict]:
    """A person's history, newest first."""
    return [dict(r) for r in conn.execute(
        "SELECT * FROM history WHERE person_id = ? ORDER BY happened_on DESC, id DESC", (person_id,))]


def company_signals(conn, company_id: int) -> list[dict]:
    """A company's signals, newest first."""
    return [dict(r) for r in conn.execute(
        "SELECT * FROM signals WHERE company_id = ? ORDER BY COALESCE(signal_date, '') DESC, id DESC",
        (company_id,))]


def all_companies(conn, profile_id: str) -> list[dict]:
    """Every company in this profile with how many people and signals it has, and its top
    signal as one line. Best score first, then newest found."""
    from .db import top_signal, why_now_text   # small helpers that live in db.py
    companies = [dict(r) for r in conn.execute(
        "SELECT c.*, "
        "(SELECT COUNT(*) FROM people p WHERE p.company_id = c.id AND p.status != 'Skip') AS people_count, "
        "(SELECT COUNT(*) FROM signals s WHERE s.company_id = c.id) AS signal_count "
        "FROM companies c WHERE c.profile_id = ? "
        "ORDER BY COALESCE(c.score, -1) DESC, COALESCE(c.date_found, '') DESC, c.name", (profile_id,))]
    for c in companies:
        sigs = conn.execute("SELECT * FROM signals WHERE company_id = ?", (c["id"],)).fetchall()
        c["top_signal"] = why_now_text(top_signal(sigs))
    return companies


def company_people(conn, company_id: int) -> list[dict]:
    """The people at one company (skipped ones last). A company belongs to one profile."""
    return [dict(r) for r in conn.execute(f"{_PERSON_SQL} WHERE p.company_id = ? ORDER BY p.status = 'Skip', p.id",
                                          (company_id,))]


def wrong_group(conn, profile_id: str, limit: int = 50) -> list[dict]:
    """The short "Skipped: wrong group" list: companies the engine found for this profile but
    did not add because they clearly belong to another group, newest first, with the reason."""
    # One line per company: it is remembered under its website AND its name (engine.remember_not_fit).
    return [dict(r) for r in conn.execute(
        "SELECT name, MAX(reason) AS reason, MAX(checked_on) AS checked_on FROM looked_at "
        "WHERE profile_id = ? AND kind = 'wrong_group' GROUP BY lower(name) "
        "ORDER BY checked_on DESC, name LIMIT ?", (profile_id, limit))]


# ---- The Sources page: what each source has produced for a profile ---------------------------

# Source links that show which finder found a company saved before "found_by" facts existed.
_OLD_SOURCE_LINKS = {"clay_partners": "%clay.com/en/experts%", "sec_form_d": "%sec.gov%", "yc": "%ycombinator.com/companies%",
                     "hn_hiring": "%news.ycombinator.com%", "funding_rss": None, "hubspot_partners": "%ecosystem.hubspot.com%"}


def source_counts(conn, profile_id: str, sources: dict[str, str]) -> dict[str, dict]:
    """{source key: {"companies": n, "people": n}} for this profile: companies the source found
    (a "found_by" fact, a directory listing, a signal from it, or an old source link) that fit
    (score above 0), and the decision makers saved at them (not counting Not a fit).
    `sources` maps each key to its label (e.g. "Smartlead certified partners")."""
    out = {}
    for key, label in sources.items():
        link = _OLD_SOURCE_LINKS.get(key)
        ids = {r[0] for r in conn.execute(
            "SELECT DISTINCT c.id FROM companies c WHERE c.profile_id = ? AND COALESCE(c.score, 0) > 0 AND ("
            "EXISTS (SELECT 1 FROM facts f WHERE f.company_id = c.id AND f.field IN ('found_by', 'listed_in') AND f.value = ?) "
            "OR EXISTS (SELECT 1 FROM signals s WHERE s.company_id = c.id AND s.source = ?) "
            "OR (? IS NOT NULL AND EXISTS (SELECT 1 FROM facts f WHERE f.company_id = c.id AND f.source_url LIKE ?)))",
            (profile_id, label, key, link, link or ""))}
        people = conn.execute(f"SELECT COUNT(*) FROM people WHERE status != 'Skip' AND company_id IN ({','.join('?' * len(ids)) or 'NULL'})",
                              list(ids)).fetchone()[0]
        out[key] = {"companies": len(ids), "people": people}
    return out


# ---- The run log (engine runs: where the credits went) ---------------------------------------

def last_run(conn, profile_id: str) -> dict | None:
    """This profile's latest engine run with its steps (one per company looked at), or None."""
    run = conn.execute("SELECT * FROM runs WHERE profile_id = ? AND kind = 'find' ORDER BY id DESC LIMIT 1",
                       (profile_id,)).fetchone()
    if not run:
        return None
    steps = [dict(r) for r in conn.execute("SELECT * FROM run_steps WHERE run_id = ? ORDER BY id", (run["id"],))]
    spent = {}
    for s in steps:
        for part in (s["spent_on"] or "").split("; "):
            if "credit" in part:
                what, rest = part.split(": ", 1)
                spent[what] = spent.get(what, 0) + int(rest.split(" ")[0])
    return {**dict(run), "steps": steps, "credits_by_kind": spent,
            "free_rejections": sum(1 for s in steps if s["outcome"] == "rejected before spending")}


# ---- The "All profiles" page: read-only, across every workspace -----------------------------

# The numbers per profile, in the order the page shows them: label -> how it is counted.
OVERVIEW_NUMBERS = {
    "People": "status != 'Skip' AND date_added IS NOT NULL",      # on your list (not queued, not Not a fit)
    "To connect": "status = 'To connect' AND date_added IS NOT NULL",
    "Request sent": "status != 'Skip' AND request_sent = 1",
    "Connected": "status = 'Connected'",
    "In conversation": "status = 'In conversation'",
}


def profile_numbers(conn, profile_ids: list[str]) -> dict[str, dict[str, int]]:
    """{number label: {profile id: count, ..., "total": count}} for the given profiles. The
    total is the sum of the profiles shown (so it always adds up on the page)."""
    out = {}
    for label, where in OVERVIEW_NUMBERS.items():
        counts = dict(conn.execute(f"SELECT profile_id, COUNT(*) FROM people WHERE {where} GROUP BY profile_id"
                                   ).fetchall())
        row = {pid: counts.get(pid, 0) for pid in profile_ids}
        row["total"] = sum(row.values())
        out[label] = row
    return out


def follow_ups_due_everywhere(conn, today: str | None = None) -> list[dict]:
    """Follow-ups due today (or overdue) in EVERY profile, oldest first, each with its profile_id."""
    return [dict(r) for r in conn.execute(
        f"{_PERSON_SQL} WHERE p.status != 'Skip' AND p.next_follow_up IS NOT NULL AND p.next_follow_up <= ? "
        "ORDER BY p.next_follow_up, p.profile_id, p.id", (_today(today),))]
