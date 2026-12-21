"""Reads the pipeline from the database and works out what to do next.

Kept separate from the pages so the logic can be tested without Streamlit.
"""
from datetime import date

from .scoring import score

# What the next step looks like at each stage. {person} and {company} are filled in.
# Every action is something YOU do by hand on LinkedIn; the tool only suggests it.
STAGE_ACTIONS = {
    "Not started": "Follow {person} at {company}",
    "Following": "Comment on a recent post by {person} at {company}",
    "Engaging": "Send {person} at {company} a connection request",
    "Connected": "Send {person} at {company} a short, friendly message",
    "Talking": "Follow up with {person} at {company}",
    "Role discussed": "Follow up with {person} at {company} about the role",
}

PRIORITY_ORDER = {"A": 0, "B": 1, "C": 2}


def load_companies(conn, cfg: dict) -> list[dict]:
    """Every company as a dict, plus its signals, founders and 0-100 score."""
    companies = [dict(r) for r in conn.execute("SELECT * FROM companies")]
    signals = [dict(r) for r in conn.execute("SELECT * FROM signals")]
    founders = [dict(r) for r in conn.execute("SELECT * FROM founders ORDER BY id")]
    for c in companies:
        c["signal_list"] = [s for s in signals if s["company_id"] == c["id"]]
        c["founder_list"] = [f for f in founders if f["company_id"] == c["id"]]
        c["score"] = score(c, c["signal_list"], cfg)
    return companies


def is_due(c: dict, today: str) -> bool:
    """True when a next step date is set, it is today or earlier, and the company is not parked."""
    return bool(c.get("next_step_due")) and c["next_step_due"] <= today and c.get("stage") != "Parked"


def in_conversation(c: dict) -> bool:
    return c.get("stage") in ("Talking", "Role discussed")


def next_best_actions(companies: list[dict], today: str | None = None, limit: int = 8) -> list[dict]:
    """A short to-do list in plain language, most important first.

    1. Follow-ups that are due (oldest first).
    2. Then one step for every other active company, best priority and score first.
    """
    today = today or date.today().isoformat()
    actions = []
    for c in companies:
        stage = c.get("stage") or "Not started"
        if stage not in STAGE_ACTIONS:  # e.g. "Parked": nothing to do
            continue
        founders = c.get("founder_list") or []
        person = founders[0]["name"] if founders else None

        if person:
            text = STAGE_ACTIONS[stage].format(person=person, company=c["name"])
        else:
            text = f"Find the founder of {c['name']}"

        # A short reason shown under the action.
        if is_due(c, today):
            why = f"Follow-up due {c['next_step_due']}"
        elif not c.get("brief"):
            why = f"Tip: run /research {c['name']} first for talking points"
        else:
            why = f"Priority {c.get('priority') or 'C'}, score {c.get('score', 0)}"

        actions.append({
            "company_id": c["id"],
            "company": c["name"],
            "stage": stage,
            "text": text,
            "why": why,
            # Sort key: due items first (by date), then priority, then higher score.
            "_sort": (0 if is_due(c, today) else 1,
                      c["next_step_due"] if is_due(c, today) else "",
                      PRIORITY_ORDER.get(c.get("priority") or "C", 2),
                      -c.get("score", 0)),
        })
    actions.sort(key=lambda a: a["_sort"])
    for a in actions:
        del a["_sort"]
    return actions[:limit]
