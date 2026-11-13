"""Paths, settings and provenance for the local replication pipeline."""

import hashlib
import json
from pathlib import Path

from settings import config

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(config("DATA_DIR"))
RAW = DATA / "authors" / "original"
CLEAN = DATA / "clean"
OUT = Path(config("OUTPUT_DIR")) / "replication"
CONFIG_PATH = ROOT / "config" / "replication.json"


def settings():
    """Load explicit estimation settings plus the committed update horizon.

    ``baseline_end_year`` (config/replication.json) is the paper's own sample end
    and never moves, so the replication stays comparable to the published tables.
    ``update_end_year`` comes from END_DATE in src/settings.py and controls the
    separately labelled update exhibits.
    """
    cfg = json.loads(CONFIG_PATH.read_text())
    cfg["update_end_year"] = config("END_DATE").year
    if cfg["update_end_year"] < cfg["baseline_end_year"]:
        raise ValueError("END_DATE must not precede the paper's 2022 sample end")
    return cfg


def sha256(path):
    """Hash file contents, not modification times."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, data):
    """Write readable structured metadata, rejecting invalid JSON numbers."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
