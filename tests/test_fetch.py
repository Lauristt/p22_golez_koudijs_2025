"""Exercise source outages and archive integrity without a network or licensed files."""

import hashlib
import io
import json
from urllib.error import HTTPError, URLError
from zipfile import BadZipFile, ZipFile

import pytest

from p22 import fetch as module


def archive_bytes(files):
    """Create a tiny synthetic archive; no author data are used in downloader tests."""
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


@pytest.fixture
def isolated_fetch(tmp_path, monkeypatch):
    root = tmp_path / "project"
    (root / "config").mkdir(parents=True)
    expected = {"sample.txt": hashlib.sha256(b"reviewed").hexdigest()}
    (root / "config/authors_package.json").write_text(
        json.dumps(
            {
                "download_url": "https://example.invalid/archive.zip",
                "files": expected,
            }
        )
    )
    data = tmp_path / "relocated_data"
    raw = data / "authors/original"
    monkeypatch.setattr(module, "ROOT", root)
    monkeypatch.setattr(module, "DATA", data)
    monkeypatch.setattr(module, "RAW", raw)
    return data / "authors/mendeley_v1.zip", raw


@pytest.mark.parametrize("failure", [500, 429, "timeout", "connection"])
def test_transient_failure_retries_then_recovers(monkeypatch, failure):
    calls, delays = [], []

    def open_request(request, timeout):
        calls.append(request.full_url)
        if len(calls) == 1:
            if isinstance(failure, int):
                raise HTTPError(request.full_url, failure, "temporary", None, None)
            if failure == "timeout":
                raise TimeoutError()
            raise URLError("temporary")
        return io.BytesIO(b"downloaded")

    monkeypatch.setattr(module, "urlopen", open_request)
    monkeypatch.setattr(module.time, "sleep", delays.append)
    assert module.download("https://example.invalid/archive.zip") == b"downloaded"
    assert len(calls) == 2
    assert delays == [2]


def test_persistent_outage_fails_without_creating_cache(isolated_fetch, monkeypatch):
    archive, raw = isolated_fetch
    calls = []

    def unavailable(request, timeout):
        calls.append(request.full_url)
        raise HTTPError(request.full_url, 500, "outage", None, None)

    monkeypatch.setattr(module, "urlopen", unavailable)
    monkeypatch.setattr(module.time, "sleep", lambda _: None)
    with pytest.raises(RuntimeError, match="after 4 attempts"):
        module.fetch()
    assert len(calls) == 4
    assert not archive.exists()
    assert not archive.with_suffix(".part").exists()
    assert not raw.exists()


def test_permanent_http_error_is_not_retried(monkeypatch):
    def forbidden(request, timeout):
        raise HTTPError(request.full_url, 403, "forbidden", None, None)

    monkeypatch.setattr(module, "urlopen", forbidden)
    monkeypatch.setattr(
        module.time, "sleep", lambda _: pytest.fail("Must not retry 403")
    )
    with pytest.raises(HTTPError) as error:
        module.download("https://example.invalid/archive.zip")
    assert error.value.code == 403


@pytest.mark.parametrize(
    "payload,error",
    [
        (b"not a zip", BadZipFile),
        (archive_bytes({"other.txt": b"reviewed"}), ValueError),
        (
            archive_bytes(
                {"one/sample.txt": b"reviewed", "two/sample.txt": b"reviewed"}
            ),
            ValueError,
        ),
    ],
)
def test_invalid_package_never_promoted_or_extracted(
    isolated_fetch, monkeypatch, payload, error
):
    archive, raw = isolated_fetch
    monkeypatch.setattr(module, "download", lambda _: payload)
    with pytest.raises(error):
        module.fetch()
    assert not archive.exists()
    assert not archive.with_suffix(".part").exists()
    assert not raw.exists()


def test_reviewed_cache_recovers_missing_files_without_overwriting_edits(
    isolated_fetch, monkeypatch
):
    archive, raw = isolated_fetch
    monkeypatch.setattr(
        module, "download", lambda _: archive_bytes({"folder/sample.txt": b"reviewed"})
    )
    module.fetch()
    assert archive.is_file()
    assert (raw / "sample.txt").read_bytes() == b"reviewed"
    monkeypatch.setattr(
        module, "download", lambda _: pytest.fail("Cached build must stay offline")
    )
    (raw / "sample.txt").write_bytes(b"local edit")
    module.fetch()
    assert (raw / "sample.txt").read_bytes() == b"local edit"
    (raw / "sample.txt").unlink()
    module.fetch()
    assert (raw / "sample.txt").read_bytes() == b"reviewed"


def test_changed_author_bytes_are_reported_and_used(
    isolated_fetch, monkeypatch, capsys
):
    archive, raw = isolated_fetch
    monkeypatch.setattr(
        module, "download", lambda _: archive_bytes({"sample.txt": b"changed"})
    )
    module.fetch()
    assert (raw / "sample.txt").read_bytes() == b"changed"
    assert "Source difference" in capsys.readouterr().out
