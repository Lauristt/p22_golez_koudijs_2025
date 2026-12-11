"""Record and verify the exact generated public-site artifacts, locally or on Pages."""

import argparse
import csv
import hashlib
import io
import json
import subprocess
from functools import lru_cache
from pathlib import Path
from urllib.request import urlopen

from .common import ROOT
from .navigation import verify_navigation
from .sector.er_uncertainty import ARTIFACTS as ER_ARTIFACTS
from .sector.accounting_timing import ARTIFACTS as TIMING_ARTIFACTS
from .sector.forecast_dynamics_review import SITE_FILES as DYNAMICS_FILES
from .sector.forecast_robustness import ARTIFACTS
from .strip_method_comparison import ARTIFACTS as STRIP_ARTIFACTS

TIMING_FILES = [f"sector/accounting_timing/{name}" for name in TIMING_ARTIFACTS]

REQUIRED = [
    "index.html",
    "project_overview.html",
    "sector/index.html",
    "report/report.pdf",
    "review/replication/index.html",
    *[f"review/strip_method_comparison/{name}" for name in STRIP_ARTIFACTS],
    "quality/checks.html",
    "sector/display_comparisons.csv",
    "sector/annual.csv",
    "sector/estimates.csv",
    "sector/comparison.csv",
    *[f"sector/er_uncertainty/{name}" for name in ER_ARTIFACTS],
    "sector/forecast/metrics.csv",
    "sector/forecast/forecasts.csv",
    "sector/forecast/mechanism.csv",
    "sector/forecast/validation.csv",
    "cb/notebooks/lauristt--p22_golez_koudijs_2025/data_tour.html",
    *[f"sector/forecast_robustness/{name}" for name in ARTIFACTS],
    *[f"sector/{name}" for name in DYNAMICS_FILES],
]


def verify(read, expected_commit=None):
    """Reject stale releases, missing sections, empty CSVs or mismatched artifact bytes."""
    read = lru_cache(maxsize=None)(read)
    manifest = json.loads(read("site_release.json"))
    if expected_commit and manifest["source_commit"] != expected_commit:
        raise ValueError("Published source commit does not match the expected revision")
    optional = manifest.get("optional_artifacts", [])
    if optional and set(optional) != set(TIMING_FILES):
        raise ValueError(
            "Optional accounting-timing release must contain its complete artifact set"
        )
    for name in [*REQUIRED, *optional]:
        data = read(name)
        if hashlib.sha256(data).hexdigest() != manifest["artifacts"].get(name):
            raise ValueError(f"Missing or mismatched artifact hash: {name}")
        if name.endswith(".csv"):
            rows = csv.reader(io.StringIO(data.decode("utf-8")))
            if not next(rows, None) or (name in REQUIRED and not next(rows, None)):
                raise ValueError(f"Empty CSV: {name}")
        if name.endswith(".pdf") and not data.startswith(b"%PDF"):
            raise ValueError(f"Invalid PDF: {name}")
        if name == "sector/index.html":
            for anchor in [
                "comparison",
                "er-uncertainty",
                "industry",
                "forecast-evaluation",
                "forecast-robustness",
                "forecast-dynamics",
            ]:
                if f'id="{anchor}"'.encode() not in data:
                    raise ValueError(f"Missing dashboard section: {anchor}")
    verify_navigation(read)
    return manifest


def build_manifest(site=ROOT / "docs"):
    """Generate deterministic source and content provenance after all site copies finish."""
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    dirty = subprocess.run(["git", "diff", "--quiet", "HEAD"], cwd=ROOT).returncode
    if dirty not in [0, 1]:
        raise RuntimeError("Cannot inspect source-tree state")
    optional = (
        TIMING_FILES
        if (site / "sector/accounting_timing/manifest.json").exists()
        else []
    )
    manifest = {
        "source_commit": revision,
        "tracked_worktree_changes": bool(dirty),
        "optional_artifacts": optional,
        "artifacts": {
            name: hashlib.sha256((site / name).read_bytes()).hexdigest()
            for name in [*REQUIRED, *optional]
        },
    }
    (site / "site_release.json").write_text(json.dumps(manifest, indent=2) + "\n")
    verify(lambda name: (site / name).read_bytes(), revision)


def main():
    """Check local build by default, or deployed Pages with an optional expected SHA."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", help="Published site root URL")
    parser.add_argument("--site", type=Path, default=ROOT / "docs")
    parser.add_argument("--expected-commit")
    args = parser.parse_args()

    def read(name):
        if args.url:
            with urlopen(args.url.rstrip("/") + "/" + name, timeout=30) as response:
                return response.read()
        return (args.site / name).read_bytes()

    result = verify(read, args.expected_commit)
    print(f"Verified {len(REQUIRED)} site artifacts from {result['source_commit']}")


if __name__ == "__main__":
    main()
