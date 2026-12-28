import os
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config.yaml"

# Demo mode (python -m gtm demo sets MYGTM_DEMO=1): the app uses a made-up database, the example
# profile and an empty .env, all in data/demo/run/. Your real data/pipeline.db is never opened.
DEMO = os.environ.get("MYGTM_DEMO") == "1"
DEMO_DIR = ROOT / "data" / "demo"        # the made-up dataset (CSV files, shared on GitHub)
DEMO_RUN = DEMO_DIR / "run"              # the demo database built from it (git ignores it)


def load_config(path: Path | str = DEFAULT_CONFIG) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}
