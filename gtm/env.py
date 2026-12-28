"""Free API keys from the .env file in the project folder (git ignores it, so keys are
never committed). See .env.example for the names. A missing key just skips that source."""
import os

from .config import DEMO, DEMO_RUN, ROOT

ENV_FILE = DEMO_RUN / ".env" if DEMO else ROOT / ".env"   # demo mode: an empty one, no keys


def key(name: str) -> str:
    """The value for NAME from the environment or .env, or '' if it is not set."""
    if os.environ.get(name):
        return os.environ[name].strip()
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if k.strip() == name:
                    return v.strip().strip('"').strip("'")
    return ""


EXAMPLE_FILE = ROOT / ".env.example"


def save(values: dict[str, str], path=None) -> list[str]:
    """Write keys into .env (the Setup page uses this). Only the names given are changed; an
    empty value leaves the saved one as it is. Comments and other lines are kept. A new .env
    starts as a copy of .env.example. Returns the names that were saved (never the values)."""
    from pathlib import Path
    path = Path(path or ENV_FILE)
    if path.exists():
        lines = path.read_text(encoding="utf-8").splitlines()
    else:
        lines = EXAMPLE_FILE.read_text(encoding="utf-8").splitlines() if EXAMPLE_FILE.exists() else []
    saved = []
    for name, value in values.items():
        value = (value or "").strip().replace("\n", "")
        if not value:
            continue
        line = f"{name}={value}"
        for i, old in enumerate(lines):
            if old.split("=", 1)[0].strip() == name and not old.lstrip().startswith("#"):
                lines[i] = line
                break
        else:
            lines.append(line)
        saved.append(name)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return saved


def is_set(name: str) -> bool:
    return bool(key(name))
