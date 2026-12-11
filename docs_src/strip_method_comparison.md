# Dividend strips: measurement and sample horizon

The existing update replaces the authors' strip quotes after December 2022 and extends the sample to the latest usable reconstructed month. A difference from the paper can therefore reflect both the measurement method and the outcome dates. This supplementary experiment separates those changes while leaving the baseline tables unchanged.

Four variants use the same reference dividends, inflation and market observations:

| Variant | Strip prices and returns | Calendar endpoint |
|---|---|---|
| `authors_baseline` | Authors | December 2022 |
| `rebuilt_baseline` | Reconstructed throughout | December 2022 |
| `rebuilt_extended` | Reconstructed throughout | Actual reference endpoint |
| `hybrid_extended` | Authors through 2022, then reconstructed | Actual reference endpoint |

The default reference is the existing `strips_updated.parquet`. Its historical observations must match the supplied author vintage, and its post-2022 strip observations must agree with the reconstructed inputs wherever both are observed. The manifest records the actual endpoints and hashes of all three input files. An August 2025 endpoint is expected for the reviewed source coverage; it is not hard-coded as proof that those data exist.

Annual dividend levels after 2022 are recomputed as trailing sums over twelve complete calendar months of the reference monthly dividends. Historical levels provided by the authors are retained, including the first eleven months whose earlier monthly history lies outside the file. Missing monthly dividends inside observed history invalidate every affected trailing level. CPI growth must agree with decimal monthly inflation. A common CPI rescaling leaves real log outcomes unchanged. Only strip prices and returns change across the four variants, so dividend or inflation vintage changes cannot masquerade as strip-method effects.

Each observation pairs log annual dividends divided by the 18-month strip price at origin month `t` with the real log strip return or real dividend growth over `t+1` through `t+12`. A complete observation requires all thirteen dividend levels, all twelve returns and inflation observations, and a valid origin price. Calendar gaps, missing values and invalid log inputs remain excluded and appear in `window_audit.csv`; no interpolation or forward filling is used.

OLS uses an intercept. The strip ER contribution is the return slope and EDG is minus the dividend-growth slope, as in the strip column of Table 2. Monthly standard errors use uncorrected Bartlett HAC with twelve monthly lags. Non-overlapping t-statistics average the twelve calendar-offset regressions with one annual HAC lag, and are unavailable unless all twelve offsets can be estimated. HAC pairs use actual calendar distances. With complete data this reproduces the existing estimator; with gaps it is a deliberate calendar-aware sensitivity and may differ from a row-compressed covariance calculation.

The primary estimates use identical valid outcome dates for each method comparison. The historical matched sample is a subset of the extended matched sample. Three descriptive contrasts telescope to the total change: authors to rebuilt on historical dates, historical to extended dates with the rebuild fixed, and rebuilt to hybrid on extended dates. Differences are point-estimate comparisons, not causal effects or tests of a difference. Separate own-sample estimates show how much the matching restriction changes each variant. Price and monthly-return correlations and RMSE describe measurement agreement without adding tuned acceptance thresholds.

Run the licensed pipeline with:

```sh
uv run doit strip_method_comparison
uv run doit final_report site
```

Alternatively, use already reviewed aggregate monthly inputs without connecting to WRDS:

```sh
uv run python -m p22.strip_method_comparison \
  --authors /private/cache/strips.parquet \
  --rebuilt /private/cache/strips_rebuilt.parquet \
  --reference /private/cache/strips_updated.parquet \
  --output /private/results/strip_method_comparison
```

CSV, Parquet and Excel inputs are accepted. Authors and reference require a `Date`, `date` or `ym` column plus `Div_a`, `Div_m`, `CPI`, `Inflation`, `Div_strip_18m`, and `Div_strip_ret`. Rebuilt input needs a month column and either `p18,strip_ret` or the corresponding `Div_strip_18m,Div_strip_ret` columns. All dates must be unique months. Inputs must come from one reviewed construction and vintage; supplied filenames are not evidence of source validity.

Settings live in `config/strip_method_comparison.json`. The output directory contains estimates, contrasts, monthly coverage, outcome-window eligibility, agreement diagnostics, validation checks, a provenance manifest, a standalone HTML review, a LaTeX fragment and a figure. The integrated report includes the four result tables and the figure; the site copies the aggregate review page and records its artifact hashes. Publication staging excludes the monthly source levels and option quotes.

This is exploratory work motivated by the earlier results. Earlier reconstruction thresholds remain exploratory. Missing licensed inputs stop the experiment with an explicit error; the code does not produce substitute empirical results from synthetic data. Synthetic fixtures are confined to automated tests of estimator equivalence, window alignment, calendar gaps and scale invariance.

## Observed run, December 11, 2026

The real-data run used the project's existing author workbook and Goyal workbook and a fresh authorized WRDS extraction using the repository's SPX option and CRSP queries. The option data ended in August 2025. This is a fresh vendor retrieval, not an exact replay of the locked private snapshot. All five comparison checks passed.

| Variant | Matched windows | Last outcome month | ER | EDG |
|---|---:|---|---:|---:|
| Authors, baseline | 250 | 2022-12 | 0.5183 | 0.4109 |
| Rebuilt, baseline | 250 | 2022-12 | 0.6561 | 0.3198 |
| Rebuilt, extended | 282 | 2025-08 | 0.8153 | 0.1805 |
| Hybrid, extended | 282 | 2025-08 | 0.7660 | 0.2072 |

On the historical matched dates, changing strip measurement raises ER by 0.1378. Extending the sample with the reconstructed method fixed raises it by 0.1593. Switching the historical part back to author quotes within the extended sample lowers it by 0.0494. These descriptive differences sum to the 0.2477 total matched-sample change; they are not causal attributions or significance tests.

Matching matters: the author baseline's own 312 windows give ER 0.5637, versus 0.5183 on the matched 250. The rebuild has 25 missing price months and 13 missing return months, which remove 62 annual windows. It gains 32 valid outcome months in the extension. Historical price correlation is 0.9880 with RMSE 3.4127 index points; monthly-return correlation is 0.5406 with RMSE 0.1123 in decimal simple-return units. Good agreement in levels therefore does not imply that return measurement is interchangeable.

The generated manifest identifies the exact aggregate inputs used for this run:

| Input | SHA-256 |
|---|---|
| Authors | `c9920337294d990140e1b9f61118044c6473ab8e50e89b01258850110f5538e4` |
| Rebuilt | `e9cc6301f420fa3984629041a7bfc2a0be94d7afbfd1c694bfc04b802d9d14f4` |
| Updated reference | `bcb8453729905ca2fdbb3a13a63586966df0a791a3e70a8aeefeb913d1fed139` |

Generated reports read the current output tables; the values above document this dated run and are not hard-coded into the estimator or dashboard.
