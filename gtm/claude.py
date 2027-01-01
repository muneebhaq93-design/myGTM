"""One way to ask Claude Code (`claude -p`, on your own Claude plan, no API key).

Used by the Define ICP page (plain English -> filters) and the ice breakers. Only ever runs
when you press a button. If Claude Code is missing, your usage limit is reached or it gives
no answer, ClaudeUnavailable says so in plain words ("try again later")."""
import re
import shutil
import subprocess

TIMEOUT = 240   # seconds
LIMIT_WORDS = re.compile(r"usage limit|limit reached|rate limit|quota|too many requests|try again later", re.I)


class ClaudeUnavailable(Exception):
    """Plain message for the page: not installed, usage limit reached, or no usable answer."""


def ask(prompt: str, tools: list[str] | None = None) -> str:
    """Send the prompt to `claude -p` (on stdin) and return its answer as text.
    tools: Claude Code tools it may use for this one answer, e.g. ["WebSearch"] (none otherwise).
    In demo mode the answer is a made-up one (gtm/offline.py): the real Claude is never used."""
    from . import config
    if config.DEMO:
        from .offline import demo_answer
        return demo_answer(prompt, tools)
    exe = shutil.which("claude")
    if not exe:
        raise ClaudeUnavailable("Claude Code is not installed on this computer (see the Setup page).")
    args = [exe, "-p", "--output-format", "text"] + (["--allowedTools", ",".join(tools)] if tools else [])
    try:
        out = subprocess.run(args, input=prompt,
                             capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise ClaudeUnavailable("Claude took too long. Try again later.")
    reply = (out.stdout or "") + (out.stderr or "")
    if LIMIT_WORDS.search(reply) and "{" not in (out.stdout or ""):
        raise ClaudeUnavailable("Your Claude usage limit is reached. Try again later.")
    if out.returncode != 0 and "{" not in (out.stdout or ""):
        raise ClaudeUnavailable(f"Claude Code could not answer ({reply.strip()[:150]}). Try again later.")
    return out.stdout or ""


def json_block(text: str) -> str | None:
    """The {...} part of an answer (Claude sometimes adds a sentence around it)."""
    m = re.search(r"\{.*\}", text or "", re.S)
    return m.group(0) if m else None
