"""Verify fail-closed source locks across relocated machines and changed data."""

import json

import pytest

from p22.snapshot import candidate, compare, inventory, verify


def test_snapshot_relocation_and_mutation(tmp_path):
    data = tmp_path / "machine_a"
    (data / "goyal").mkdir(parents=True)
    (data / "goyal/observations.csv").write_text("year,value\n2025,1\n")
    lock = tmp_path / "lock.json"
    lock.write_text(json.dumps({"files": inventory(data)}))
    import shutil

    relocated = tmp_path / "machine_b"
    shutil.copytree(data, relocated)
    assert verify(relocated, lock)["passed"]
    (relocated / "goyal/observations.csv").write_text("year,value\n2025,2\n")
    with pytest.raises(ValueError, match="snapshot mismatch"):
        verify(relocated, lock)
    (relocated / "goyal/observations.csv").unlink()
    with pytest.raises(ValueError, match="missing"):
        verify(relocated, lock)


def test_new_input_requires_explicit_snapshot_review(tmp_path):
    (tmp_path / "goyal").mkdir()
    lock = tmp_path / "lock.json"
    lock.write_text(json.dumps({"files": {}}))
    (tmp_path / "goyal/new.csv").write_text("value\n1\n")
    with pytest.raises(ValueError, match="snapshot mismatch"):
        verify(tmp_path, lock)
    target = tmp_path / "candidate.json"
    candidate(target, tmp_path)
    assert verify(tmp_path, target)["passed"]


def test_comparison_reports_drift_and_missing_baseline_without_blocking(tmp_path):
    data = tmp_path / "data"
    (data / "goyal").mkdir(parents=True)
    source = data / "goyal/observations.csv"
    source.write_text("value\n1\n")
    lock = tmp_path / "lock.json"
    baseline = {"files": {**inventory(data), "authors/README.txt": "unavailable"}}
    lock.write_text(json.dumps(baseline))
    source.write_text("value\n2\n")
    (data / "goyal/new.csv").write_text("value\n3\n")
    output = tmp_path / "report.json"
    result = compare(data, lock, output)
    assert not result["passed"]  # Match status, not permission to build.
    assert result["changed"] == ["goyal/observations.csv"]
    assert result["missing"] == ["authors/README.txt"]
    assert result["unexpected"] == ["goyal/new.csv"]
    assert result["actual_hashes"] == inventory(data)
    assert json.loads(output.read_text()) == result
    assert json.loads(lock.read_text()) == baseline
    assert source.read_text() == "value\n2\n"
