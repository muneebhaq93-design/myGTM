"""Reads the signal library (gtm/signal_library.yaml): every signal and source My GTM can
really fetch, with plain descriptions, defaults and the business types each one suits.

  SIGNALS          key -> {name, description, sources, fetcher, fresh_days, points, fits, cost}
  SOURCES          key -> {name, description, key, cost, fetcher, fits, signals}
  BUSINESS_TYPES   key -> label (startup, agency, local, ecommerce, other)
  BUSINESS_WORDS   business type -> words that show it (for the wrong-group check)
  fits(entry, types)  does a signal or source suit any of these business types?
"""
from pathlib import Path

import yaml

LIBRARY_FILE = Path(__file__).with_name("signal_library.yaml")

with open(LIBRARY_FILE, encoding="utf-8") as _f:
    _data = yaml.safe_load(_f)

BUSINESS_TYPES: dict[str, str] = _data["business_types"]
SIGNALS: dict[str, dict] = _data["signals"]
SOURCES: dict[str, dict] = _data["sources"]
BUSINESS_WORDS: dict[str, list[str]] = _data.get("business_type_words") or {}


def fits(entry: dict, business_types: list[str]) -> bool:
    """True if the signal or source suits at least one of the business types."""
    return any(b in entry.get("fits", []) for b in business_types)


def cost(key: str) -> str:
    """What a signal or source costs to use, in plain words ('free', '1 Tavily credit ...')."""
    entry = SIGNALS.get(key) or SOURCES.get(key) or {}
    if entry.get("cost"):
        return entry["cost"]
    paid = [SOURCES[s]["cost"] for s in entry.get("sources", []) if SOURCES[s]["cost"] != "free"]
    return "free" if key in SOURCES or len(paid) < len(entry.get("sources", [])) else paid[0]
