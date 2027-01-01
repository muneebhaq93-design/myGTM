"""Fixing the people you already have, with today's rules (python -m gtm recheck-people).

Free: it re-reads only the company pages people were found on (never LinkedIn, no Tavily).
It shows the plan first and changes nothing until you add --yes (a backup is saved first).

  1. Titles: each person found on the company's own site gets that page read again with the title rule
     (site.short_title: a short title on their line or the next, never a word from a sentence).
     If the page now gives a different title, it is corrected (and noted in their history).
     If the page gives none, they are listed for you to look at and left as they are.
  1b. Missed decision makers: someone on one of those same pages who is a decision maker for
     the company's profile but was not saved (e.g. a name the old reader could not read, like
     "McKenzie") is added, best title first, up to the profile's max_people_per_company (people
     marked Not a fit do not use a place), and never anyone contacted in any profile. They wait
     in the profile's queue like anyone the engine finds.
  2. Solo consultants: a saved company that is a person listed under their own name
     (match.solo_person, with evidence from the directory text) and has nobody saved gets that
     person, as its decision maker, titled only as the source says ("unknown" otherwise).
  3. Search links: every Google search link we saved for a person is rebuilt in the new form
     ("Name" ("Company" OR domainword) title site:linkedin.com/in).
"""
from . import db, linkedin, match, profiles
from .sources import site, web


def plan(conn, http=None) -> dict:
    http = http or web.session()
    out = {"titles": [], "no_title": [], "missed": [], "solo": [], "links": 0}
    # 1. Titles, one page read per page.
    rows = [dict(r) for r in conn.execute(
        "SELECT p.id, p.name, p.role, p.profile_id, p.company_id, c.name AS company, c.website, c.company_type, "
        "f.source_url FROM people p "
        "JOIN companies c ON c.id = p.company_id JOIN facts f ON f.person_id = p.id AND f.field = 'role' "
        "WHERE f.source_url LIKE 'http%' AND f.source_url NOT LIKE 'https://www.google.com/%' "
        "ORDER BY f.source_url")]
    # Only people found on the company's OWN website (its About / Team pages): the title rule is for
    # those pages. People from news stories or SEC filings keep the title those sources gave.
    from .clean import domain
    rows = [r for r in rows if domain(r["website"]) and domain(r["source_url"]) == domain(r["website"])]
    names = {p["id"]: p for p in profiles.list_profiles(include_archived=True, include_template=True)}
    pages = {}
    for r in rows:
        if r["source_url"] not in pages:
            try:
                page = web.get(http, r["source_url"])
                extra = (names.get(r["profile_id"]) or {}).get("decision_maker_titles") or []
                pages[r["source_url"]] = site.people(page.text, r["source_url"], r["company"], extra) if page.ok else None
            except Exception:
                pages[r["source_url"]] = None
        found = pages[r["source_url"]]
        if found is None:
            continue   # the page could not be read: nothing is changed
        now = next((x.title for x in found if x.name.lower() == r["name"].lower()), "")
        if not now:
            out["no_title"].append(r)
        elif now != r["role"]:
            out["titles"].append({**r, "new_role": now})
    # 1b. Decision makers on those pages who were missed (up to the per-company limit).
    from .db import contacted_anywhere
    done_pages = set()
    for r in rows:
        found = pages.get(r["source_url"])
        if not found or (r["company_id"], r["source_url"]) in done_pages:
            continue
        done_pages.add((r["company_id"], r["source_url"]))
        profile = names.get(r["profile_id"])
        if not profile:
            continue
        cap = profile.get("max_people_per_company", 2)
        saved = {x[0].lower() for x in conn.execute("SELECT name FROM people WHERE company_id = ?", (r["company_id"],))}
        have = conn.execute("SELECT COUNT(*) FROM people WHERE company_id = ? AND status != 'Skip'",
                            (r["company_id"],)).fetchone()[0]
        have += sum(1 for m in out["missed"] if m["company_id"] == r["company_id"])
        new = sorted((x for x in found if x.name.lower() not in saved and match.looks_like_a_name(x.name)
                      and match.is_decision_maker(profile, x.title)
                      and not contacted_anywhere(conn, x.name, r["company"], r["website"])),
                     key=lambda x: match.title_rank(profile, x.title))
        for x in new[:max(0, cap - have)]:
            out["missed"].append({"company_id": r["company_id"], "company": r["company"], "name": x.name,
                                  "role": x.title, "company_type": r["company_type"], "source_url": r["source_url"]})
    # 2. Solo consultants with nobody saved.
    for c in conn.execute("SELECT * FROM companies c WHERE NOT EXISTS (SELECT 1 FROM people p WHERE p.company_id = c.id)"):
        prof = names.get(c["profile_id"]) or {}
        person = match.solo_person(c["name"], c["what_they_do"] or "", profiles.keyword_words(prof) if prof else set())
        if person:
            src = conn.execute("SELECT source_url FROM facts WHERE company_id = ? AND field = 'company_type'",
                               (c["id"],)).fetchone()
            out["solo"].append({"company_id": c["id"], "company": c["name"], "profile_id": c["profile_id"],
                                "name": person, "role": match.solo_title(c["what_they_do"]),
                                "company_type": c["company_type"], "source_url": src[0] if src else c["website"] or ""})
    # 3. Saved search links.
    out["links"] = conn.execute("SELECT COUNT(*) FROM facts WHERE person_id IS NOT NULL "
                                "AND source_url LIKE 'https://www.google.com/search%'").fetchone()[0]
    return out


def apply(conn, p: dict) -> None:
    for r in p["titles"]:
        db.update_person(conn, r["id"], role=r["new_role"])
        conn.execute("UPDATE facts SET value = ? WHERE person_id = ? AND field = 'role' AND source_url = ?",
                     (r["new_role"], r["id"], r["source_url"]))
        db.log_history(conn, r["id"], f"Title corrected from '{r['role']}' to '{r['new_role']}'", r["source_url"])
    for m in p["missed"]:
        pid, new = db.add_person(conn, m["company_id"], m["name"], role=m["role"], person_type=m["company_type"],
                                 date_added=None)
        if new:
            db.add_fact(conn, m["company_id"], "role", m["role"], m["source_url"], person_id=pid)
            db.log_history(conn, pid, "Found again on the company's page (missed before)", m["source_url"])
    for s in p["solo"]:
        pid, new = db.add_person(conn, s["company_id"], s["name"], role=s["role"], person_type=s["company_type"],
                                 date_added=None)
        if new:
            db.add_fact(conn, s["company_id"], "role", s["role"], s["source_url"], person_id=pid,
                        inferred=s["role"] == "unknown")
            db.log_history(conn, pid, "Added: a solo consultant listed under their own name", s["source_url"])
    for f in conn.execute("SELECT f.id, p.name, p.role, c.name AS company, c.website FROM facts f "
                          "JOIN people p ON p.id = f.person_id JOIN companies c ON c.id = p.company_id "
                          "WHERE f.source_url LIKE 'https://www.google.com/search%'").fetchall():
        conn.execute("UPDATE facts SET source_url = ? WHERE id = ?",
                     (linkedin.search_link(f["name"], f["company"], f["website"], f["role"]), f["id"]))
    conn.commit()
