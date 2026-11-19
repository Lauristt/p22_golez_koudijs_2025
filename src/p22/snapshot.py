"""Verify the exact raw-data snapshot and prepare explicit refresh candidates."""

import argparse
import json
from pathlib import Path

from .common import DATA, OUT, ROOT, sha256, write_json

LOCK = ROOT / "config/source_snapshot.json"


def inventory(base=DATA):
    """Hash raw inputs only; never include credentials, cleaned files or volatile metadata."""
    paths = []
    for directory in ["authors", "goyal", "wrds", "sector"]:
        paths.extend(
            p
            for p in (base / directory).rglob("*")
            if p.is_file()
            and p.suffix in {".xls", ".xlsx", ".m", ".zip", ".parquet", ".csv", ".txt"}
        )
    return {p.relative_to(base).as_posix(): sha256(p) for p in sorted(paths)}


def verify(base=DATA, lock=LOCK, destination=None):
    """Fail closed on missing or changed expected input bytes; roots are machine facts."""
    expected = json.loads(Path(lock).read_text())["files"]
    missing, changed = [], []
    for name, digest in expected.items():
        p = Path(base) / name
        if not p.is_file():
            missing.append(name)
        elif sha256(p) != digest:
            changed.append(name)
    unexpected = sorted(set(inventory(Path(base))) - set(expected))
    result = dict(
        passed=not (missing or changed or unexpected),
        checked_files=len(expected),
        missing=missing,
        changed=changed,
        unexpected=unexpected,
    )
    if destination:
        write_json(destination, result)
    if not result["passed"]:
        raise ValueError(
            f"Source snapshot mismatch ({len(missing)} missing, {len(changed)} changed). Inspect the snapshot verification JSON. Restore the reviewed licensed cache or explicitly review a refresh candidate; do not overwrite the committed lock to bypass this check."
        )
    return result


def candidate(destination, base=DATA):
    """Write an unapproved candidate, never silently replace the committed source lock."""
    target = Path(destination).resolve()
    if target == LOCK.resolve():
        raise ValueError(
            "Write a separate candidate and review its diff before replacing the lock"
        )
    write_json(
        target,
        {
            "schema": 1,
            "policy": "Exact input bytes; data remain outside Git. A mismatch requires source-vintage review.",
            "files": inventory(Path(base)),
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["verify", "candidate"])
    parser.add_argument(
        "--output", type=Path, default=OUT.parent / "snapshot_candidate.json"
    )
    args = parser.parse_args()
    if args.command == "verify":
        verify(destination=OUT.parent / "snapshot_verification.json")
    else:
        candidate(args.output)
