# Sector ER Tracker: first implementation

This optional research prototype implements the industry extension described in the Sector ER Tracker brief. It does not replace the agreed PayoutForecast pitch or the paper replication. It is not yet a validated cash-dividend study.

## Run locally

From the repository root, install the locked environment with `uv sync --frozen`. Configure your own WRDS username (`WRDS_USERNAME` in `.env`, or `PGUSER`) and libpq password file (`~/.pgpass`, or `PGPASSFILE`). Do not commit credentials. A licensed WRDS account with CRSP monthly CIZ, Compustat and CCM access is required. Authentication may request Duo.

```sh
uv run doit sector              # fetch -> construct -> estimate -> local report
uv run doit sector_site         # also build ChartBook and copy the local sector review
uv run python src/serve_review.py
# Open http://127.0.0.1:8000/sector/
uv run pytest tests/test_sector.py -q
```

Outputs live under configured OUTPUT_DIR/sector (default `_output/sector`). Dated source snapshots live under DATA_DIR/sector (default `_data/sector`). All generated data and reports remain ignored by Git. `sector_site` is deliberately outside the default/public CI/Pages pipeline. Do not publish its licensed evidence files without checking redistribution rights.

PyDoit uses content hashes to invalidate construction, estimation and presentation after their inputs change. Annual source partitions are resumable. To refresh data, review `config/sector.json`, set a new retrieval cutoff and the latest available CRSP month, then rerun. Extraction settings cannot change inside an existing cache vintage. Changing estimation settings reuses raw data. There is no personal absolute path in the implementation.

## Current source coverage

The November 17, 2026 WRDS extraction returned monthly stocks through September 2026. The requested universe begins in 1960; complete annual analysis begins in 1961 and ends in 2025. Partial 2026 data are retained in the monthly panel, not treated as a complete annual outcome. Accounting is fetched from 1950 through the retrieval cutoff. Future fiscal observations are excluded. Sources include `crspm.msf_v2`, `crspm.stkdistributions`, `comp.funda`, `crsp.ccmxpf_linktable`, Kenneth French's SIC 12 mapping and FRED CPIAUCSL. Source hashes and configuration are recorded in `sources.json`.

## Construction and inference

- Historical common-stock universe, lagged market-cap weights, monthly rebalancing and lagged historical SIC. No current-constituent screen. CRSP CIZ total returns already incorporate delisting treatment; no legacy delisting return is added twice. Non-N delisting flags are audited.
- Multiple linked share classes retain separate return weights. Accounting is counted once per issuer, and classes receive the largest class's lagged industry. Ambiguous CCM links and duplicate issuer/fiscal-year observations are excluded and counted.
- Firm payout is ten consecutive years of common-dividend sums divided by net-income sums. Cumulative earnings must be positive; zero payouts are allowed. Missing inputs invalidate a score. Publication timing is the latest of fiscal date plus six months, preliminary report and final report dates. Accounts are not carried more than two years. Revised accounting makes this pseudo-real-time.
- Within each industry, eligible issuers are split at the median; ties stay together on the low side (so a zero median groups nonpayers as low payout). Each side needs five issuers. Both industry-neutral sides have identical equal weights across all 12 industries. Market-wide splits use the same payout-eligible stock universe. Comparison regressions require the same outcome years across all four portfolios.
- The first version reconstructs a coherent price-only unit using monthly ex-distribution returns. Its effective distribution is the prior unit value times the difference between total and ex-distribution returns. **CIZ daily compounding means this is not a literal cash dividend.** Annual returns count withdrawn distributions and deflate with year-end CPI. Missing/invalid months break the unit history; regressions do not bridge gaps or replace zero dividends with epsilon.
- Full-sample and predeclared 20/30/40-year annual windows use identical observation pairs in three OLS equations. The minimum is 20 pairs. Shares are not clipped. Outputs include coefficients, rho, denominator, coefficient restriction, coverage and flags.
- Conditional 95% percentile intervals resample joint regression pairs in noncircular five-year moving blocks, 500 seeded draws. Blocks cannot cross calendar gaps. Low/high differences use the same block draws. This does not cover model misspecification or data revision uncertainty. Near-zero denominators and discounted terminal-condition failures are flagged.

## What is still needed

The cash-event extraction and crude reconciliation diagnostic are present, but event amounts require split/corporate-action adjustment before replacing effective distributions with cash dividends. Do not interpret `cash_diagnostics.csv` as validation of literal cash yields. The aggregate-market portfolio is a sanity-check output, not an independently accepted external benchmark. A richer forecasting specification, reporting-lag sensitivity, broader universe sensitivity and industry-weight robustness are still outstanding.

The common-sample comparison is withheld whenever fewer than 20 annual pairs survive. The report and downloadable files show the actual coverage; investigate missingness rather than lowering thresholds after seeing results.

This is a reviewable measurement prototype. An unstable estimate, null association or insufficient sample is an acceptable reported outcome. No alpha, causal effect or profitable strategy is claimed.
