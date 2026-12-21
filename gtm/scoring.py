"""A simple, explainable score so the dashboard can sort the list. 0-100."""
import re
from datetime import date


def _size_points(team_size: str | None, sweet: list[int], max_size: int) -> int:
    nums = [int(n) for n in re.findall(r"\d+", team_size or "")]
    if not nums:
        return 10  # unknown: neutral
    n = max(nums) if len(nums) > 1 else nums[0]
    lo, hi = sweet
    if lo <= n <= hi:
        return 25
    if n <= max_size:
        return 15
    return 0


def score(company: dict, signals: list[dict], cfg: dict) -> int:
    pts = 0
    kinds = {s["kind"] for s in signals}
    if "hiring" in kinds:
        pts += 30
    if "funding" in kinds:
        pts += 20
    remote = (company.get("remote_fit") or "").lower()
    if "international" in remote or "offshore" in remote:
        pts += 20
    elif "remote" in remote:
        pts += 8
    pts += _size_points(company.get("team_size"), cfg.get("size_sweet_spot", [20, 30]),
                        cfg.get("size_max", 100))
    # Recency: a signal in the last 45 days is worth more
    today = date.today()
    for s in signals:
        try:
            d = date.fromisoformat((s.get("signal_date") or "")[:10])
        except ValueError:
            continue
        if (today - d).days <= 45:
            pts += 5
            break
    return min(pts, 100)
