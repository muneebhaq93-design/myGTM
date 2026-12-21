"""Command line entry point:  python -m gtm <command>"""
import argparse
import csv
import re
import sys
from datetime import date
from pathlib import Path

from . import db
from .config import ROOT, load_config
from .sources import ats, funding


def cmd_fetch_jobs(args, conn, cfg):
    boards = cfg.get("job_boards") or {}
    found = 0
    for source, slugs in boards.items():
        for slug in slugs or []:
            try:
                jobs = ats.FETCHERS[source](slug)
            except Exception as e:  # keep going if one board fails
                print(f"  ! {source}/{slug}: {e}", file=sys.stderr)
                continue
            for j in jobs:
                if not ats.matches_role(j.title, cfg["role_keywords"]):
                    continue
                fit = ats.remote_fit(j.location, cfg["remote_anywhere_keywords"], cfg["remote_keywords"])
                cid = db.upsert_company(conn, slug.replace("-", " ").title(), remote_fit=fit)
                if db.add_signal(conn, cid, "hiring", j.title, j.location, j.url, j.posted, source):
                    found += 1
                    print(f"  + {slug}: {j.title} [{fit}]")
    print(f"New hiring signals: {found}")


def cmd_fetch_funding(args, conn, cfg):
    found = 0
    for url in cfg.get("funding_feeds") or []:
        try:
            items = funding.parse_feed(url, source=url)
        except Exception as e:
            print(f"  ! {url}: {e}", file=sys.stderr)
            continue
        for it in items:
            if not funding.early_stage(it):
                continue
            if not args.all_regions and not funding.in_target_region(it, cfg["target_regions"]):
                continue
            cid = db.upsert_company(conn, it.company)
            title = f"{it.amount} {it.round}".strip()
            if db.add_signal(conn, cid, "funding", title, it.headline, it.url, it.published, it.source):
                found += 1
                print(f"  + {it.company}: {title}")
    print(f"New funding signals: {found}")


def cmd_import_csv(args, conn, cfg):
    """Import a CSV like data/seed_companies.csv (also accepts a Google Sheets export)."""
    n = 0
    with open(args.path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            name = (row.get("Company") or "").strip()
            if not name:
                continue
            cid = db.upsert_company(
                conn, name,
                website=row.get("Website"), hq=row.get("HQ"), team_size=row.get("Team size"),
                what_they_do=row.get("What they do"), remote_fit=row.get("Remote fit"),
                priority=row.get("Priority"), stage=row.get("Stage"),
                engagement_angles=row.get("Engagement angles"), notes=row.get("Notes"),
            )
            if row.get("Signal"):
                kind = "hiring" if re.search(r"hiring", row["Signal"], re.I) else "funding"
                db.add_signal(conn, cid, kind, row["Signal"], "", row.get("Source", ""), "", "import")
            for person, role in split_founders(row.get("Founder(s)") or ""):
                db.add_founder(conn, cid, person, role)
            n += 1
    print(f"Imported {n} companies")


def split_founders(text: str) -> list[tuple[str, str]]:
    """Turn "Jane Doe (CEO; ex-Google); John Roe (CTO)" into [(name, role), ...].

    People are separated by ";" or " and ". A ";" inside brackets belongs to the role,
    so we only split on a ";" that is NOT followed by a ")" before the next "(".
    """
    people = []
    for part in re.split(r";(?![^()]*\))", text):
        m = re.match(r"\s*(.+?)\s*\((.+)\)\s*$", part)  # "Name (role)"
        names, role = (m.group(1), m.group(2).strip()) if m else (part.strip(), "")
        for person in re.split(r"\s+and\s+", names):
            if person.strip():
                people.append((person.strip(), role))
    return people


def cmd_export_csv(args, conn, cfg):
    out = Path(args.path or ROOT / "data" / "exports" / f"pipeline-{date.today()}.csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = conn.execute("SELECT * FROM companies ORDER BY priority, name").fetchall()
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(rows[0].keys() if rows else ["name"])
        for r in rows:
            w.writerow(list(r))
    print(f"Wrote {out}")


def _company(conn, name):
    row = conn.execute("SELECT id FROM companies WHERE name = ?", (name,)).fetchone()
    if not row:
        sys.exit(f"No company named {name!r}. Add it first with: python -m gtm add-company")
    return row["id"]


def cmd_add_company(args, conn, cfg):
    cid = db.upsert_company(conn, args.name, website=args.website, hq=args.hq,
                            team_size=args.size, what_they_do=args.what, priority=args.priority)
    print(f"Company id {cid}")


def cmd_add_founder(args, conn, cfg):
    db.add_founder(conn, _company(conn, args.company), args.name, args.role or "", args.linkedin or "")
    print("Saved")


def cmd_set_brief(args, conn, cfg):
    text = Path(args.file).read_text(encoding="utf-8") if args.file else sys.stdin.read()
    db.update_company(conn, _company(conn, args.company), brief=text.strip())
    print("Brief saved")


def cmd_list(args, conn, cfg):
    for r in conn.execute("SELECT name, priority, stage, next_step_due FROM companies ORDER BY priority, name"):
        print(f"{r['priority'] or '-'}  {r['name']:<30} {r['stage']:<15} {r['next_step_due'] or ''}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="gtm", description="My GTM: job-hunt signal tool")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch-jobs", help="Check public job boards listed in config.yaml")
    f = sub.add_parser("fetch-funding", help="Read funding news RSS feeds")
    f.add_argument("--all-regions", action="store_true")
    i = sub.add_parser("import-csv"); i.add_argument("path")
    e = sub.add_parser("export-csv"); e.add_argument("path", nargs="?")
    a = sub.add_parser("add-company"); a.add_argument("name")
    for opt in ("--website", "--hq", "--size", "--what"):
        a.add_argument(opt)
    a.add_argument("--priority", default="C")
    fo = sub.add_parser("add-founder"); fo.add_argument("company"); fo.add_argument("name")
    fo.add_argument("--role"); fo.add_argument("--linkedin", help="URL you found yourself")
    b = sub.add_parser("set-brief", help="Save an engagement brief (from --file or stdin)")
    b.add_argument("company"); b.add_argument("--file")
    sub.add_parser("list")
    args = p.parse_args(argv)
    conn, cfg = db.connect(), load_config()
    {
        "fetch-jobs": cmd_fetch_jobs, "fetch-funding": cmd_fetch_funding,
        "import-csv": cmd_import_csv, "export-csv": cmd_export_csv,
        "add-company": cmd_add_company, "add-founder": cmd_add_founder,
        "set-brief": cmd_set_brief, "list": cmd_list,
    }[args.cmd](args, conn, cfg)
