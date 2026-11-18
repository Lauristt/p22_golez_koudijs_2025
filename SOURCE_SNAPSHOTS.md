# Reproducing and refreshing source data

The recommended approach is a **frozen source snapshot for each reviewed release**, separate from an explicit refresh. Fixed dates alone cannot reproduce revised vendor data.

`config/source_snapshot.json` records expected SHA-256 hashes for every raw input used by the current snapshot. It contains paths relative to DATA_DIR and hashes, not licensed observations. `doit snapshot` checks missing, changed and unexpected inputs and fails closed. Sector cleaning and the strip update depend on it. Existing public author/Goyal download pins remain in force. Machine paths and credentials are still supplied locally; analysis endpoints and methods are committed.

The lock deliberately checks exact file bytes, including Parquet serialization. Use the locked Python environment. If a fresh vendor extraction has the same economic observations but a different order/serialization, that still requires a reviewed candidate rather than silently accepting an unverified input. The build will stop instead of promising bitwise identity while using different data.

## Reproduce the reviewed release

Follow README environment and credential setup, then run `uv run doit`. Downloads are cached and checked against the committed snapshot. A licensed user may restore the reviewed cache through an institutionally permitted private channel; the project does not publish or include licensed data. If the vendor can no longer supply that vintage and the user has no permitted copy, this exact release is not reconstructible from current vendor data alone. That is a source-access limitation, not something a hash can solve.

`uv run doit snapshot` verifies a populated cache. This integrity gate runs even on otherwise idle builds, so a newly added raw file cannot bypass verification. The result is written to OUTPUT_DIR/snapshot_verification.json. Matching data roots with different absolute paths produce the same scientific outputs. Raw-data hashes and fixed seeds do not by themselves guarantee identical results across arbitrary numerical-library or TeX versions; use uv.lock and record the TeX installation.

## Explicit refresh, never part of an ordinary build

1. Run `uv run doit source_availability` to check current provider endpoints. This read-only command requires WRDS access and writes an aggregate availability report. Record the check date and distinguish provider coverage from the last usable derived outcome.
2. Review changes to `END_DATE` in settings.py and the source cutoff/stock month in config/sector.json. Sector annual outcomes derive from END_DATE; an incomplete final calendar year is excluded, and an endpoint beyond complete stock-source coverage raises an error. Original paper-sample endpoints remain fixed.
3. Use a **new DATA_DIR** for retrieval, preserving the old cache. Run `uv run doit sector_cash wrds_pull update_data` with that new machine-data root. The full analysis intentionally refuses an unreviewed snapshot.
4. Run `uv run doit snapshot_candidate` using the same root. It writes OUTPUT_DIR/snapshot_candidate.json and never replaces the committed lock. Inspect its diff, source changes and coverage; perform the scientific review before adopting it.
5. After review, replace the source lock, rebuild and run the full tests. Commit the date/configuration changes and new hash lock together. Do not loosen acceptance tolerances merely because refreshed estimates differ.

For corrected source-code calculations with unchanged inputs, retain the same source lock. For new licensed variables, update the extraction and review the expanded snapshot. Unexpected raw files are rejected; use separate DATA_DIR roots for different snapshots rather than mixing vintages.

## Current source availability

`config/source_availability.json` records the November 18, 2026 check: monthly stocks through September 2026, S&P 500 monthly index through December 2025, SPX options through August 2025, and no accessible 2026 OptionMetrics table. No credentials or individual source records are recorded there.
