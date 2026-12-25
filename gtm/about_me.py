"""About me: six short fields in the active profile, so ice breakers sound like YOU. Nothing
about any one person is in the code; everything personal comes from here.

  what_i_do     role and background, e.g. "SEO writer for health businesses, 6 years"
  what_i_want   what you want from these people: a job, clients, learning, partners
  topics        topics you can talk about credibly (the ice breakers' angle comes from these)
  stay_away     topics you can't follow up on (Claude is told never to go there)
  proof         things you built or results you got
  tone          casual, friendly, professional, direct...

"Fill with Claude" turns a rough description into these fields; you adjust them before saving.
Only compact() is sent to Claude with the ice breaker request, to keep it short.
"""
import json
import re

from . import claude

FIELDS = {
    "what_i_do": ("What I do", "Role and background, e.g. SEO writer for health businesses, 6 years"),
    "what_i_want": ("What I want from these people", "e.g. a job, clients, learning, partners"),
    "topics": ("Topics I can talk about credibly", "e.g. local SEO, Google reviews, patient emails"),
    "stay_away": ("Stay away from", "Topics you can't follow up on, e.g. dental treatments, tax"),
    "proof": ("Proof points", "Things you built or results, e.g. took a clinic from page 3 to 1"),
    "tone": ("Tone", "casual, friendly, professional, direct..."),
}
LISTS = ("topics", "stay_away", "proof")
TONES = ["casual", "friendly", "professional", "direct"]
MAX_CHARS = 120     # each field (or list item) stays short
MAX_ITEMS = 6


def empty() -> dict:
    return {k: ([] if k in LISTS else "") for k in FIELDS} | {"tone": "casual"}


def _short(text) -> str:
    return " ".join(str(text or "").split())[:MAX_CHARS]


def normalize(value) -> dict:
    """Any saved About me -> the six fields. An older profile's single box of text becomes
    "What I do", so nothing is lost; you can split it on Define ICP (or with Claude)."""
    about = empty()
    if isinstance(value, str):
        about["what_i_do"] = " ".join(value.split())[:400]
        return about
    for k in FIELDS:
        v = (value or {}).get(k)
        if k in LISTS:
            items = v if isinstance(v, list) else [x for x in re.split(r"[;\n]", str(v or ""))]
            about[k] = [_short(x) for x in items if _short(x)][:MAX_ITEMS]
        elif v:
            about[k] = " ".join(str(v).split())[:400] if k == "what_i_do" else _short(v)
    return about


def is_empty(about: dict) -> bool:
    return not any(about.get(k) for k in FIELDS if k != "tone")


def compact(about: dict) -> str:
    """The few lines sent to Claude: only the fields you filled in."""
    about = normalize(about)
    labels = {"what_i_do": "What I do", "what_i_want": "What I want from them", "topics": "Topics I can talk about",
              "stay_away": "Stay away from", "proof": "Proof points", "tone": "Tone"}
    lines = []
    for k, label in labels.items():
        v = "; ".join(about[k]) if k in LISTS else about[k]
        if v:
            lines.append(f"{label}: {v}")
    return "\n".join(lines) or "(not filled in)"


def words(about: dict) -> str:
    """All the About me text as one string (words any ice breaker may use)."""
    about = normalize(about)
    return " ".join(" ".join(about[k]) if k in LISTS else about[k] for k in FIELDS)


def angle_words(about: dict) -> set[str]:
    """Words from your topics and what you want: an ice breaker's angle should share one."""
    about = normalize(about)
    text = " ".join(about["topics"]) + " " + about["what_i_want"]
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) >= 3} - {"and", "the", "for", "with", "from"}


# ---- "Fill with Claude" -----------------------------------------------------------------------

def build_prompt(description: str) -> str:
    return f"""Turn this rough description of a person into six short fields for their networking profile.
Description: \"\"\"{description.strip()}\"\"\"

Reply with ONLY one JSON object:
{{"what_i_do": "role and background, one short line",
  "what_i_want": "what they want from the people they network with (job, clients, learning, partners)",
  "topics": ["3 to 6 topics they can talk about credibly, 1-5 words each"],
  "stay_away": ["2 to 4 topics near their field they could NOT follow up on, 1-5 words each"],
  "proof": ["0 to 3 things they built or results, only if the description says so"],
  "tone": "casual, friendly, professional or direct"}}
Use only what the description says or clearly implies. Never invent results, numbers or employers."""


def parse_reply(text: str) -> dict:
    block = claude.json_block(text)
    if not block:
        raise claude.ClaudeUnavailable("Claude did not answer with the fields. Try again, or fill them in by hand.")
    try:
        return normalize(json.loads(block))
    except ValueError:
        raise claude.ClaudeUnavailable("Claude's answer could not be read. Try again, or fill them in by hand.")


def fill(description: str) -> dict:
    """Rough plain English -> the six fields (one Claude Code call on your own plan)."""
    return parse_reply(claude.ask(build_prompt(description)))
