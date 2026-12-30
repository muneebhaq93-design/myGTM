"""Command line entry point:  python -m gtm <command>   (see: python -m gtm --help)

Every command works in the ACTIVE profile's workspace (profiles/active.txt): it only lists,
adds and changes that profile's companies and people. Switch with: python -m gtm use-profile."""
import argparse
import csv
import sys
from datetime import date
from pathlib import Path

from . import db, engine, importer, profiles
from .config import ROOT, load_config
from .clean import check_signal_date, normalize_headcount
from .sources import ats, funding, pages


# ---- Finding signals (these get a full rewrite in Step 4) ----------------------------

def cmd_fetch_jobs(args, conn, cfg):
    """Check public job boards for GTM / sales / RevOps roles."""
    found = 0
    for source, slugs in (cfg.get("job_boards") or {}).items():
        for slug in slugs or []:
            try:
                jobs = ats.FETCHERS[source](slug)
            except Exception as e:  # keep going if one board fails
                print(f"  ! {source}/{slug}: {e}", file=sys.stderr)
                continue
            for j in jobs:
                if not ats.matches_role(j.title, profiles.active()["hiring_keywords"]):
                    continue
                cid = db.upsert_company(conn, slug.replace("-", " ").title(), profile_id=profiles.active_id())
                if db.add_signal(conn, cid, "hiring", f"Hiring {j.title}", j.location, j.url, j.posted, source):
                    found += 1
                    print(f"  + {slug}: {j.title}")
    print(f"New hiring signals: {found}")


def cmd_fetch_funding(args, conn, cfg):
    """Read funding news RSS feeds and save early-stage rounds."""
    found = 0
    regions = profiles.region_terms(profiles.active())   # None = the profile allows any country
    for url in cfg.get("funding_feeds") or []:
        try:
            items = funding.parse_feed(url, source=url)
        except Exception as e:
            print(f"  ! {url}: {e}", file=sys.stderr)
            continue
        for it in items:
            if not funding.early_stage(it):
                continue
            if not args.all_regions and regions and not funding.in_target_region(it, regions):
                continue
            title = f"{it.amount} {it.round}".strip()
            cid = db.upsert_company(conn, it.company, profile_id=profiles.active_id(), funding_status="funded",
                                    last_funding=title)
            db.add_fact(conn, cid, "last_funding", title, it.url)
            if db.add_signal(conn, cid, "funding", title, it.headline, it.url, it.published, it.source):
                found += 1
                print(f"  + {it.company}: {title}")
    print(f"New funding signals: {found}")


def cmd_check_dates(args, conn, cfg):
    """Check that every signal's date matches the date on its source page."""
    sigs = conn.execute("SELECT s.*, c.name AS company FROM signals s JOIN companies c ON c.id = s.company_id "
                        "WHERE s.profile_id = ? ORDER BY c.name", (profiles.active_id(),)).fetchall()
    for s in sigs:
        found, error = pages.source_date(s["url"]) if s["url"] else (None, "no source link")
        conf, note = check_signal_date(s["title"], found, error)
        db.save_date_check(conn, s["id"], found, conf, note)
        print(f"  {'!' if conf == 'low' else ' '} {conf:<6} {s['company']:<28} {note}")


# ---- Import / export -------------------------------------------------------------

def cmd_import_csv(args, conn, cfg):
    """Import a CSV like data/seed_companies.csv (also accepts a Google Sheets export)."""
    n = 0
    with open(args.path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            name = (row.get("Company") or "").strip()
            if not name:
                continue
            cid = importer.save_company(conn, profile_id=profiles.active_id(), rec={
                "name": name, "website": row.get("Website"), "hq": row.get("HQ"),
                "team_size": row.get("Team size"), "what_they_do": row.get("What they do"),
                "signal": row.get("Signal"), "source": row.get("Source"),
                "engagement_angles": row.get("Engagement angles"), "notes": row.get("Notes"),
                "remote_fit": row.get("Remote fit"), "company_type": row.get("Type"),
            })
            for person, role in importer.split_founders(row.get("Founder(s)")):
                importer.save_person(conn, cid, person, role, source=row.get("Source") or "",
                                     stage=row.get("Stage") or "Not started")
            n += 1
    print(f"Imported {n} companies")


def cmd_export_csv(args, conn, cfg):
    """Export people (with their company) for Google Sheets."""
    out = Path(args.path or ROOT / "data" / "exports" / f"people-{date.today()}.csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = conn.execute(
        "SELECT p.name, p.person_type, p.role, c.name AS company, c.country, p.why_now, p.status, "
        "p.request_sent, p.request_sent_on, p.next_follow_up, p.date_added, p.linkedin_url, p.notes "
        "FROM people p JOIN companies c ON c.id = p.company_id WHERE p.profile_id = ? "
        "ORDER BY p.date_added DESC, p.id DESC", (profiles.active_id(),)).fetchall()
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(rows[0].keys() if rows else ["name"])
        w.writerows(list(r) for r in rows)
    print(f"Wrote {len(rows)} people to {out}")


# ---- Adding and listing by hand ---------------------------------------------------

def _company(conn, name):
    row = conn.execute("SELECT id FROM companies WHERE profile_id = ? AND name = ?",
                       (profiles.active_id(), name)).fetchone()
    if not row:
        sys.exit(f"No company named {name!r}. Add it first with: python -m gtm add-company")
    return row["id"]


def cmd_add_company(args, conn, cfg):
    headcount, guessed = normalize_headcount(args.headcount)
    cid = db.upsert_company(conn, args.name, profile_id=profiles.active_id(), website=args.website,
                            company_type=args.type,
                            country=args.country, headcount=headcount, what_they_do=args.what)
    if args.headcount and headcount != args.headcount:
        print(f"Headcount saved as {headcount!r}" + (" (a guess)" if guessed else ""))
    print(f"Company id {cid}")


def cmd_add_person(args, conn, cfg):
    pid = importer.save_person(conn, _company(conn, args.company), args.name, args.role or "",
                               linkedin_url=args.linkedin or "")
    print(f"Person id {pid}")


def cmd_delete_person(args, conn, cfg):
    p = conn.execute("SELECT name FROM people WHERE id = ?", (args.id,)).fetchone()
    if not p:
        sys.exit(f"No person with id {args.id}")
    db.delete_person(conn, args.id)
    print(f"Deleted {p['name']} and everything stored about them (notes, history, facts, ice breakers, "
          f"public info found for them)")


def find_person(conn, who: str):
    """A person by id ("12") or by name ("Jane Doe", or part of it if only one matches)."""
    if who.isdigit():
        return conn.execute("SELECT p.*, c.name AS company FROM people p JOIN companies c ON c.id = p.company_id "
                            "WHERE p.id = ?", (int(who),)).fetchone()
    rows = conn.execute("SELECT p.*, c.name AS company FROM people p JOIN companies c ON c.id = p.company_id "
                        "WHERE p.profile_id = ? AND p.name LIKE ? ORDER BY p.name = ? DESC, p.id",
                        (profiles.active_id(), f"%{who}%", who)).fetchall()
    exact = [r for r in rows if r["name"].lower() == who.lower()]
    if len(exact) == 1 or len(rows) == 1:
        return (exact or rows)[0]
    if rows:
        matches = [f"  {r['id']}  {r['name']} ({r['company']})" for r in rows[:15]]
        sys.exit("Several people match. Use their id:\n" + "\n".join(matches))
    return None


def cmd_icebreaker(args, conn, cfg):
    """Ice breakers for one person (only this one, only now)."""
    from . import claude, icebreakers, research
    p = find_person(conn, args.person)
    if not p:
        sys.exit(f"Nobody called {args.person!r}. See python -m gtm people for names and ids.")
    print(f"{p['name']} ({p['role'] or '-'}) at {p['company']}")
    spend = research.may_spend(conn, p["id"], not args.no_search, args.refresh)
    print(f"This may spend up to {spend} Tavily credits. To spend none, add --no-search." if spend
          else "This spends no Tavily credits (it uses the facts already saved).")
    try:
        written, gathered = icebreakers.write(conn, p["id"], tavily_on=not args.no_search, refresh=args.refresh)
    except claude.ClaudeUnavailable as e:
        sys.exit(str(e))
    print(f"Facts from: {icebreakers.sources_summary(conn, p['id'])} · Tavily credits used: {gathered.credits}")
    for line in icebreakers.saved(conn, p["id"]):
        if line["kind"] == "cares_about":
            print(f"  cares about: {line['text']}  [{line['source_label']}] {line['source_url']}")
        elif line["kind"] == "thin":
            print(f"  note: {line['text']}")
    for line in icebreakers.saved(conn, p["id"]):
        if line["kind"] in icebreakers.KINDS:
            print(f"\n[{icebreakers.KINDS[line['kind']]}] {line['text']}")
            print(f"   fact: {(line['fact'] or '')[:160]}")
            print(f"   source: {line['source_label']} {line['source_url']}")
    for d in written.dropped:
        print(f"  (removed by the rules check: {d})")


def cmd_list(args, conn, cfg):
    """Companies, with how many people we have at each."""
    for r in conn.execute(
            "SELECT c.name, c.company_type, c.country, c.headcount, c.funding_status, "
            "(SELECT COUNT(*) FROM people p WHERE p.company_id = c.id) AS n FROM companies c "
            "WHERE c.profile_id = ? ORDER BY c.name", (profiles.active_id(),)):
        print(f"{r['name']:<28} {r['company_type'] or '-':<7} {r['country'] or '-':<20} "
              f"size {r['headcount'] or '?':<15} {r['funding_status']:<12} people: {r['n']}")


def cmd_people(args, conn, cfg):
    """People, newest first."""
    for r in conn.execute(
            "SELECT p.id, p.name, p.person_type, c.name AS company, p.status, p.skip_reason, p.why_now "
            "FROM people p JOIN companies c ON c.id = p.company_id WHERE p.profile_id = ? "
            "ORDER BY p.date_added DESC, p.id DESC", (profiles.active_id(),)):
        print(f"{r['id']:>4}  {r['name']:<24} {r['person_type'] or '-':<13} {r['company']:<28} "
              f"{r['status']:<12} {r['skip_reason'] or '':<12} {r['why_now'] or ''}")


# ---- The engine (Step 4) ------------------------------------------------------------

ENGINE_SOURCES = ["jobs", "funding_rss", "sec_form_d", "yc", "hn_hiring", "clay_partners",
                  "hubspot_partners", "companies_house", "openstreetmap", "web_mention"]


def cmd_discover(args, conn, cfg):
    """Find companies, decision makers and fresh signals for the active profile."""
    profile = profiles.active()
    print(f"Profile: {profile['name']}")
    print(spend_warning(engine.may_spend(profile, cfg, tavily_on=not args.no_search), "discover --no-search"))
    result = engine.run(conn, profile, only=args.source or None, cfg=cfg, tavily_on=not args.no_search)
    print("\n".join(result.log))
    print(f"Leads found: {result.found} · new companies: {result.new_companies} · "
          f"new people waiting for Today: {result.new_people} · new signals: {result.new_signals} · "
          f"did not fit: {result.not_fit} · closed job ads removed: {result.closed_jobs}")
    print(f"Tavily credits used by this run: {result.tavily_used}")
    print(engine.tavily_line(result.tavily_after or engine.tavily_status(conn, cfg=cfg)))   # read again at the end


def spend_warning(credits: int, free_command: str) -> str:
    """Said BEFORE anything runs, so a run never spends credits by surprise."""
    if not credits:
        return "This run spends no Tavily credits."
    return (f"This run may spend up to {credits} Tavily credits (looking up people, news, job ads and your "
            f"phrases). To spend none, use: python -m gtm {free_command}")


def cmd_add_daily(args, conn, cfg):
    """Find new people: up to the profile's people_per_run join Today, already-found ones first."""
    if not profiles.active_file():
        sys.exit("No ICP profile yet. Make one on the Define ICP page (streamlit run app.py).")
    profile = profiles.active()
    limit = args.limit or profile["people_per_run"]
    print(f"Profile: {profile['name']}")
    waiting = len(engine.waiting_people(conn, profile["id"]))
    if waiting >= limit or args.no_search:
        print("This spends no Tavily credits (enough people are already found)." if not args.no_search
              else "This spends no Tavily credits (--no-search: only people already found).")
    else:
        print(f"Only {waiting} people are waiting, so the engine will search for more. "
              + spend_warning(engine.may_spend(profile, cfg=cfg), "add-daily --no-search"))
    result = engine.find_new_people(conn, profile, limit=limit, search=not args.no_search, cfg=cfg)
    print(f"{len(result.people)} new people on Today ({result.from_waiting} were already found, "
          f"{len(result.people) - result.from_waiting} from a new search)")
    for p in result.people:
        print(f"  + {p['name']} ({p['role'] or '-'}) at {p['company']}  score {p['score']}")
    if result.run:
        print("\n".join(result.run.log))
        print(f"Tavily credits used by this run: {result.run.tavily_used}")
    print(engine.tavily_line(engine.tavily_status(conn, cfg=cfg)))   # read again from your account


def cmd_tidy_people(args, conn, cfg):
    """Show (and with --yes do) the clean-up of saved people: decision makers by title only,
    at most max_people_per_company per company. Nothing changes without --yes."""
    plan = engine.tidy_people(conn)
    labels = {"remove": "WOULD REMOVE", "keep": "KEPT (you already worked with them)", "retag": "BADGE CHANGES (kept)"}
    for action in ("remove", "keep", "retag"):
        rows = [r for r in plan if r["action"] == action]
        if rows:
            print(f"\n{labels[action]}: {len(rows)}")
            for r in rows:
                print(f"  {r['id']:>4}  {r['name']} ({r['role'] or '-'}) at {r['company']}: {r['why']}")
    gone = [r for r in plan if r["action"] == "remove"]
    if not gone:
        print("Nobody to remove.")
        return
    if not args.yes:
        print(f"\n{len(gone)} people would be removed. Nothing has changed. To do it: python -m gtm tidy-people --yes")
        return
    import shutil
    from .db import DB_PATH
    backup = DB_PATH.with_name("pipeline-backup-before-tidy-people.db")
    shutil.copy(DB_PATH, backup)
    for r in gone:
        db.delete_person(conn, r["id"])
    print(f"Removed {len(gone)} people. Badges change by themselves. A backup is in {backup}")


def cmd_remove_funds(args, conn, cfg):
    """Remove SEC Form D companies that are funds, banks or property companies, with their people."""
    found = engine.non_operating_companies(conn, profiles.active_id())
    if not found:
        print("No funds, banks or property companies found. Nothing removed.")
        return
    for c in found:
        print(f"  - {c['name']} ({c['industry'] or 'no industry'}), {c['people']} people")
    if not args.yes:
        print(f"{len(found)} companies would be removed. Run again with --yes to remove them.")
        return
    import shutil
    from .db import DB_PATH
    backup = DB_PATH.with_name("pipeline-backup-before-remove-funds.db")
    shutil.copy(DB_PATH, backup)
    for c in found:
        db.delete_company(conn, c["id"])
    print(f"Removed {len(found)} companies and their people. A backup is in {backup}")


def cmd_check_keys(args, conn, cfg):
    """Test each free key with one cheap call (no Tavily search is used)."""
    from . import keys
    marks = {"ok": "OK     ", "missing": "MISSING", "failed": "FAILED "}
    for name, status, message in keys.check_all(conn=conn):
        print(f"  {marks[status]} {name:<18} {message}")


def cmd_recheck_rejected(args, conn, cfg):
    """Look again (free, no Tavily) at the companies the active profile rejected for a reason."""
    from .sources import web
    profile = profiles.load(args.profile) if args.profile else profiles.active()
    print(f"Profile: {profile['name']}. This spends no Tavily credits.")
    out = engine.recheck_rejected(conn, profile, args.reason, http=web.session(), cfg=cfg)
    print(f"Checked again: {len(out['checked'])}")
    print(f"  now kept: {', '.join(out['kept']) or 'none'}")
    for name, why in out["still_rejected"].items():
        print(f"  still rejected: {name} ({why})")
    if out["not_found"]:
        print(f"  not listed by any finder that is on: {', '.join(out['not_found'])}")
    print(f"New people waiting for Today: {out['run'].new_people}")


def cmd_recheck_news(args, conn, cfg):
    """Saved "news" that is really a directory listing, review/sales page or another company's
    blog. Shows them; with --yes removes them and scores every profile again."""
    found = engine.not_news_signals(conn)
    for s in found:
        print(f"  - [{s['profile_id']}] {s['company']}: {s['title'][:70]} ({s['why']})")
    if not found:
        print("Every saved news signal is real news. Nothing to remove.")
        return
    if not args.yes:
        print(f"{len(found)} signals would be removed. Nothing has changed. To do it: add --yes")
        return
    engine.remove_signals(conn, found)
    for p in profiles.list_profiles():
        engine.rescore(conn, p)
    print(f"Removed {len(found)} signals that were not news, and scored every profile again.")


def cmd_recheck_people(args, conn, cfg):
    """Fix saved people with today's rules: titles, solo consultants, search links (free)."""
    from . import people_check
    print("This reads only the company pages people were found on. No Tavily credits, never LinkedIn.")
    p = people_check.plan(conn)
    print(f"\nTitles that the page gives differently: {len(p['titles'])}")
    for r in p["titles"]:
        print(f"  {r['name']} ({r['company']}): '{r['role']}' -> '{r['new_role']}'  [{r['source_url']}]")
    print(f"\nNo short title on their page any more (left as they are, please look): {len(p['no_title'])}")
    for r in p["no_title"]:
        print(f"  {r['name']} ({r['company']}): saved as '{r['role']}'  [{r['source_url']}]")
    print(f"\nDecision makers on those pages who were missed (added up to the per-company limit): {len(p['missed'])}")
    for m in p["missed"]:
        print(f"  {m['name']} ({m['company']}), {m['role']}  [{m['source_url']}]")
    print(f"\nSolo consultants to add as their company's decision maker: {len(p['solo'])}")
    for s in p["solo"]:
        print(f"  {s['name']} ({s['company']}), title: {s['role']}")
    print(f"\nSaved search links to rebuild in the new form: {p['links']}")
    if not args.yes:
        print("\nNothing has changed. To do it: add --yes (a backup is saved first)")
        return
    import shutil
    from .db import DB_PATH
    backup = DB_PATH.with_name("pipeline-backup-before-recheck-people.db")
    shutil.copy(DB_PATH, backup)
    people_check.apply(conn, p)
    for prof in profiles.list_profiles():
        engine.rescore(conn, prof)
    print(f"\nDone. A backup is in {backup}")


def cmd_rescore(args, conn, cfg):
    fits = engine.rescore(conn)
    print(f"Scored every company with the active profile: {fits} fit")


def cmd_recheck_hiring(args, conn, cfg):
    from .sources import web
    print(f"Closed job ads removed: {engine.recheck_hiring(conn, web.session())}")


# ---- ICP profiles ------------------------------------------------------------------

def cmd_profiles(args, conn, cfg):
    current = profiles.active_file()
    for p in profiles.list_profiles(include_archived=True, include_template=True):
        mark = "*" if p["file"] == current else " "
        n = conn.execute("SELECT COUNT(*) FROM people WHERE profile_id = ?", (p["id"],)).fetchone()[0]
        print(f" {mark} {p['file']:<45} {p['name']}  ({profiles.PRESETS[p['goal']]['label']}), {n} people"
              + ("  [archived]" if p.get("archived") else "")
              + ("  [template for + New profile]" if p["file"] == profiles.TEMPLATE_FILE else ""))


def cmd_split_profile(args, conn, cfg):
    """Split one profile's companies and people into new profiles by company type.
    Shows the plan; nothing changes without --yes (a backup is saved first)."""
    from . import split
    old = profiles.load(args.file)
    into = {}
    for pair in args.into:
        key, _, file = pair.partition("=")
        into[key] = profiles.load(file)
    steps = split.plan(conn, old["id"], into)
    for to in [profiles.id_of(t) for t in into.values()] + [profiles.CHECK_THESE]:
        group = [s for s in steps if s["to"] == to]
        name = next((s["to_name"] for s in group), to)
        print(f"\n{name}: {len(group)} companies, {sum(s['people'] for s in group)} people")
        for s in group:
            print(f"  {s['name']:<32} {s['people']} people" + (f"  ({s['reason']})" if s["reason"] else ""))
    if not args.yes:
        print("\nNothing has changed. To do it: add --yes (a backup is saved first)")
        return
    import shutil
    from .db import DB_PATH
    backup = DB_PATH.with_name("pipeline-backup-before-split.db")
    shutil.copy(DB_PATH, backup)
    split.run(conn, old["id"], into)
    print(f"\nDone. A backup is in {backup}")
    for to, label in [(profiles.id_of(t), t["name"]) for t in into.values()] + [(profiles.CHECK_THESE, "Check these")]:
        c = conn.execute("SELECT COUNT(*) FROM companies WHERE profile_id = ?", (to,)).fetchone()[0]
        p = conn.execute("SELECT COUNT(*) FROM people WHERE profile_id = ?", (to,)).fetchone()[0]
        print(f"  {label}: {c} companies, {p} people")


def cmd_use_profile(args, conn, cfg):
    profiles.set_active(args.file)
    print(f"Active profile: {profiles.active()['name']}")


def cmd_show_profile(args, conn, cfg):
    p = profiles.load(args.file) if args.file else profiles.active()
    print(f"{p['name']}  [{p['file'] if 'file' in p else 'not saved'}]")
    print(f"Goal: {profiles.PRESETS[p['goal']]['label']}")
    for t in p["company_types"]:
        where = ", ".join(t["regions"]) or "any country"
        lo, hi = t["headcount_min"], t["headcount_max"]
        size = (f"{lo}-{hi} people" if lo and hi else f"up to {hi} people" if hi
                else f"{lo}+ people" if lo else "any size")
        size += "" if not (lo or hi) else (" (unknown size kept)" if t["include_unknown_size"] else "")
        print(f"  - {t['label']} ({t['person_label']}): {where}, {size}, {'/'.join(t['funding_stages'])}")
        extra = [f"raised in last {t['raised_within_months']} months" if t["raised_within_months"] else "",
                 "hiring now" if t["hiring_now"] else "",
                 f"founded {t['founded_from'] or '...'}-{t['founded_to'] or '...'}"
                 if t["founded_from"] or t["founded_to"] else "",
                 f"uses {' or '.join(t['tech_stack'])}" if t["tech_stack"] else ""]
        print(f"      keywords: {', '.join(t['keywords'])}" + "".join(f"; {x}" for x in extra if x))
    print(f"Seniority: {', '.join(p['seniority'])}; functions: {', '.join(p['functions']) or 'any'}")
    print(f"Hiring keywords: {', '.join(p['hiring_keywords']) or '-'}")
    print(f"Exclusions: {', '.join(p['exclusions']) or '-'}")
    for kind, s in p["signals"].items():
        state = f"within {s['fresh_days']} days, up to {s['points']} points" if s["use"] else "off"
        print(f"  signal {kind:<14} {state}")
    print("Sources on: " + ", ".join(k for k, on in p["sources"].items() if on))
    issues = profiles.problems(p)
    print("Problems: none" if not issues else "Problems:\n  - " + "\n  - ".join(issues))


def cmd_new_profile(args, conn, cfg):
    p = profiles.new_profile(args.goal, args.name)
    starter = profiles.new_company_type("company", "Company", "Founder")
    starter["keywords"] = ["startup"]   # an example: replace with words that describe your targets
    p["company_types"] = [starter]
    file = profiles.save(p)
    print(f"Saved profiles/{file}. Edit its company types, then: python -m gtm use-profile {file}")


def cmd_demo(args):
    from . import demo
    counts = demo.build()
    print(f"Demo database built in {demo.DEMO_RUN} (made-up data): {counts['companies']} companies, "
          f"{counts['people']} people, {counts['signals']} signals, {counts['icebreakers']} ice breakers.")
    print("Your real database (data/pipeline.db), profiles and .env were not touched.")
    if not args.build_only:
        print("Opening the dashboard in demo mode. Press Ctrl+C here to stop it.")
        demo.open_dashboard()


def main(argv=None):
    p = argparse.ArgumentParser(prog="gtm", description="My GTM: grow your LinkedIn network with the right people")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch-jobs", help="Check public job boards listed in config.yaml")
    f = sub.add_parser("fetch-funding", help="Read funding news RSS feeds")
    f.add_argument("--all-regions", action="store_true")
    sub.add_parser("check-dates", help="Check each signal's date against its source page")
    i = sub.add_parser("import-csv", help="Import companies and founders from a CSV"); i.add_argument("path")
    e = sub.add_parser("export-csv", help="Export people to a CSV"); e.add_argument("path", nargs="?")
    a = sub.add_parser("add-company", help="Add a company by hand"); a.add_argument("name")
    for opt in ("--website", "--country", "--headcount", "--what"):
        a.add_argument(opt)
    a.add_argument("--type", choices=[t["key"] for t in profiles.active()["company_types"]],
                   help="A company type key from your active ICP profile")
    ap = sub.add_parser("add-person", help="Add a person to a company by hand")
    ap.add_argument("company"); ap.add_argument("name")
    ap.add_argument("--role"); ap.add_argument("--linkedin", help="A LinkedIn URL you found yourself")
    d = sub.add_parser("delete-person", help="Delete a person and all their data (GDPR)")
    d.add_argument("id", type=int)
    sub.add_parser("list", help="List companies")
    sub.add_parser("people", help="List people, newest first")
    ds = sub.add_parser("discover", help="Find new companies, people and signals (the engine)")
    ds.add_argument("--source", action="append", choices=ENGINE_SOURCES,
                    help="Only this source (repeat for several)")
    ds.add_argument("--no-search", action="store_true",
                    help="Spend no Tavily credits (no Tavily people, news, job ads, phrases or HubSpot pages)")
    sub.add_parser("rescore", help="Score every company again with the active profile")
    ad = sub.add_parser("add-daily", help='Find new people for the active profile (the "Find new people" button)')
    ad.add_argument("--limit", type=int, default=None, help="Default: the profile's people_per_run (10)")
    ad.add_argument("--no-search", action="store_true", help="Only use people already found (no searching)")
    sub.add_parser("check-keys", help="Test each free key in .env with one cheap call")
    ib = sub.add_parser("icebreaker", help="Ice breakers for one person (by id or name)")
    ib.add_argument("person", help='Their id (see "people") or name')
    ib.add_argument("--no-search", action="store_true", help="Spend no Tavily credits (saved and free facts only)")
    ib.add_argument("--refresh", action="store_true", help="Search again for new public facts")
    tp = sub.add_parser("tidy-people", help="Show who is not a decision maker or over the per-company limit")
    tp.add_argument("--yes", action="store_true", help="Really remove them (a backup is made first)")
    rf = sub.add_parser("remove-funds", help="Remove SEC Form D funds, banks and property companies (asks first)")
    rf.add_argument("--yes", action="store_true", help="Really remove them (a backup is made first)")
    sub.add_parser("recheck-hiring", help="Remove job-ad signals whose job page is gone")
    rp = sub.add_parser("recheck-people", help="Fix saved people's titles, solo consultants and links (free, asks first)")
    rp.add_argument("--yes", action="store_true", help="Really do it (a backup is made first)")
    rn = sub.add_parser("recheck-news", help="Find saved news signals that are not real news (asks first)")
    rn.add_argument("--yes", action="store_true", help="Really remove them")
    rr = sub.add_parser("recheck-rejected", help="Look again (free) at companies rejected for a reason, e.g. country")
    rr.add_argument("--reason", default="country", help="A word in the rejection reason (default: country)")
    rr.add_argument("--profile", help="The profile file, e.g. my-agencies.yaml (default: the active one)")
    sub.add_parser("profiles", help="List saved ICP profiles (* = active)")
    u = sub.add_parser("use-profile", help="Choose the active ICP profile"); u.add_argument("file")
    sp = sub.add_parser("show-profile", help="Show a profile and check it for problems")
    sp.add_argument("file", nargs="?", help="Default: the active profile")
    sl = sub.add_parser("split-profile", help="Split a profile's companies and people into new profiles by type")
    sl.add_argument("file", help="The profile to split, e.g. old.yaml")
    sl.add_argument("--into", action="append", required=True, metavar="TYPE=FILE",
                    help="Companies of this type go to this profile, e.g. agency=agencies.yaml (repeat)")
    sl.add_argument("--yes", action="store_true", help="Really do it (a backup is made first)")
    n = sub.add_parser("new-profile", help="Start a new ICP profile from a goal preset")
    n.add_argument("name"); n.add_argument("--goal", choices=list(profiles.PRESETS), default="custom")
    dm = sub.add_parser("demo", help="Try My GTM on made-up data (never touches your real database)")
    dm.add_argument("--build-only", action="store_true", help="Build the demo database but do not open the dashboard")
    args = p.parse_args(argv)
    if args.cmd == "demo":       # before opening any database: demo mode never opens your real one
        return cmd_demo(args)
    conn, cfg = db.connect(), load_config()
    {
        "fetch-jobs": cmd_fetch_jobs, "fetch-funding": cmd_fetch_funding, "check-dates": cmd_check_dates,
        "import-csv": cmd_import_csv, "export-csv": cmd_export_csv,
        "add-company": cmd_add_company, "add-person": cmd_add_person,
        "delete-person": cmd_delete_person, "list": cmd_list, "people": cmd_people,
        "discover": cmd_discover, "remove-funds": cmd_remove_funds, "tidy-people": cmd_tidy_people, "icebreaker": cmd_icebreaker, "rescore": cmd_rescore, "add-daily": cmd_add_daily,
        "check-keys": cmd_check_keys, "recheck-hiring": cmd_recheck_hiring,
        "recheck-rejected": cmd_recheck_rejected, "recheck-news": cmd_recheck_news,
        "recheck-people": cmd_recheck_people,
        "profiles": cmd_profiles, "use-profile": cmd_use_profile, "show-profile": cmd_show_profile,
        "new-profile": cmd_new_profile, "split-profile": cmd_split_profile,
    }[args.cmd](args, conn, cfg)
