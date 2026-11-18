"""Build the full submission from no outputs using a copied, verified licensed snapshot."""

import json
import os
import shutil
import subprocess
import sys

import pytest

from p22.common import DATA, ROOT

LOCK = json.loads((ROOT / "config/source_snapshot.json").read_text())["files"]
AVAILABLE = all((DATA / name).exists() for name in LOCK)


@pytest.mark.skipif(
    not AVAILABLE,
    reason="Full licensed snapshot not available; public CI runs synthetic science tests",
)
def test_full_submission_with_fresh_output_and_relocated_data(tmp_path):
    for name in ["src", "config", "docs_src", "assets"]:
        shutil.copytree(
            ROOT / name,
            tmp_path / name,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
    for name in [
        "dodo.py",
        "README.md",
        "chartbook.toml",
        "pyproject.toml",
        "uv.lock",
        ".cruft.json",
    ]:
        shutil.copy2(ROOT / name, tmp_path / name)
    raw = tmp_path / "input_cache"
    for name in LOCK:
        target = raw / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(DATA / name, target)
    # Source query/vintage metadata are not raw numerical inputs but are required
    # to resume the reviewed caches without opening a new authenticated session.
    for path in (DATA / "sector").rglob("*.json"):
        target = raw / path.relative_to(DATA)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "--allow-empty",
            "-qm",
            "fixture",
        ],
        cwd=tmp_path,
        check=True,
    )
    output = tmp_path / "result_cache"
    env = dict(
        os.environ,
        DATA_DIR=str(raw),
        OUTPUT_DIR=str(output),
        PYTHONPATH=str(tmp_path / "src"),
    )
    result = subprocess.run(
        [sys.executable, "-m", "doit"],
        cwd=tmp_path,
        env=env,
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stdout[-12000:] + result.stderr[-12000:]
    assert (output / "sector/filter_counts.csv").is_file()
    assert (output / "report/report.pdf").is_file()
    assert (tmp_path / "docs/sector/index.html").is_file()
    assert json.loads((output / "snapshot_verification.json").read_text())["passed"]
    repeat = subprocess.run(
        [sys.executable, "-m", "doit"],
        cwd=tmp_path,
        env=env,
        text=True,
        capture_output=True,
    )
    assert repeat.returncode == 0, repeat.stdout + repeat.stderr
    assert {line for line in repeat.stdout.splitlines() if line.startswith(".  ")} == {
        ".  snapshot",
        ".  accept",
    }
