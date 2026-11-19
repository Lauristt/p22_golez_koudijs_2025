# Reproducing and refreshing source data

The recommended approach is a **frozen source snapshot for each reviewed release**, separate from an explicit refresh. Fixed dates alone cannot reproduce revised vendor data.

`config/source_snapshot.json` records expected SHA-256 hashes for every raw input used by the current snapshot. It contains paths relative to DATA_DIR and hashes, not licensed observations. `doit snapshot` checks missing, changed and unexpected inputs and fails closed. Sector cleaning and the strip update depend on it. Existing public author/Goyal download pins remain in force. Machine paths and credentials are still supplied locally; analysis endpoints and methods are committed.

The lock deliberately checks exact file bytes, including Parquet serialization. Use the locked Python environment. New sector extracts sort all returned columns before serialization, including tied SQL keys; CCM also has explicit SQL ordering. The existing reviewed files are not rewritten. A new extraction using this ordering or a different serialization still requires a reviewed candidate rather than silently accepting an unverified input. The build will stop instead of promising bitwise identity while using different data.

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

Restore requires a nonexistent target directory. It rejects extra/duplicate members, traversal paths, missing inputs, and incorrect hashes against the **committed** locks. All files are verified in a temporary directory before installation. It never trusts a manifest supplied by the archive and never connects to WRDS. The restored raw and cache-metadata files let the normal PyDoit pipeline run without vendor retrieval. The full integration test exercises export, restore into another path, a build from empty outputs, and the subsequent no-op build.

**Access prerequisite:** an authorized reviewer must actually receive this approved snapshot before exact reproduction can be promised. If redistribution is prohibited, arrange execution in an authorized institutional environment with the reviewed cache. If neither route is available, current vendor data can support a separately reviewed refresh, but cannot reproduce an unavailable historical vintage. No code or hash eliminates that limitation.

`uv run doit snapshot` verifies a populated cache. This integrity gate runs even on otherwise idle builds, so a newly added raw file cannot bypass verification. The result is written to OUTPUT_DIR/snapshot_verification.json. Matching data roots with different absolute paths produce the same scientific outputs. Raw-data hashes and fixed seeds do not by themselves guarantee identical results across arbitrary numerical-library or TeX versions; use uv.lock and record the TeX installation.

## Explicit refresh, never part of an ordinary build

1. Run `uv run doit source_availability` to check current provider endpoints. This read-only command requires WRDS access and writes an aggregate availability report. Record the check date and distinguish provider coverage from the last usable derived outcome.
2. Review changes to `END_DATE` in settings.py and the source cutoff/stock month in config/sector.json. Sector annual outcomes derive from END_DATE; an incomplete final calendar year is excluded, and an endpoint beyond complete stock-source coverage raises an error. Original paper-sample endpoints remain fixed.
3. Use a **new DATA_DIR** for retrieval, preserving the old cache. Run `uv run doit sector_cash wrds_pull update_data` with that new machine-data root. The full analysis intentionally refuses an unreviewed snapshot.
4. Run `uv run doit snapshot_candidate` using the same root. It writes OUTPUT_DIR/snapshot_candidate.json and never replaces the committed lock. Inspect its diff, source changes and coverage; perform the scientific review before adopting it.
5. After review, replace the source lock and update `config/snapshot_metadata.json` hashes for the required sector `sources.json` and `request.json`, rebuild and run the full tests. Commit the date/configuration changes and new hash lock together. Do not loosen acceptance tolerances merely because refreshed estimates differ.

For corrected source-code calculations with unchanged inputs, retain the same source lock. For new licensed variables, update the extraction and review the expanded snapshot. Unexpected raw files are rejected; use separate DATA_DIR roots for different snapshots rather than mixing vintages.

## Current source availability

`config/source_availability.json` records the November 18, 2026 check: monthly stocks through September 2026, S&P 500 monthly index through December 2025, SPX options through August 2025, and no accessible 2026 OptionMetrics table. No credentials or individual source records are recorded there.
