# Reproducing and refreshing source data

## Default: build with available provider data and report differences

After configuring your own WRDS credentials and an empty DATA_DIR, run `uv run doit`. Downloads use the committed dates and filters. The pipeline builds from those downloaded files; it does not substitute the historical snapshot when hashes differ.

`doit snapshot` runs after retrieval on every build and writes `OUTPUT_DIR/snapshot_verification.json`. It lists changed, missing baseline and unexpected paths, plus baseline/current SHA-256 hashes. `passed` means exact baseline agreement, **not** permission to continue: a false value is informational. No observations or credentials appear in the report. Byte differences may reflect ordering, serialization or source revisions; hashes alone cannot distinguish them. The baseline is never automatically overwritten.

Missing historical auxiliary paths (such as the legacy authors/README.txt) are reported without becoming PyDoit file dependencies. Missing actual analysis inputs, corrupt/ambiguous archives, failed retrieval, incompatible extraction settings and scientific validation failures still stop the affected tasks. Author-package and Goyal hash differences are also reported without rejecting usable data. Acceptance tolerances are unchanged.

Downloads remain cached and resumable. An ordinary repeat build does not contact vendors to replace every cached file. To retrieve again, preserve the old cache and set DATA_DIR to a **new empty directory** in `.env`, then run `uv run doit`. This avoids mixing vintages and does not require changing the baseline lock. Choose a separate OUTPUT_DIR if you also want to preserve old results. Changing the analysis horizon still requires committed settings/configuration changes; the current date never changes the scientific endpoint automatically.

A fresh-data build is reproducible as a documented workflow, but revised vendors mean the same commit may produce different numbers on different retrieval dates. Exact historical replay requires the original data bytes.

## Reproduce the reviewed release

After `uv sync --frozen`, exact replay uses an offline, verified bundle. A maintainer with the reviewed cache creates it locally:

```sh
uv run python src/snapshot_bundle.py export /approved/private/location/release.snapshot.zip
```

This command packages only raw files in `config/source_snapshot.json` and required cache metadata in `config/snapshot_metadata.json`. It excludes credentials and unrelated files. The latter lock contains hashes only. ZIP member order and timestamps are fixed; export refuses to overwrite an existing archive. The archive contains licensed data: keep it out of Git and public hosting. Export does not grant redistribution rights. Arrange access through an institutionally approved channel only for authorized recipients; no such hosting or transfer is automated by this repository.

On a clean clone, obtain that bundle through the approved channel and run:

```sh
uv sync --frozen
cp .env.example .env
uv run python src/snapshot_bundle.py restore /path/to/release.snapshot.zip --data-dir ./release_data
# Set DATA_DIR=release_data in .env; choose any OUTPUT_DIR you prefer.
uv run doit
uv run doit checks
```

Restore requires a nonexistent target directory. It rejects extra/duplicate members, traversal paths, missing inputs, and incorrect hashes against the **committed** locks. All files are verified in a temporary directory before installation. It never trusts a manifest supplied by the archive and never connects to WRDS. The restored raw and cache-metadata files let the normal PyDoit pipeline run without vendor retrieval. The default full integration test rebuilds available cached inputs in a relocated directory, deliberately introduces harmless byte drift before the first build, and checks a subsequent no-op build. It does not require baseline hashes. To additionally test strict export, restore and full replay of the reviewed cache, run `P22_TEST_REVIEWED_SNAPSHOT=1 uv run pytest -q tests/test_full_submission.py`. This explicitly requested replay fails if the cache differs from the committed locks; it never silently accepts revised inputs. Both full-build cases require licensed inputs locally; public CI skips them when those inputs are unavailable.

**Access prerequisite:** an authorized reviewer must actually receive this approved snapshot before exact reproduction can be promised. If redistribution is prohibited, arrange execution in an authorized institutional environment with the reviewed cache. If neither route is available, current vendor data can support a separately reviewed refresh, but cannot reproduce an unavailable historical vintage. No code or hash eliminates that limitation.

`uv run doit snapshot_verify` explicitly enforces the exact baseline. Bundle export/restore also remain strict. Ordinary `doit` does not enforce historical byte identity. Matching inputs with different absolute roots produce the same scientific outputs; use the locked environment and record the TeX installation.

## Optional adoption of a new baseline

Run `uv run doit snapshot_candidate` to write a separate candidate manifest. Review it before replacing `config/source_snapshot.json`; updating the baseline is optional and never required to compile with fresh data. If adopting a release snapshot, also review `config/snapshot_metadata.json` and run tests. Do not change scientific tolerances to fit refreshed estimates.

## Current source availability

`config/source_availability.json` records the November 18, 2026 check: monthly stocks through September 2026, S&P 500 monthly index through December 2025, SPX options through August 2025, and no accessible 2026 OptionMetrics table. No credentials or individual source records are recorded there.

The comparison summary is visible in the ordinary build log. The generated report includes baseline agreement or counts of changed, missing and additional files, derived from `snapshot_verification.json`; changing that JSON triggers report regeneration. Both `snapshot` and `snapshot_verify` write this same file, so the last command replaces the previous comparison. The JSON describes byte agreement, not which command ran or whether scientific validation passed.
