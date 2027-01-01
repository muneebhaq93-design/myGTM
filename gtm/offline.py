"""Demo mode's made-up internet and made-up Claude: nothing goes online, the real Claude is never used.

In demo mode (python -m gtm demo, MYGTM_DEMO=1):
  - web.session() is a DemoWeb: every page My GTM asks for comes from data/demo/web.yaml (a list of
    made-up addresses and the page each one shows, all on example.com sites). Anything else is a
    404, so a demo never reaches a real site.
  - claude.ask() answers from data/demo/claude.yaml: the first prepared answer whose "match" text
    is in the request (Discover sources, reading a made-up list). Anything else gets "no made-up
    answer for this in demo mode".
Dates in the pages are written as {{date-5}} (5 days ago, as 2026/12/26) or {{iso-5}}
(2026-12-26), so the demo always looks fresh.
"""
import json
import re
from datetime import date, timedelta
from pathlib import Path

import yaml

from .config import DEMO_DIR


def _dates(text: str, today: date | None = None) -> str:
    today = today or date.today()
    day = lambda n: today - timedelta(days=int(n))
    text = re.sub(r"\{\{date-(\d+)\}\}", lambda m: day(m.group(1)).strftime("%Y/%m/%d"), text)
    return re.sub(r"\{\{iso-(\d+)\}\}", lambda m: day(m.group(1)).isoformat(), text)


class Page:
    def __init__(self, url: str, text: str, status: int, kind: str):
        self.url, self.text, self.status_code, self.ok = url, text, status, status == 200
        self.headers = {"content-type": kind}

    def json(self):
        return json.loads(self.text)

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(f"{self.status_code} for {self.url} (demo mode: a made-up page that is not there)")


class DemoWeb:
    """A pretend web session for demo mode: pages from data/demo/web.yaml, never the internet."""

    def __init__(self, data_dir: Path | str = DEMO_DIR, today: date | None = None):
        with open(Path(data_dir) / "web.yaml", encoding="utf-8") as f:
            self.pages = {self._key(k): v for k, v in (yaml.safe_load(f) or {}).get("pages", {}).items()}
        self.data_dir, self.today, self.asked = Path(data_dir), today, []
        self.headers = {}

    @staticmethod
    def _key(url: str) -> str:
        return url.strip().rstrip("/").replace("://www.", "://")

    def get(self, url, **kw):
        self.asked.append(url)
        page = self.pages.get(self._key(url))
        if page is None:
            return Page(url, "", 404, "text/html")
        if isinstance(page, dict) and page.get("file"):
            text = (self.data_dir / "web" / page["file"]).read_text(encoding="utf-8")
        else:
            text = page if isinstance(page, str) else page.get("text", "")
        kind = "text/plain" if url.endswith(".txt") else "text/html"
        return Page(url, _dates(text, self.today), 200, kind)

    def post(self, url, **kw):
        return Page(url, "", 404, "application/json")


def demo_answer(prompt: str, tools: list[str] | None = None, data_dir: Path | str = DEMO_DIR) -> str:
    """Claude's made-up answer for this request (data/demo/claude.yaml), as Claude would give it."""
    from .claude import ClaudeUnavailable
    with open(Path(data_dir) / "claude.yaml", encoding="utf-8") as f:
        answers = yaml.safe_load(f) or []
    for a in answers:
        if all(m in prompt for m in ([a["match"]] if isinstance(a["match"], str) else a["match"])):
            return json.dumps(a["answer"])
    raise ClaudeUnavailable("Demo mode: there is no made-up Claude answer for this (the dental demo profile has them). "
                            "Nothing is sent to Claude in demo mode.")
