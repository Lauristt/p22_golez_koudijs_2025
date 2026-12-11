# Sector ER Tracker

The team confirmed this as the consultation-agreed extension on November 18, 2026. It is part of `uv run doit`; PayoutForecast remains a legacy sensitivity appendix.

The intended user is an equity researcher comparing payout-related valuation decompositions across industries. ER is the expected-return contribution to dividend-price variation, not an expected return, trading signal or R-squared. The tracker reports uncertainty and model instability rather than promising an industry ranking.

## Data and construction

WRDS CRSP monthly CIZ data run through September 2026; complete annual outcomes end in 2025. Compustat, time-valid CCM links, historical SIC, French 12 industries and FRED CPI complete the inputs. The fixed extraction vintage and analysis settings are committed in `config/sector.json`. Credentials and storage roots are machine configuration only.

`sector/clean.py` normalizes source tables; `sector/features.py` prepares cash yields, payout signals and eligibility before portfolio construction and estimation. Actual USD cash dividends are adjusted with ex-date and prior-month cumulative share factors. Missing factors invalidate the affected cash observation. Total-minus-ex-distribution returns provide an independent diagnostic, not the primary dividend measure.

January portfolios use lagged capitalization and accounting for the prior calendar year. Payout is ten consecutive fiscal years of dividends divided by net income. Positive dividends in ten prior calendar years and ten available fiscal observations are required. Annual memberships remain fixed; weights drift with ex-distribution returns. Delisting proceeds are reinvested in surviving holdings. Industry-neutral sides have identical monthly one-twelfth industry weights. Accounting is counted once per issuer. This is a retrospective construction: historical accounting revisions and the absence of release-date gating prevent a point-in-time claim.

`annual_portfolios.py` constructs price-only units with withdrawn cash dividends and CPI-deflated annual outcomes. Missing months break history; regressions do not bridge gaps. The cash-history requirement makes the reconstructed stock sample shorter than the authors' sample. Earnings-dependent statistics use finite, sufficiently covered earnings observations; missing earnings are never replaced by zero.

## Estimation and validation

`estimate.py` uses matching consecutive annual pairs in return, dividend-growth and dividend-price regressions. Full-sample and 20/30/40-year windows are declared in configuration. Both payout comparisons use exactly the same outcome years. Conditional intervals use 500 paired stationary-block draws, expected block length five, fixed seed, and restarts at calendar gaps. Short observed runs remain eligible for resampling. Shares outside zero and one are retained; denominator and terminal-condition failures are flagged.

`payout_slope.py` asks the paper's Figure 3 question of the 24 industry payout groups (Low and High payout in each French 12 industry): does ER fall as average payout rises? All groups use the annual pairs they share, and one set of stationary-bootstrap year draws re-estimates every group's ER and average payout before each slope is refitted. It reports the slope across groups, an industry fixed-effects slope that compares only each industry's own Low and High groups, the slope across unflagged groups, a point-only own-full-sample version and the replication's Figure 3 slope for reference, all in ER per 10 percentage points of payout. Payout is taken from the predictor year. This check is exploratory: it was added after the published tracker estimates had been inspected and is not a preregistered test.

`robustness.py` adds a two-state VAR with lagged dividend growth. This is specification sensitivity, not a separate significance test. `data_quality.py` evaluates predeclared numerical gates on actual data and produces a coverage/reconciliation figure and table. `cross_update.py` compares rebuilt portfolios with authors' portfolios on overlapping years; discrepancies remain visible and are not claimed as exact replication.

See the generated report and website for current results, coverage and uncertainty.

## Supplementary forecast evaluation

The dashboard adds expanding-window forecasts using the same annual industry/payout portfolios. This supplements Sector ER Tracker, the agreed extension. Scores compare next-year real log-return forecasts with the historical mean and dividend yield on common portfolio-years. The paired stationary bootstrap restarts at calendar gaps and sample endpoints; short runs remain eligible. Settings and the post-review correction are recorded in `config/sector_forecast.json`. Revised accounting and retrospective portfolio formation prevent a real-time forecasting claim.

`sector/forecast_robustness.py` reuses the same features and forecast ledger for four follow-ups: Clark–West tests with Benjamini–Hochberg adjustment, Campbell–Thompson slope-sign and real-bill-floor restrictions, certainty-equivalent gains for a bounded mean-variance investor, and scoring from each configured evaluation start. Real bills come from the Goyal annual file; a hash difference from the reviewed baseline is reported and recorded in the manifest rather than stopping the build. The floor uses origin-year values only, although December CPI is published about two weeks after the year ends. CRSP returns are deflated by FRED CPI and bills by Goyal inflation, which is a small definitional mismatch recorded in the manifest.

`sector/forecast_cumulative.py` adds the time dimension: for each classification and nested comparison, yearly benchmark-minus-model squared-error sums on the same common years as the scores, their cumulative sum and the running OOS R². It refits nothing, and the build stops if a final running R² differs from the reported value by more than 1e-10. Pooled years with more observed sleeves carry more weight, and the curves carry no confidence band.

`sector/forecast_combination.py` adds mean and discounted-MSPE (Stock–Watson) combinations of the two regression forecasts. DMSPE weights are computed per classification from losses summed across its portfolios, discount 0.9, equal until five past target years are scored, and never use the target year or later. Only two nested components are combined, so diversification is limited; the comparison is about stability, not a new predictor.

### Cleaning and research features

`sector_clean` writes typed stock, fiscal-accounting, cash-event and link tables under the configured data directory. `sector_features` separately applies rolling payout windows, accounting timing, historical payer screens and issuer-industry choices. `sector_construct` then forms portfolios, and estimation remains in its own tasks. This separation preserves the existing retrospective timing and portfolio definitions.

## Optional accounting timing sensitivity

`uv run doit sector_timing` rebuilds both timing modes from identical tidy sources, preserving baseline files. It selects the latest prior-calendar-year fiscal close in the reference mode, and the latest fiscal period available on or before formation in the alternative mode. Availability is the maximum publication/filing date and configured lag across every observation in the payout window. A delayed older period cannot replace a newer available period. The existing 730-day freshness limit remains in the availability branch; prior-calendar-year January selections are already younger than that limit.

The standalone report and CSVs appear under `_output/sector/accounting_timing/`. Rerunning the dashboard and final report incorporates their comparison tables. The default pipeline does not automatically execute this optional pair of security-level rebuilds. Intermediates with issuer identifiers remain under the configured private data directory. Aggregate downloads include exact years and missing years, formation eligibility, issuer overlap, formation-weight changes, ER and payout-slope estimates, and forecast omissions.

Common-sample ER comparisons share outcome years across all eight main timing/portfolio combinations. Payout slopes share both industry groups and calendar years. Identical stationary-bootstrap draws are used across timing modes, and timing-change intervals are calculated directly from paired draw differences. Full samples remain separately labelled. Forecast training observations are intersected before refitting each expanding-window model; complete evaluation observations are then matched across modes, including individual pooled sleeves. Training targets precede every test target. Revised accounts make these pseudo-out-of-sample forecasts, and changed memberships imply different realized return targets even on identical keys. This experiment measures construction sensitivity rather than real-time forecast superiority.
