"""Test full builds from a restored snapshot and with informational source drift."""

import json
import os
import shutil
import subprocess
import sys

import pytest

from p22.common import DATA, ROOT
from p22.snapshot import compare

LOCK = json.loads((ROOT / "config/source_snapshot.json").read_text())["files"]
AVAILABLE = all((DATA / name).exists() for name in LOCK if name != "authors/README.txt")


@pytest.mark.skipif(
    not AVAILABLE,
    reason="Licensed snapshot unavailable; public CI runs synthetic science tests",
)
@pytest.mark.parametrize(
    "mode",
    [
        "available",
        pytest.param(
            "reviewed_snapshot",
            marks=pytest.mark.skipif(
                os.environ.get("P22_TEST_REVIEWED_SNAPSHOT") != "1",
                reason="Set P22_TEST_REVIEWED_SNAPSHOT=1 for strict reviewed replay",
            ),
        ),
    ],
)
def test_full_submission_with_fresh_output_and_relocated_data(tmp_path, mode):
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
    if mode == "reviewed_snapshot":
        # Explicit replay remains strict: revisions or corruption must fail.
        from p22.snapshot_bundle import export_bundle, restore_bundle

        archive = tmp_path / "reviewed-snapshot.zip"
        export_bundle(archive)
        restore_bundle(archive, raw)
    else:
        # Rebuild from available raw caches, including their query metadata.
        # Never copy cleaned outputs, credentials or the original .env.
        for directory in ["authors", "goyal", "wrds", "sector"]:
            shutil.copytree(DATA / directory, raw / directory)
        # Exercise drift BEFORE the initial build, the previously failing case.
        cpi = next(raw.glob("sector/*/cpi.csv"))
        cpi.write_bytes(cpi.read_bytes() + b"\n")
        (raw / "authors/README.txt").unlink(missing_ok=True)
    expected = compare(raw, announce=False)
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

    comparison = json.loads((output / "snapshot_verification.json").read_text())
    for key in ["passed", "changed", "missing", "unexpected"]:
        assert comparison[key] == expected[key]
    tex = (output / "report/report.tex").read_text()
    if mode == "reviewed_snapshot":
        assert comparison["passed"]
        assert "baseline input files match" in tex
    else:
        assert cpi.relative_to(raw).as_posix() in comparison["changed"]
        assert "authors/README.txt" in comparison["missing"]
        assert "baseline files have changed bytes" in tex
        assert "baseline input files match" not in tex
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
