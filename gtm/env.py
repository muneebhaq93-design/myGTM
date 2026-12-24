"""Free API keys from the .env file in the project folder (git ignores it, so keys are
never committed). See .env.example for the names. A missing key just skips that source."""
import os

from .config import ROOT

ENV_FILE = ROOT / ".env"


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
