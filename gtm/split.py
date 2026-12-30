"""Split one profile's workspace into several: every company (with its people and signals)
moves to the new profile that matches its company type. Plain rules, no AI.

    python -m gtm split-profile old.yaml --into agency=agencies.yaml --into saas=saas.yaml
    (shows the plan and changes nothing; add --yes to do it, a backup is saved first)

Which companies are "clear"? Its company type (e.g. 'agency') is one of the --into keys, AND
nothing we know about it says it is another kind of business:
  - a finder that only lists one kind found it (the YC list only has startups), or
  - its own description clearly points to another kind (match.business_type_of).
Everything else goes to the "Check these" list (profile id profiles.CHECK_THESE), where you
pick the profile by hand on the People page (move_company).

Nothing about a person changes: status, Request sent, follow-up date, Not a fit, notes,
history and ice breakers all move with them exactly as they are. Only profile_id changes
(and the company and person type, when a company is moved by hand into another type).
"""
from . import library, match, profiles


def evidence(conn, company: dict) -> list[tuple[str, str]]:
    """What we know about a company's kind of business: (kind, how we know)."""
    out = []
    kind, why = match.business_type_of(company)
    if kind:
        out.append((kind, why))
    for (source,) in conn.execute("SELECT DISTINCT source FROM signals WHERE company_id = ?", (company["id"],)):
        fits = (library.SOURCES.get(source) or {}).get("fits") or []
        if len(fits) == 1:
            out.append((fits[0], f"found in {library.SOURCES[source]['name']}, which only lists "
                                 f"{match.plural(fits[0])}"))
    return out


def plan(conn, old_id: str, into: dict[str, dict]) -> list[dict]:
    """Where each company of the old profile would go. `into` maps an old company type key to the
    new profile, e.g. {"agency": <agency profile>, "saas": <saas profile>}. Changes nothing."""
    rows = []
    for c in conn.execute("SELECT * FROM companies WHERE profile_id = ? ORDER BY name", (old_id,)).fetchall():
        c = dict(c)
        people = conn.execute("SELECT COUNT(*) FROM people WHERE company_id = ?", (c["id"],)).fetchone()[0]
        target = into.get(c["company_type"])
        reason = ""
        if target is None:
            reason = f"its type '{c['company_type'] or 'none'}' is not one of {', '.join(into)}"
        else:
            wanted = {t["business_type"] for t in target["company_types"]}
            against = [why for kind, why in evidence(conn, c) if kind not in wanted and "other" not in wanted]
            if against:
                reason = f"typed '{c['company_type']}', but {against[0]}"
        rows.append({"id": c["id"], "name": c["name"], "company_type": c["company_type"], "people": people,
                     "to": profiles.CHECK_THESE if reason else profiles.id_of(target),
                     "to_name": "Check these" if reason else target["name"], "reason": reason})
    return rows


def _move(conn, company_id: int, profile_id: str, type_key: str | None = None) -> None:
    """Move one company, its people and its signals to another profile's workspace."""
    conn.execute("UPDATE companies SET profile_id = ? WHERE id = ?", (profile_id, company_id))
    conn.execute("UPDATE people SET profile_id = ? WHERE company_id = ?", (profile_id, company_id))
    conn.execute("UPDATE signals SET profile_id = ? WHERE company_id = ?", (profile_id, company_id))
    if type_key:
        conn.execute("UPDATE companies SET company_type = ? WHERE id = ?", (type_key, company_id))
        conn.execute("UPDATE people SET person_type = ? WHERE company_id = ?", (type_key, company_id))


def run(conn, old_id: str, into: dict[str, dict]) -> list[dict]:
    """Do the plan (in one go: all or nothing). The old profile's looked_at memory (companies
    that did not fit) is copied to every new profile, so they are not looked up again at once.
    Every new profile is scored again. Returns the plan that was done."""
    from . import engine
    steps = plan(conn, old_id, into)
    taken = {p: {r[0].lower() for r in conn.execute("SELECT name FROM companies WHERE profile_id = ?", (p,))}
             for p in {s["to"] for s in steps}}
    for s in steps:   # a new profile that already has a company of that name: check it by hand
        if s["name"].lower() in taken.get(s["to"], set()) and s["to"] != profiles.CHECK_THESE:
            s.update(to=profiles.CHECK_THESE, to_name="Check these",
                     reason="the new profile already has a company with this name")
    with conn:   # one transaction: if anything fails, nothing changes
        for s in steps:
            _move(conn, s["id"], s["to"])
        for target in {profiles.id_of(t) for t in into.values()}:
            conn.execute("INSERT OR IGNORE INTO looked_at (profile_id, key, name, reason, kind, checked_on) "
                         "SELECT ?, key, name, reason, kind, checked_on FROM looked_at WHERE profile_id = ?",
                         (target, old_id))
    for target in into.values():
        engine.rescore(conn, target)
    return steps


def check_these(conn) -> list[dict]:
    """The "Check these" list: companies waiting for you to pick their profile, with their people."""
    out = []
    for c in conn.execute("SELECT * FROM companies WHERE profile_id = ? ORDER BY name", (profiles.CHECK_THESE,)):
        people = [dict(p) for p in conn.execute("SELECT name, role, status, request_sent FROM people "
                                                "WHERE company_id = ? ORDER BY id", (c["id"],))]
        out.append({**dict(c), "people": people})
    return out


def move_company(conn, company_id: int, profile: dict) -> None:
    """Your pick on the "Check these" list: the company, its people and signals join `profile`.
    It takes the profile's company type that fits it best (its first type if none fits)."""
    company = dict(conn.execute("SELECT * FROM companies WHERE id = ?", (company_id,)).fetchone())
    target = profiles.id_of(profile)
    if conn.execute("SELECT 1 FROM companies WHERE profile_id = ? AND name = ? AND id != ?",
                    (target, company["name"], company_id)).fetchone():
        raise ValueError(f"{profile['name']} already has a company called {company['name']}.")
    keep = profiles.company_type(profile, company["company_type"])
    t = keep or match.company_type_for(profile, {**company, "company_type": None}) or profile["company_types"][0]
    with conn:
        _move(conn, company_id, target, t["key"])
    from . import engine
    engine.rescore(conn, profile)
