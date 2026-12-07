"""Report source-vintage differences; optionally verify exact snapshot replay."""

import argparse
import json
from pathlib import Path

from .common import DATA, OUT, ROOT, sha256, write_json

LOCK = ROOT / "config/source_snapshot.json"


def inventory(base=DATA):
    """Hash raw inputs, excluding credentials, cleaned data and volatile metadata."""
    paths = []
    for directory in ["authors", "goyal", "wrds", "sector"]:
        paths.extend(
            p
            for p in (base / directory).rglob("*")
            if p.is_file()
            and p.suffix in {".xls", ".xlsx", ".m", ".zip", ".parquet", ".csv", ".txt"}
        )
    return {p.relative_to(base).as_posix(): sha256(p) for p in sorted(paths)}


def compare(base=DATA, lock=LOCK, destination=None, announce=True):
    """Report byte differences without blocking analysis or changing the baseline."""
    expected = json.loads(Path(lock).read_text())["files"]
    actual = inventory(Path(base))
    missing, changed = [], []
    for name, digest in expected.items():
        p = Path(base) / name
        if not p.is_file():
            missing.append(name)
        elif sha256(p) != digest:
            changed.append(name)
    unexpected = sorted(set(actual) - set(expected))
    result = dict(
        passed=not (missing or changed or unexpected),
        checked_files=len(expected),
        missing=missing,
        changed=changed,
        unexpected=unexpected,
        expected_hashes=expected,
        actual_hashes=actual,
        comparison=(
            "SHA-256 file bytes; differences do not establish changed observations."
        ),
    )
    if destination:
        write_json(destination, result)
    if announce:
        print(
            f"Source comparison: {len(changed)} changed, {len(missing)} missing, "
            f"{len(unexpected)} unexpected files. Continuing with available inputs."
        )
    return result


def verify(base=DATA, lock=LOCK, destination=None):
    """Require exact bytes only for an explicitly requested snapshot replay."""
    result = compare(base, lock, destination, announce=False)
    missing, changed = result["missing"], result["changed"]
    if not result["passed"]:
        raise ValueError(
            f"Source snapshot mismatch ({len(missing)} missing, "
            f"{len(changed)} changed). Inspect the snapshot verification JSON. "
            "Restore the reviewed cache for exact replay; ordinary builds "
            "report differences without enforcing this baseline."
        )
    return result


def candidate(destination, base=DATA):
    """Write a candidate without replacing the committed source lock."""
    target = Path(destination).resolve()
    if target == LOCK.resolve():
        raise ValueError(
            "Write a separate candidate and review its diff before replacing the lock"
        )
    write_json(
        target,
        {
            "schema": 1,
            "policy": (
                "Baseline input bytes; data remain outside Git. "
                "Ordinary builds report differences; exact replay enforces them."
            ),
            "files": inventory(Path(base)),
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["compare", "verify", "candidate"])
    parser.add_argument(
        "--output", type=Path, default=OUT.parent / "snapshot_candidate.json"
    )
    args = parser.parse_args()
    if args.command == "compare":
        compare(destination=OUT.parent / "snapshot_verification.json")
    elif args.command == "verify":
        verify(destination=OUT.parent / "snapshot_verification.json")
    else:
        candidate(args.output)
