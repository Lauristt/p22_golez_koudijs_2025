"""Catch incomplete or stale publication without contacting Pages or licensed sources."""

import hashlib
import json

import pandas as pd
import pytest

from p22.navigation import NAVIGATION
from p22.sector.robustness_review import robustness_section
from p22.site_release import REQUIRED, TIMING_FILES, verify


def release():
    """Small complete public release with readable results and anchored navigation."""
    files = {}
    for name in REQUIRED:
        files[name] = b"a,b\n1,2\n" if name.endswith(".csv") else b"{}"
    files["report/report.pdf"] = b"%PDF-1.4\n"
    files["sector/index.html"] = b"".join(
        f'<section id="{name}"></section>'.encode()
        for name in [
            "comparison",
            "er-uncertainty",
            "industry",
            "forecast-evaluation",
            "forecast-robustness",
            "forecast-dynamics",
        ]
    )
    for page, links in NAVIGATION.items():
        files[page] = (
            '<nav id="research-results">'
            + "".join(f'<a href="{href}">Result</a>' for href in sorted(links))
            + "</nav>"
        ).encode()
    seal(files)
    return files


def seal(files):
    """Rehash the fixture to distinguish structural checks from byte-integrity checks."""
    files["site_release.json"] = json.dumps(
        {
            "source_commit": "abc123",
            "artifacts": {n: hashlib.sha256(files[n]).hexdigest() for n in REQUIRED},
        }
    ).encode()


def test_publication_verifies_source_and_detects_stale_bytes():
    files = release()
    assert verify(files.__getitem__, "abc123")["source_commit"] == "abc123"
    with pytest.raises(ValueError, match="revision"):
        verify(files.__getitem__, "different")
    files["sector/forecast/metrics.csv"] += b"3,4\n"
    with pytest.raises(ValueError, match="hash"):
        verify(files.__getitem__)


def timing_release():
    """Add the optional experiment, including a legitimately empty forecast ledger."""
    files = release()
    for name in TIMING_FILES:
        files[name] = (
            b"status\nno_estimable_forecasts\n" if name.endswith(".csv") else b"{}"
        )
    files["sector/accounting_timing/forecast_ledger.csv"] = (
        b"model,target_year,forecast\n"
    )
    manifest = json.loads(files["site_release.json"])
    manifest["optional_artifacts"] = list(TIMING_FILES)
    manifest["artifacts"].update(
        {name: hashlib.sha256(files[name]).hexdigest() for name in TIMING_FILES}
    )
    files["site_release.json"] = json.dumps(manifest).encode()
    return files


def test_optional_timing_release_verifies_every_hash_and_allows_header_only_ledger():
    files = timing_release()
    assert set(verify(files.__getitem__)["optional_artifacts"]) == set(TIMING_FILES)
    files["sector/accounting_timing/er_timing_change.csv"] += b"changed_result\n"
    with pytest.raises(ValueError, match="hash"):
        verify(files.__getitem__)


def test_optional_timing_release_rejects_partial_artifact_declaration():
    files = timing_release()
    manifest = json.loads(files["site_release.json"])
    manifest["optional_artifacts"].remove("sector/accounting_timing/forecast_audit.csv")
    files["site_release.json"] = json.dumps(manifest).encode()
    with pytest.raises(ValueError, match="complete artifact set"):
        verify(files.__getitem__)


@pytest.mark.parametrize(
    "defect", ["empty_csv", "missing_section", "invalid_pdf", "homepage"]
)
def test_matching_hashes_do_not_excuse_missing_exhibits(defect):
    files = release()
    if defect == "empty_csv":
        files["sector/forecast_robustness/clark_west.csv"] = b"a,b\n"
    elif defect == "missing_section":
        files["sector/index.html"] = files["sector/index.html"].replace(
            b"forecast-robustness", b"absent"
        )
    elif defect == "invalid_pdf":
        files["report/report.pdf"] = b"not a report"
    else:
        files["index.html"] = b"pipeline description only"
    seal(files)
    with pytest.raises(ValueError):
        verify(files.__getitem__)


def test_robustness_html_reads_outputs_and_links_full_evidence(tmp_path):
    names = ["summary", "clark_west", "restricted", "economic_value", "start_years"]
    for name in names:
        pd.DataFrame({"result": [123.456]}).to_csv(
            tmp_path / f"{name}.csv", index=False
        )
    html = robustness_section(lambda frame: frame.to_html(index=False), tmp_path)
    assert html.count("123.456") == 5
    for name in names:
        assert f"forecast_robustness/{name}.csv" in html
    assert "Transaction costs are excluded" in html
    assert "December CPI is released after year-end" in html
