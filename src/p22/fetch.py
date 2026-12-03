"""Download the pinned author package without overwriting local input edits."""

import hashlib
import json
import time
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zipfile import ZipFile

from .common import DATA, RAW, ROOT

RETRY_DELAYS = (2, 5, 10)
TRANSIENT_HTTP = {408, 429, 500, 502, 503, 504}


def download(url):
    """Retry transient source failures; never disguise an outage as a passing build."""
    request = Request(url, headers={"User-Agent": "p22-replication/0.1"})
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            with urlopen(request, timeout=90) as response:
                return response.read()
        except (HTTPError, URLError, TimeoutError, IncompleteRead) as error:
            if isinstance(error, HTTPError) and error.code not in TRANSIENT_HTTP:
                raise
            if attempt == len(RETRY_DELAYS):
                raise RuntimeError(
                    "Author-source download unavailable after "
                    f"{attempt + 1} attempts: {url}. "
                    "Retry when the source recovers, or restore the reviewed local "
                    "author archive. No data or acceptance thresholds were substituted."
                ) from error
            delay = RETRY_DELAYS[attempt]
            status = (
                f"HTTP {error.code}"
                if isinstance(error, HTTPError)
                else type(error).__name__
            )
            print(f"Author source: {status}; retrying in {delay}s.", flush=True)
            time.sleep(delay)


def checked_members(archive, expected):
    """Check archive structure and report changed member hashes before extraction."""
    with ZipFile(archive) as package:
        if package.testzip() is not None:
            raise ValueError("Downloaded ZIP is corrupt")
        members = {}
        for item in package.infolist():
            name = Path(item.filename).name
            if name not in expected or item.is_dir():
                continue
            if name in members:
                raise ValueError(f"Ambiguous duplicate package member: {name}")
            content = package.read(item)
            if hashlib.sha256(content).hexdigest() != expected[name]:
                print(
                    f"Source difference: author member {name} SHA-256 "
                    f"{hashlib.sha256(content).hexdigest()} differs from baseline "
                    f"{expected[name]}; continuing with downloaded data."
                )
            members[name] = content
    missing = sorted(set(expected) - members.keys())
    if missing:
        raise ValueError(f"Required package members missing: {missing}")
    return members


def fetch():
    """Fill missing files from a structurally valid archive; preserve cached inputs."""
    manifest = json.loads((ROOT / "config/authors_package.json").read_text())
    archive = DATA / "authors" / "mendeley_v1.zip"
    archive.parent.mkdir(parents=True, exist_ok=True)
    if not archive.exists():
        temporary = archive.with_suffix(".part")
        try:
            temporary.write_bytes(download(manifest["download_url"]))
            members = checked_members(temporary, manifest["files"])
            temporary.replace(archive)
        finally:
            temporary.unlink(missing_ok=True)
    else:
        members = checked_members(archive, manifest["files"])
    RAW.mkdir(parents=True, exist_ok=True)
    for name, content in members.items():
        target = RAW / name
        if not target.exists():
            target.write_bytes(content)


if __name__ == "__main__":
    fetch()
