"""Test full builds from a restored snapshot and with informational source drift."""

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
    reason="Licensed snapshot unavailable; public CI runs synthetic science tests",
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
    # Exercise the documented, hash-verified release restore route, not ad hoc copies.
    from p22.snapshot_bundle import export_bundle, restore_bundle

    archive = tmp_path / "reviewed-snapshot.zip"
    export_bundle(archive)
    raw = tmp_path / "input_cache"
    restore_bundle(archive, raw)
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
    html = (tmp_path / "docs/sector/index.html").read_text()
    assert 'id="forecast-evaluation"' in html
    from p22.sector.forecast import ARTIFACTS

    for name in ARTIFACTS:
        assert (tmp_path / "docs/sector/forecast" / name).is_file()

    assert json.loads((output / "snapshot_verification.json").read_text())["passed"]
    assert "Source comparison: 0 changed" in result.stdout
    assert "baseline input files match" in (output / "report/report.tex").read_text()
    # A report built without old auxiliary files must converge to the same PDF.
    from p22.latex import compile_report

    fresh_report = tmp_path / "fresh_report"
    shutil.copytree(output / "report", fresh_report)
    for suffix in ("aux", "out", "toc", "lof", "lot", "pdf", "log"):
        (fresh_report / f"report.{suffix}").unlink(missing_ok=True)
    compile_report(fresh_report)
    assert (fresh_report / "report.pdf").read_bytes() == (
        output / "report/report.pdf"
    ).read_bytes()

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

    # A harmless byte change and an absent legacy auxiliary file must not block
    # the full build. The strict bundle route above still verifies the baseline.
    cpi = next(raw.glob("sector/*/cpi.csv"))
    cpi.write_bytes(cpi.read_bytes() + b"\n")
    (raw / "authors/README.txt").unlink()
    drift = subprocess.run(
        [sys.executable, "-m", "doit"],
        cwd=tmp_path,
        env=env,
        text=True,
        capture_output=True,
    )
    assert drift.returncode == 0, drift.stdout[-12000:] + drift.stderr[-12000:]
    report = json.loads((output / "snapshot_verification.json").read_text())
    assert not report["passed"]
    assert cpi.relative_to(raw).as_posix() in report["changed"]
    assert "authors/README.txt" in report["missing"]
    assert (output / "report/report.pdf").is_file()

    assert "Source comparison: 1 changed, 1 missing" in drift.stdout
    tex = (output / "report/report.tex").read_text()
    assert "1 of " in tex and "baseline files have changed bytes" in tex
    assert "1 baseline files are missing" in tex
    assert "baseline input files match" not in tex
