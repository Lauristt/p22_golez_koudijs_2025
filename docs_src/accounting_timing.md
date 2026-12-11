# Accounting timing sensitivity

This exploratory experiment asks how the project's payout conclusions change when January formation uses accounting available on or before the formation date. The reference selects the final fiscal close in the prior calendar year. The alternative selects the latest fiscal period whose complete trailing payout window has been released, including the configured reporting lag. Both variants reuse the same tidy sources and portfolio construction, and preserve the published baseline files.

The implementation also fixes two availability edge cases: a delayed release from an older fiscal period cannot displace a newer available period, and the payout window waits for every constituent's release. Historical accounts remain revised. This is reporting-availability sensitivity, not a point-in-time backtest.

## Evidence and interpretation

The standalone report exports formation coverage, issuer-membership overlap, January formation-weight changes, exact sample years and gaps, Low-minus-High ER, payout slopes, forecast R², RMSE, benchmark MSE, and a forecast omission ledger. Formation-weight change is not realized trading turnover.

ER comparisons share calendar years across both timing modes and all four main portfolios. Payout slopes additionally share industry groups. Paired stationary-bootstrap draws produce timing-change intervals directly. Own full samples are reported separately. Forecasts are refitted after intersecting training keys, then scored on complete common evaluation observations, including individual pooled sleeves. Timing changes the portfolios' actual returns, so cross-mode forecast scores measure construction sensitivity rather than superiority on identical targets.

The December 11, 2026 reference rebuild has 2,501 annual aggregate rows covering 1970–2025. Its `annual.csv` is byte-identical to the published baseline: SHA-256 `b1ddba16c4269dc953931da08126591306ca8171b57ed2d6f05c342092548e44`. Source hashes identify the current extraction and should not be interpreted as the locked historical source vintage.

The frozen-source run produced 2,495 annual aggregate rows under reporting availability. On 30 common annual regression pairs spanning 1973–2025, industry-neutral Low-minus-High ER moved from 0.0783 to 0.0915. The paired change was 0.0133, with a 95% bootstrap interval of [−2.5421, 1.0517]. Market-wide Low-minus-High ER moved from 0.0240 to −0.2020, with a paired change interval of [−15.1141, 17.9136]. Both payout-slope change intervals also included zero.

On 675 common pseudo-out-of-sample forecasts for pooled industry payout sleeves over 1996–2025, the payout-interaction model's OOS R² against the historical mean went from −4.83% to −5.60%. Against dividend yield it went from −3.50% to −4.93%. The timing adjustment provides no evidence of a forecast gain against either benchmark in this comparison.

## Reproduction

Run `uv run doit sector_timing` after configuring the licensed WRDS cache. The task is optional because it rebuilds both security-level variants. It does not run automatically with the default submission task. Then run `uv run doit sector final_report` to include its comparison tables in the dashboard and report; the next site build copies and hashes the optional downloads.

For an isolated input copy, use `uv run python -m p22.sector.accounting_timing --inputs PATH --source PATH --private PATH --output PATH`. The input directory contains the five tidy sector-input files; the source directory contains `accounting.parquet`, `cpi.csv`, and `industry.txt`. The output directory must be empty or owned by this experiment. Licensed issuer observations remain in the private directory; public artifacts contain only aggregates.

Synthetic tests cover delayed releases, exact availability cutoffs, unchanged prior-calendar selection, complete payout-window availability, shared-year gaps, paired contrast symmetry, matched training/evaluation histories, future-outcome perturbations, rank-deficient omissions, source/output isolation, and publication hash completeness. Synthetic values are never published as empirical results.
