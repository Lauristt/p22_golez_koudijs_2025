"""Transfer an exact reviewed snapshot locally; never upload licensed inputs."""

import argparse
import json
import os
import shutil
import tempfile
from pathlib import Path, PurePosixPath
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from .common import DATA, ROOT, sha256
from .snapshot import LOCK, verify

METADATA_LOCK = ROOT / "config/snapshot_metadata.json"


def bundle_files(lock=LOCK, metadata_lock=METADATA_LOCK):
    """Allow only committed raw and required cache-metadata paths."""
    files = dict(json.loads(Path(lock).read_text())["files"])
    metadata = json.loads(Path(metadata_lock).read_text())["files"]
    if files.keys() & metadata.keys():
        raise ValueError("Duplicate snapshot manifest paths")
    files.update(metadata)
    for name in files:
        path = PurePosixPath(name)
        if (
            path.is_absolute()
            or ".." in path.parts
            or "\\" in name
            or path.as_posix() != name
        ):
            raise ValueError("Unsafe snapshot manifest path")
    return files


def export_bundle(archive, base=DATA, lock=LOCK, metadata_lock=METADATA_LOCK):
    """Create a deterministic private archive from verified, allowlisted files only."""
    base, archive = Path(base), Path(archive)
    verify(base, lock)
    files = bundle_files(lock, metadata_lock)
    for name, digest in files.items():
        path = base / name
        if path.is_symlink() or not path.is_file() or sha256(path) != digest:
            raise ValueError(f"Snapshot file mismatch: {name}")
    # Exclusive creation prevents silently replacing a release snapshot.
    with (
        os.fdopen(
            os.open(archive, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
        ) as stream,
        ZipFile(stream, "w", compression=ZIP_STORED) as zipped,
    ):
        for name in sorted(files):
            info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o600 << 16
            with zipped.open(info, "w") as target, (base / name).open("rb") as source:
                shutil.copyfileobj(source, target)
    archive.chmod(0o600)
    return sha256(archive)


def restore_bundle(archive, base=DATA, lock=LOCK, metadata_lock=METADATA_LOCK):
    """Validate all bytes before atomically installing into a new data directory."""
    base = Path(base).resolve()
    if base.exists():
        raise ValueError(
            "Restore requires a nonexistent DATA_DIR; preserve existing caches"
        )
    files = bundle_files(lock, metadata_lock)
    base.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".snapshot-", dir=base.parent) as temporary:
        staging = Path(temporary) / "data"
        staging.mkdir(mode=0o700)
        with ZipFile(archive) as zipped:
            names = zipped.namelist()
            if len(names) != len(set(names)) or set(names) != set(files):
                raise ValueError(
                    "Archive members differ from committed snapshot allowlist"
                )
            for name, digest in files.items():
                target = staging / name
                target.parent.mkdir(parents=True, exist_ok=True)
                # Write regular files only; never use extractall or archive permissions.
                with zipped.open(name) as source, target.open("wb") as destination:
                    shutil.copyfileobj(source, destination)
                if sha256(target) != digest:
                    raise ValueError(f"Snapshot file mismatch: {name}")
        verify(staging, lock)
        os.rename(staging, base)
    return base


def main():
    """Export or restore offline; never transfer data over the network."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["export", "restore"])
    parser.add_argument("archive", type=Path)
    parser.add_argument("--data-dir", type=Path, default=DATA)
    args = parser.parse_args()
    function = export_bundle if args.command == "export" else restore_bundle
    print(function(args.archive, args.data_dir))
