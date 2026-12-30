"""The shared 24-hour connection counter.

LinkedIn's limit is for your ONE account, so this counts the connection requests you marked as
sent in EVERY profile, over a rolling 24 hours: a request sent at 14:05 yesterday stops counting
at 14:05 today (not at midnight).

  - The time is saved when you switch Request sent ON (people.request_sent_at, in UTC) and
    removed when you switch it off again, so an undo never counts.
  - Requests marked before the counter existed have no time. They are counted separately as
    "no time recorded" and never guessed.
  - The limit and the amber warning come from config.yaml (connections: limit_per_24h, warn_at).

Exactly 24 hours old = out of the window: that is the moment the slot is free again, so
"Next free slot at" is always the oldest request in the window plus 24 hours.
"""
from datetime import datetime, timedelta, timezone

from . import profiles
from .config import load_config

WINDOW = timedelta(hours=24)


def settings(cfg: dict | None = None) -> dict:
    found = ((cfg if cfg is not None else load_config()).get("connections") or {})
    return {"limit": int(found.get("limit_per_24h", 20)), "warn_at": int(found.get("warn_at", 15))}


def _utc(text: str) -> datetime:
    when = datetime.fromisoformat(text)
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _now(now: datetime | None) -> datetime:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc)


def profile_label(profile_id: str, names: dict[str, str] | None = None) -> str:
    """'clay-gtm-agency-owners' -> its short name ('Agencies'), else its name, else the id."""
    if profile_id == profiles.CHECK_THESE:
        return "Check these"
    if names is None:
        names = {p["id"]: p.get("short_name") or p["name"]
                 for p in profiles.list_profiles(include_archived=True, include_template=True)}
    return names.get(profile_id, profile_id)


def sent_last_24h(conn, now: datetime | None = None) -> list[dict]:
    """Every request sent in the last 24 hours, in any profile, newest first."""
    since = _now(now) - WINDOW
    out = []
    for r in conn.execute("SELECT p.id, p.name, p.profile_id, p.request_sent_at, c.name AS company FROM people p "
                          "JOIN companies c ON c.id = p.company_id "
                          "WHERE p.request_sent = 1 AND p.request_sent_at IS NOT NULL"):
        at = _utc(r["request_sent_at"])
        if since < at <= _now(now):          # exactly 24 hours old has left the window
            out.append({**dict(r), "at": at})
    return sorted(out, key=lambda x: x["at"], reverse=True)


def no_time_recorded(conn) -> int:
    """Requests marked as sent before the counter existed (no time saved, so never counted)."""
    return conn.execute("SELECT COUNT(*) FROM people WHERE request_sent = 1 AND request_sent_at IS NULL").fetchone()[0]


def status(conn, cfg: dict | None = None, now: datetime | None = None) -> dict:
    """Everything the counter shows:
      count, limit, level ('normal' under warn_at, 'amber' from warn_at, 'red' at the limit),
      by_profile [(label, count), ...], next_free (UTC datetime when a slot frees, at the limit),
      sent (the list), untimed (requests with no time recorded)."""
    s = settings(cfg)
    sent = sent_last_24h(conn, now)
    names = {p["id"]: p.get("short_name") or p["name"]
             for p in profiles.list_profiles(include_archived=True, include_template=True)}
    by: dict[str, int] = {}
    for x in sent:
        by[profile_label(x["profile_id"], names)] = by.get(profile_label(x["profile_id"], names), 0) + 1
    # Every workspace is named, even with 0, so you see the split at a glance.
    for p in profiles.list_profiles():
        by.setdefault(p.get("short_name") or p["name"], 0)
    count = len(sent)
    level = "red" if count >= s["limit"] else "amber" if count >= s["warn_at"] else "normal"
    next_free = min(x["at"] for x in sent) + WINDOW if count >= s["limit"] else None
    return {"count": count, "limit": s["limit"], "warn_at": s["warn_at"], "level": level,
            "by_profile": sorted(by.items()), "next_free": next_free, "sent": sent,
            "untimed": no_time_recorded(conn)}


def at_limit(conn, cfg: dict | None = None, now: datetime | None = None) -> bool:
    return status(conn, cfg, now)["level"] == "red"


def local(when: datetime, now: datetime | None = None) -> str:
    """A UTC time in YOUR computer's time zone: '14:05' today, else 'Thu 31 Dec 14:05'."""
    mine = when.astimezone()
    today = _now(now).astimezone().date()
    return f"{mine:%H:%M}" if mine.date() == today else f"{mine:%a %d %b %H:%M}"


def line(s: dict) -> str:
    """'Connections sent in the last 24 hours: 7 / 20 (Agencies 3 · SaaS 4)'"""
    split = " · ".join(f"{label} {n}" for label, n in s["by_profile"])
    return f"Connections sent in the last 24 hours: {s['count']} / {s['limit']}" + (f" ({split})" if split else "")
