"""Verify fail-closed source locks across relocated machines and changed data."""

import json

import pytest

from p22.snapshot import candidate, inventory, verify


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
