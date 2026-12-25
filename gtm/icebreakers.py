"""Ice breakers for ONE person (Step 5). Only when you press the button, never in bulk.

  1. research.gather(): the public facts (saved signals, company pages, up to 3 Tavily
     searches), saved so pressing again costs nothing.
  2. One `claude -p` call on your own plan, with the rules in .claude/commands/icebreaker.md
     (the same file is the /icebreaker command if you use Claude Code yourself). Claude gets a
     numbered list of real facts (F1, F2...) and must name the one fact each line uses.
  3. Plain code checks the answer: a line that names no real fact, uses a number or a name
     that is not in the fact it cites, a connection note of 300 characters or more, flattery,
     a pitch, a job request or "I came across your profile" is dropped. The source shown is
     always OUR saved source for that fact, never Claude's.
Each fact is marked "by them" (their own post, interview, talk, site) or "about them"
(someone else's post, an article, a signal); "by them" facts come first and are preferred.
  4. Saved in the icebreakers table, each with its fact, source and the date written. You tick
     "Used" when you use one.
"""
import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from . import about_me, claude, profiles, research
from .config import ROOT

RULES_FILE = ROOT / ".claude" / "commands" / "icebreaker.md"
KINDS = {"comment": "Comment on a post", "connection_note": "Connection note", "question": "Question"}
NOTE_LIMIT = 300   # LinkedIn connection notes must stay under 300 characters
SOURCE_LABELS = {"signal": "Saved signal", "company_pages": "Company website", "tavily": "Tavily search",
                 "linkedin_snippet": "LinkedIn search snippet", "pasted": "Pasted by you", "role": "Saved role",
                 "company": "Saved company info"}
# Plain-code safety net for the rules (Claude is told the same; this catches slips).
NOT_ALLOWED = {
    "flattery": r"\b(amazing|incredible|impressive|inspiring|brilliant|genius|huge fan|love your (work|content))\b",
    "a pitch": r"\b(our services|book a call|quick call|hop on a call|demo|discount|i can help you|we help companies)\b",
    "a job request": r"\b(hire me|hiring me|open (roles|positions)|any (roles|openings|positions)|job opening|refer me|"
                     r"referral|looking for (a|my next) (job|role))\b",
    "a stock opener": r"came across your (profile|page)|hope this (message )?finds you",
}
GOAL_HINTS = {
    "job_seeker": "The sender is a job seeker building relationships. They must never ask for a job or a referral.",
    "service_provider": "The sender offers a service. They must never pitch it; just start a real conversation.",
    "writer_creator": "The sender is a writer or creator. Connect over ideas and their work, never ask for anything.",
    "custom": "Start a real conversation; never ask for anything.",
}


@dataclass
class Written:
    cares_about: list[dict] = field(default_factory=list)
    icebreakers: list[dict] = field(default_factory=list)
    thin: str = ""
    dropped: list[str] = field(default_factory=list)   # lines plain code removed, and why
    facts: list[dict] = field(default_factory=list)


# ---- The facts Claude may use ------------------------------------------------------------------

def _words(text: str) -> str:
    return " " + " ".join(re.findall(r"[a-z0-9]+", (text or "").lower())) + " "


def by_them(fact_source: str, kind: str, title: str, url: str, name: str) -> bool:
    """True if the fact is the person's OWN words (plain rules, from what was saved):
      - something you pasted (e.g. their LinkedIn post)
      - a LinkedIn snippet whose author is them ("... | Jane Doe | 12 comments") or their profile
        ("Jane Doe - Acme | LinkedIn")
      - an interview, podcast or talk with their name in its title
      - their personal site (their first and last name in the web address)
    Everything else (other people's posts, articles, signals, company info) is "about them"."""
    first, last = name.lower().split()[0], name.lower().split()[-1]
    t = (title or "").strip()
    if fact_source == "pasted":
        return True
    if fact_source == "linkedin_snippet":
        parts = [x.strip().lower() for x in re.split(r"\s+\|\s+", t)]
        author = parts[1] if len(parts) >= 2 else ""
        return t.lower().startswith(name.lower() + " - ") or author.startswith(name.lower())
    if fact_source == "tavily":
        host = re.sub(r"^https?://(www\.)?", "", (url or "").lower()).split("/")[0]
        if first in host and last in host:
            return True
        return kind in ("interview", "podcast", "talk") and name.lower() in t.lower()
    return False


def _numbers(text: str) -> set[str]:
    """'$9.50, 1,000 users, 23K' -> {'9.50', '1000', '23k'} (commas and $ removed)."""
    return {n.replace(",", "").lower() for n in re.findall(r"\d[\d,]*(?:\.\d+)?[kKmMbB]?(?![a-zA-Z])", text or "")}


NAME_OK = {"i", "hi", "hey", "congrats", "curious", "saw", "loved", "nice", "quick", "how", "what", "why", "when",
           "where", "which", "who", "is", "are", "was", "do", "does", "did", "your", "you", "the", "a", "an", "on",
           "in", "and", "or", "but", "so", "if", "that", "this", "it", "its", "my", "we", "our", "linkedin",
           "ceo", "founder", "co", "inc", "ltd", "llc"}


def unsupported(line: str, fact_text: str, allowed: str = "") -> list[str]:
    """Numbers and names in an ice breaker that its cited fact does not contain (plain code).
    `allowed` = words that may always appear (the person's and company's names, your About me)."""
    have = _words(fact_text + " " + allowed)
    missing = [n for n in _numbers(line) if n not in _numbers(fact_text) and f" {n} " not in have]
    # Names: capitalised words that are not at the start of a sentence.
    for m in re.finditer(r"(?<![.!?:]\s)(?<!^)\b([A-Z][a-zA-Z0-9]+(?:[-.][A-Za-z0-9]+)*)", line):
        word = m.group(1)
        if word.lower() in NAME_OK or f" {word.lower()} " in have or _words(word).strip() in have:
            continue
        if all(f" {w} " in have for w in _words(word).split()):
            continue
        missing.append(word)
    return missing


def facts_for(conn, person_id: int) -> list[dict]:
    """Every real fact about the person and their company, numbered F1, F2... Each keeps OUR
    source link and date, so what is shown never depends on Claude."""
    p = dict(conn.execute("SELECT p.*, c.name AS company, c.what_they_do FROM people p "
                          "JOIN companies c ON c.id = p.company_id WHERE p.id = ?", (person_id,)).fetchone())
    facts = []

    def add(text, url, when, source, kind="", title=""):
        facts.append({"text": " ".join(str(text).split())[:500], "url": url or "", "date": when or "",
                      "source": source, "kind": kind,
                      "by_them": by_them(source, kind, title or str(text), url, p["name"])})

    if p["role"]:
        add(f"{p['name']} is {p['role']} at {p['company']}.", "", "", "role")
    if p["what_they_do"]:
        add(f"What {p['company']} does: {p['what_they_do']}", "", "", "company")
    for s in conn.execute("SELECT * FROM signals WHERE company_id = ? ORDER BY signal_date DESC LIMIT 8",
                          (p["company_id"],)):
        add(f"{s['title']}" + (f" ({s['detail']})" if s["detail"] else ""), s["url"], s["signal_date"], "signal", s["kind"])
    for r in research.saved(conn, person_id)[:20]:
        add(f"[{r['kind']}] {r['title']}" + (f": {r['detail']}" if r["detail"] else ""), r["url"], r["info_date"],
            r["source"], r["kind"], r["title"])
    if (p["pasted_linkedin_text"] or "").strip():
        add(p["pasted_linkedin_text"].strip()[:1500], "", "", "pasted", "post")
    # Their own words first ("by them"), then the rest; then number them F1, F2...
    facts.sort(key=lambda f: not f["by_them"])
    for i, f in enumerate(facts, 1):
        f["id"] = f"F{i}"
    return facts


def build_prompt(conn, person_id: int, facts: list[dict], profile: dict | None = None) -> str:
    profile = profile or profiles.active()
    p = conn.execute("SELECT p.name, p.role, c.name AS company FROM people p JOIN companies c ON c.id = p.company_id "
                     "WHERE p.id = ?", (person_id,)).fetchone()
    rules = RULES_FILE.read_text(encoding="utf-8").split("---", 2)[-1].strip()
    lines = "\n".join(f"{f['id']} ({'BY THEM' if f['by_them'] else 'ABOUT THEM'}, "
                      f"{SOURCE_LABELS.get(f['source'], f['source'])}"
                      + (f", {f['date']}" if f["date"] else "") + f"): {f['text']}" for f in facts)
    details = (f"Sender's goal: {profiles.PRESETS[profile['goal']]['label']}. {GOAL_HINTS[profile['goal']]}\n"
               f"Sender's About me:\n{about_me.compact(profile.get('about_me'))}\n\n"
               f"Person: {p['name']}, {p['role'] or 'role unknown'} at {p['company']}\n\n"
               f"Facts:\n{lines or '(none)'}")
    return rules.replace("$ARGUMENTS", details)


# ---- Checking Claude's answer ------------------------------------------------------------------

def problem_with(text: str, kind: str) -> str | None:
    """Why a line breaks the rules (plain code), or None."""
    if kind == "connection_note" and len(text) >= NOTE_LIMIT:
        return f"connection note is {len(text)} characters (must be under {NOTE_LIMIT})"
    for why, pattern in NOT_ALLOWED.items():
        if re.search(pattern, text, re.I):
            return why
    return None


def parse_reply(text: str, facts: list[dict], allowed: str = "", about: dict | None = None) -> Written:
    """Claude's answer -> checked lines. `allowed`: words any line may use (names, About me).
    `about`: the sender's About me (stay-away topics are dropped, the angle is checked)."""
    about = about_me.normalize(about or {})
    block = claude.json_block(text)
    if not block:
        raise claude.ClaudeUnavailable("Claude did not answer with ice breakers. Try again.")
    try:
        data = json.loads(block)
    except ValueError:
        raise claude.ClaudeUnavailable("Claude's answer could not be read. Try again.")
    by_id = {f["id"]: f for f in facts}
    out = Written(facts=facts, thin=" ".join(str(data.get("thin") or "").split())[:300])
    for item in (data.get("cares_about") or [])[:5]:
        fact = by_id.get(str((item or {}).get("fact")))
        bullet = " ".join(str((item or {}).get("text") or "").split())
        if fact and bullet:
            out.cares_about.append({"text": bullet[:200], "fact": fact})
        elif bullet:
            out.dropped.append(f"'{bullet[:60]}': names no real fact")
    for item in data.get("icebreakers") or []:
        kind, line = (item or {}).get("kind"), " ".join(str((item or {}).get("text") or "").split())
        fact = by_id.get(str((item or {}).get("fact")))
        if kind not in KINDS or not line:
            continue
        why = "names no real fact" if not fact else problem_with(line, kind)
        if not why:
            off = [t for t in about["stay_away"]
                   if re.search(r"(?<![a-z])" + re.escape(t.lower()) + r"(?![a-z])", line.lower())]
            why = f"touches a stay-away topic ({', '.join(off)})" if off else None
        if not why:
            extra = unsupported(line, fact["text"], allowed)
            why = f"uses {', '.join(extra)}, which its fact ({fact['id']}) does not say" if extra else None
        if why:
            out.dropped.append(f"'{line[:60]}…': {why}")
        elif len(out.icebreakers) < 5:
            out.icebreakers.append({"kind": kind, "text": line, "fact": fact,
                                    "angle": " ".join(str((item or {}).get("angle") or "").split())[:120]})
    mine = about_me.angle_words(about)
    connects = [i for i in out.icebreakers
                if i["angle"] and (not mine or mine & set(re.findall(r"[a-z0-9]+", i["angle"].lower())))]
    if out.icebreakers and not connects:
        out.dropped.append("none of the ice breakers connects to your topics or what you want (About me)")
    if len(out.icebreakers) < 3 and not out.thin:
        out.thin = f"Only {len(out.icebreakers)} ice breaker(s): the public facts about this person are thin."
    return out


# ---- Saving and reading ---------------------------------------------------------------------------

def save(conn, person_id: int, w: Written, today: str) -> None:
    """Replace this person's ice breakers with the new ones."""
    conn.execute("DELETE FROM icebreakers WHERE person_id = ?", (person_id,))
    rows = [("cares_about", c["text"], c["fact"]) for c in w.cares_about] + \
           [(i["kind"], i["text"], i["fact"]) for i in w.icebreakers]
    if w.thin:
        rows.append(("thin", w.thin, None))
    for kind, text, fact in rows:
        conn.execute("INSERT INTO icebreakers (person_id, kind, text, fact, source_url, source_label, written_on) "
                     "VALUES (?,?,?,?,?,?,?)",
                     (person_id, kind, text, fact["text"][:500] if fact else None, fact["url"] if fact else "",
                      (("By them · " if fact["by_them"] else "About them · ")
                       + SOURCE_LABELS.get(fact["source"], fact["source"]) + (f", {fact['date']}" if fact["date"] else ""))
                      if fact else "", today))
    conn.execute("UPDATE people SET icebreakers_on = ? WHERE id = ?", (today, person_id))
    conn.commit()


def saved(conn, person_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM icebreakers WHERE person_id = ? ORDER BY id", (person_id,))]


def set_used(conn, icebreaker_id: int, used: bool) -> None:
    conn.execute("UPDATE icebreakers SET used = ? WHERE id = ?", (int(used), icebreaker_id))
    conn.commit()


def sources_summary(conn, person_id: int) -> str:
    """Where the facts came from, in one line: '3 saved signals, 2 company pages, 4 Tavily results'."""
    counts = {}
    for f in facts_for(conn, person_id):
        label = SOURCE_LABELS.get(f["source"], f["source"])
        counts[label] = counts.get(label, 0) + 1
    return ", ".join(f"{n} × {label}" for label, n in counts.items()) or "no facts yet"


# ---- The whole thing: one press ------------------------------------------------------------------

def write(conn, person_id: int, http=None, tavily_on: bool = True, refresh: bool = False,
          today: str | None = None) -> tuple[Written, research.Gathered]:
    """Gather (or reuse) the facts, ask Claude once, check and save. Raises
    claude.ClaudeUnavailable ("try again later") without changing anything saved before."""
    today = today or date.today().isoformat()
    gathered = research.gather(conn, person_id, http, tavily_on, refresh, today)
    facts = facts_for(conn, person_id)
    if not facts:
        w = Written(thin="No public facts found yet, so no ice breakers were written (nothing is invented).")
        save(conn, person_id, w, today)
        return w, gathered
    p = conn.execute("SELECT p.name, c.name AS company FROM people p JOIN companies c ON c.id = p.company_id "
                     "WHERE p.id = ?", (person_id,)).fetchone()
    profile = profiles.active()
    allowed = f"{p['name']} {p['company']} {about_me.words(profile.get('about_me'))}"
    w = parse_reply(claude.ask(build_prompt(conn, person_id, facts, profile)), facts, allowed, profile.get("about_me"))
    save(conn, person_id, w, today)
    return w, gathered
