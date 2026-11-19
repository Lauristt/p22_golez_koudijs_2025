"""Verify release restoration rejects corruption and never packages unlisted secrets."""

import json
from zipfile import ZipFile

import pytest

from p22.snapshot import inventory
from p22.snapshot_bundle import export_bundle, restore_bundle


def test_private_snapshot_roundtrip_and_corruption(tmp_path):
    data = tmp_path / "original"
    (data / "goyal").mkdir(parents=True)
    (data / "goyal/input.csv").write_text("year,value\n2025,2\n")
    (data / ".env").write_text("SECRET=must-not-be-exported")
    lock = tmp_path / "lock.json"
    lock.write_text(json.dumps({"files": inventory(data)}))
    metadata = tmp_path / "metadata.json"
    metadata.write_text('{"files": {}}')
    archive = tmp_path / "release.zip"
    digest = export_bundle(archive, data, lock, metadata)
    second = tmp_path / "second.zip"
    assert export_bundle(second, data, lock, metadata) == digest
    with ZipFile(archive) as zipped:
        assert zipped.namelist() == ["goyal/input.csv"]
    restored = tmp_path / "relocated"
    restore_bundle(archive, restored, lock, metadata)
    assert inventory(restored) == inventory(data)
    with pytest.raises(ValueError, match="nonexistent"):
        restore_bundle(archive, restored, lock, metadata)
    with ZipFile(archive, "w") as zipped:
        zipped.writestr("goyal/input.csv", "changed")
    rejected = tmp_path / "rejected"
    with pytest.raises(ValueError, match="mismatch"):
        restore_bundle(archive, rejected, lock, metadata)
    assert not rejected.exists()
    with ZipFile(archive, "w") as zipped:
        zipped.writestr("../escape", "bad")
    with pytest.raises(ValueError, match="allowlist"):
        restore_bundle(archive, rejected, lock, metadata)
    assert not (tmp_path / "escape").exists()


def test_sector_query_order_does_not_change_cache_bytes(tmp_path, monkeypatch):
    import pandas as pd

    from p22.sector import data

    frame = pd.DataFrame({"gvkey": ["b", "a", "a"], "value": [2.0, 3.0, 1.0]})
    first, second = tmp_path / "first.parquet", tmp_path / "second.parquet"
    monkeypatch.setattr(data, "sql", lambda *args: frame)
    data.read_cache(first, None, "query")
    monkeypatch.setattr(data, "sql", lambda *args: frame.iloc[::-1])
    data.read_cache(second, None, "query")
    assert first.read_bytes() == second.read_bytes()
