# P22 implementation handoff

Last verified: November 13, 2026. Reviewed commit: `d532e0a` on main.
Workspace: the root of the cloned repository; do not assume a personal absolute path.

## Latest implementation update

The remainder of this file records the pre-implementation audit for context. This section supersedes its statements that the extension is unfinished or the default build requires WRDS.

- Implemented `src/p22/extension.py`, `extension_report.py`, `review_site.py`, and `src/serve_review.py`, with settings in `config/extension.json`.
- The original three-model pitch is preserved. No additive fourth benchmark or alternative proposal was substituted. The pitch DOCX remains untouched.
- Initial training 1946–1980, 42 expanding-window forecasts per model for 1981–2022; OLS and training-only centering at every origin. No forecast clipping.
- Implemented paired circular moving-block loss intervals: five-year blocks, 2,000 draws, seed 2026. These condition on fitted forecasts, with no refitting or formal nested-model test.
- Full-precision exports, validation table/figure, forecast and loss figures, source/code/output hashes, and a searchable local review are generated. Site statements and empirical metrics are computed, not hardcoded.
- The main result is negative: payout interaction RMSE about 18.283 log percentage points versus yield 17.367 and mean 16.329. OOS R² is about −0.108 versus yield and −0.254 versus mean. Inspect generated reports for current results after any changes.
- `uv run doit` now builds the public baseline and extension. `uv run doit site` adds ChartBook and `docs/review/`. `uv run python src/serve_review.py` serves the review on localhost. `uv run doit update` remains optional and credential-dependent.
- Existing strip-update issues below were not repaired as part of this extension. Raw-stock portfolio reconstruction, post-2022 update verification here, final standalone LaTeX report, and instructor agreement remain separate work.
- Verification: all 45 tests passed, including independent OLS, leakage and input/code rebuild tests. A separate temporary checkout with no `.env`, data cache or WRDS credentials downloaded the 4 MB pinned package, built the full site, and produced identical extension metrics. Its second build skipped all unchanged tasks. This exercises relocation on the current OS; Windows/Linux execution has not been observed locally.
- Follow `tests/test_extension.py` and `tests/test_pipeline.py` for forecast leakage, independent OLS, bootstrap reproducibility, local links, relocation and input/code rebuild checks. All work remains local and uncommitted; do not assume these files exist on GitHub until the user requests a reviewed submission.

## User decisions and scope

Read `AGENTS.md` and `CLAUDE.md` first. Attribution for work performed for Lauris is exactly Lauris Li, with no assistant signatures or coauthor trailers. Preserve other contributors' identities. Keep raw/restricted data, secrets, source paper PDFs, screenshots and generated results out of Git. Future substantive work should use teammate-reviewed PRs; this handoff does not authorize a push.

The team has confirmed the existing `Pitch/Extension_Pitch.docx`. Keep its central question and design: does payout information improve annual market-return forecasts beyond dividend yield? Lauris permits small refinements, not a replacement proposal. Alternative duration-monitor ideas discussed earlier were not selected. Instructor approval has not been verified.

The pitch DOCX already had an uncommitted modification before this handoff. It was read but not edited during the code/data audit. Preserve that change. The older implementation plan may differ from the current pitch; use the pitch as the scope authority.

Replication, updating the sample, and the forecasting extension are separate deliverables. The paper motivates the forecasting hypothesis but does not establish that the interaction must work. A negative finding is valid; do not tune specifications until they produce a positive result.

## Verified data readiness

All 19 files in `config/authors_package.json` were present under `_data/authors/original/` and matched their SHA256 pins. The package ZIP and cleaned Parquet files are present locally. These files are ignored and will not arrive with a Git clone.

| Use | Local source | Verified coverage and qualifications |
|---|---|---|
| Tables 1 and 2 | `Golez_Jackwerth_1996_2022.xls` | 324 consecutive months, January 1996–December 2022; no missing cells |
| Historical Tables 4 and 5 | `Data_Netherlands_UK_1602_1812.xls`, `Data_UK_1813_1870.xls`, `Data_US_1871_2022.xls` | Consecutive historical source segments; required price/dividend data available |
| Historical payout | `Dividends_Earnings.xls` | 1660–2022; 67 source missing values in 1813–1879, not newly introduced pipeline failures |
| Figure 1 and extension | `Data_US_1871_2022.xls` | 152 annual rows, 1871–2022; no missing cells |
| Tables 6 and 7 | `Portfolios_Cross_Section.xlsx` | Six prepared portfolios, 1945–2022; missing returns/growth only in the initial 1945 rows |
| Figure 3 | Recomputed tables; `Data_Summary.xlsx` for comparison | Main figure uses computed estimates, not just the authors' frozen summary |

The baseline is a replication from the authors' prepared data. Individual-security records and portfolio membership histories are not present. Rebuilding portfolios from raw CRSP/Compustat/French inputs remains separate work.

Three Table 4 smoothing values remain supplied source constants because the underlying estimation material is missing. Do not claim independent replication of those cells. They are not inputs to the extension.

### Exact pitch inputs are ready

`src/p22/extension_inputs.py` validates and aligns the annual U.S. data:

- At origin t, yield is `log(D_real_t / P_real_t)`.
- Payout is the ratio of dividend sums to earnings sums over t−10 through t−1, using `D_nom_WG` and `E_nom_WG`. It is not the average of ten annual ratios and not dividends divided by retained earnings.
- Target is `log((P_real_(t+1) + D_real_(t+1)) / P_real_t)`.
- Initial training targets 1946–1980 contain 35 complete observations. The earliest training payout window is 1935–1944.
- Evaluation targets 1981–2022 contain 42 complete observations. The first forecast uses origin 1980 and payout years 1970–1979; the last uses origin 2021 and payout years 2011–2020.
- No yield, payout, or target values are missing in either sample. Nominal/real consistency and positive-input checks passed.

No additional WRDS or individual-stock data are needed for this pitch. Historical data vintages are unavailable, so retain the pseudo-out-of-sample qualification. A one-year earnings lag does not remove historical revisions.

## Implementation status

### Baseline replication

Python modules under `src/p22/` reproduce Tables 1, 2, 4, 5, 6, 7 and Figures 1, 3. PyDoit tracks content changes, builds validation and a local HTML report, and records hashes. On this audit, `uv run doit provenance` successfully rebuilt the baseline. The resulting validation summary reported 263 recomputed numeric cells, zero differences beyond tolerance, and passing data checks; three supplied constants are excluded.

Outputs: `_output/replication/index.html`, `tables/`, `figures/`, `validation/`, and `provenance/`.

### Forecasting extension

Input validation and alignment exist in `src/p22/extension_inputs.py`, with tests in `tests/test_extension_inputs.py`. This module does not estimate models and is not yet an extension task in `dodo.py`.

`Pitch/experiments/two_year_regression.py` is the earlier exploratory experiment: train on 1946–2020, keep coefficients fixed, and forecast 2021 and 2022 using updated predictors. It compares mean, yield, yield plus payout, and yield plus payout plus interaction. It is not the pitch's expanding-window evaluation.

The exploratory interaction coefficient was approximately −0.014 with HAC p-value 0.983. Test RMSE was about 21.104 log percentage points for yield plus payout versus 21.098 with interaction. These two years do not establish predictive value or refute the paper. They have already been examined and must not be described as an untouched holdout.

Not implemented yet: the full 1981–2022 expanding-window forecast loop, paired five-year-block bootstrap loss comparisons, full forecast/coefficient ledger, extension-specific generated report/figures, and their PyDoit/ChartBook integration.

### Sample updates

Code exists for annual Goyal updates through the committed 2025 endpoint and OptionMetrics/CRSP strip reconstruction. Relevant modules: `update_data.py`, `pull_wrds.py`, `strip_construction.py`, `update.py`.

At this audit, `_data/goyal/`, `_data/wrds/`, `us_updated.parquet`, `strips_rebuilt.parquet`, `strips_updated.parquet`, and the update output reports were absent locally. README results through 2025/August 2025 are prior contributors' reports, not results independently reproduced in this audit. Do not say that update code is missing, or that its reported results have been verified here.

Tables 6 and 7 have not been updated beyond the authors' sample. The final report and completed empirical ChartBook publication also remain outstanding.

## Code issues identified for follow-up

These were identified by inspection, not repaired in this handoff:

1. `update.py:strip_tables` fills missing reconstructed strip returns with zero and interpolates missing prices for the historical comparison. Missing returns are not zero returns; review sample handling before treating the comparison as validation.
2. `update_data.py:splice_strips` removes months missing prices/returns before chaining CPI and calculating trailing dividends. There is no explicit post-filter continuity check. An interior gap can make 12 observations differ from 12 months and omit inflation compounding. Add failure-case tests and an explicit treatment of gaps. Also review `strategy_returns` for nonconsecutive dates.
3. Default `replicate` and `accept` depend on the WRDS update. A clean clone without credentials therefore cannot complete the default command, despite the public baseline and no-credentials extension goal. Consider separating the public baseline from optional restricted-data updates.
4. The cached Goyal workbook is read by update code but is not a direct PyDoit file dependency. Changes to it alone may not trigger a rebuild. Audit the update dependency chain and provenance coverage as part of integration.
5. Strip thresholds were chosen after comparing the reconstruction with the authors' series, as the code acknowledges. Treat them as quality controls, not blind independent validation. Return correlation is informational rather than a blocking check.

README drift: its Extension section still proposes a duration monitor, conflicting with the team-selected pitch. Other paragraphs mix pending and implemented WRDS updates. Reconcile documentation when implementing the extension, preserving the distinction between contributor-reported and locally verified results.

## Recommended continuation within the agreed pitch

1. Reuse `extension_inputs.build_features`; avoid maintaining a second inconsistent feature definition from the exploratory script.
2. Implement expanding training: initial target years 1946–1980; predict 1981, append the newly observed return, then repeat through 2022. For each origin, estimate and center using only its training sample. Keep the pitch's three models.
3. A small refinement suggested to Lauris, not yet applied to the pitch, is an additional yield-plus-payout benchmark without interaction. This isolates payout's main effect from its interaction. Preserve the three-model scope unless this refinement is adopted.
4. Export every origin, target year, training cutoff, forecast, realized return, error, and coefficient. Compute forecast-loss comparisons against both mean and yield benchmarks, plus the proposed paired five-year-block bootstrap intervals. Specify reproducible resampling details and seed before the main run. With 42 outcomes, communicate uncertainty carefully.
5. Add meaningful forecast leakage, timing, and dependency-rebuild tests; the existing input tests alone do not verify a forecast loop.
6. Integrate outputs into PyDoit and the report with explicit data/code dependencies and hashes, and provide the no-credentials example. Include a validation table and figure with findings explained.
7. Retain the pitch's pseudo-out-of-sample language. Document the prior exploratory exercise rather than promising that all models/dates were selected before any estimation.

## Verification commands and limits

Run from the repository root:

```bash
# Public-data baseline, without invoking the restricted update
uv run doit provenance

# Extension input checks
uv run pytest -q tests/test_extension_inputs.py

# Focused numerical, input, settings and update-construction tests
uv run pytest -q tests/test_extension_inputs.py tests/test_settings_dates.py tests/test_update.py tests/test_strip_construction.py tests/test_econometrics.py

# Earlier exploratory exercise only
uv run python Pitch/experiments/two_year_regression.py
```

Observed during this review: focused suite 33 passed; extension-only suite 13 passed; baseline rebuild succeeded with 263 matching recomputed cells. Full WRDS-dependent integration/update was not run. Passing synthetic construction tests does not verify the empirical strip update. The exploratory script was inspected, not rerun during the latest data audit.

Update this handoff after material implementation or verification changes. Recheck local files rather than assuming ignored datasets are shared across teammates' machines. No document here grants permission to contact teammates, send messages, publish, or push changes.

## November 17, 2026: Sector ER Tracker branch

Implementation lives on `feature/sector-er-tracker`. Read `docs_src/research/sector_tracker.md` for commands, source schemas, decisions and outstanding scientific validation. WRDS extraction succeeded; no new credentials were saved. Pipeline stages are separately content-dependent; source caches are dated and resumable. Local review is `/sector/` after `uv run doit sector_site`. The default public build does not invoke this licensed pipeline. In particular, do not infer completion of a literal cash-dividend replication from the working proxy-based report. The pre-existing pitch DOCX modification is intentionally left uncommitted.

The final median rule assigns ties to low payout, preserving zero-payout firms together. The completed first run has 51 common annual pairs (1975–2025); the industry-neutral low-minus-high ER interval spans zero. Treat this as a proxy-based exploratory result.

## November 18, 2026: direction investigation

Read `docs_src/research/sector_direction_audit.md` before interpreting the sector table. The prototype includes nonpayers, unlike the paper's established-dividend-payer screen. A controlled market-wide median rerun requiring dividends in all ten fiscal years changes low-minus-high ER from -0.401 to +0.077 (1975–2025); terciles reduce this to about +0.007. This does not validate the remaining construction or establish statistical significance. `src/p22/sector/investigate.py` reproduces cached-source ablations. Production settings and website results were deliberately not changed during the audit. The old industry-composition interpretation is premature until a paper-compatible stock-level benchmark is established.

## November 18, 2026 — full rubric pipeline (supersedes earlier status)

The user confirmed **Sector ER Tracker** was agreed with the instructor. README and AGENTS now record that decision. The default `uv run doit` builds the full licensed-data submission; `uv run doit replicate checks` is the public-data CI profile only.

Implemented separate cash-event cleaning, split-adjusted annual portfolios, prior ten-year dividend-payer screens, matching industry weights, stationary-block paired uncertainty and two-state VAR sensitivity. Fixed handling of delisting proceeds. The same updated Table 6/7 and Figure 3 outputs are generated from rebuilt stock portfolios, with overlap diagnostics and missing-earnings disclosure. The other assigned exhibits update through their source-specific available endpoints.

Seven observed-data gates, a coverage/reconciliation figure and table, one generated TeX/PDF, an executed data-tour notebook and registered ChartBook assets are integrated into the task graph. Publication manifests invalidate the site when staged outputs change. Generated logs and stock-level files are excluded from publication. Full build and 56 tests passed during this work; consult CI and the current output manifests after changes.

The source stays on `feature/sector-er-tracker`, not main. User authorized a separate public generated-site repository after GitHub rejected Pages for the private source repository's plan. `uv run doit publish` targets only `Lauristt/p22-equity-duration-site`, branch `gh-pages`. No force pushes or private-source publication are needed.

Unresolved scientific limitations: three Table 4 smoothing constants; exploratory earlier strip thresholds; stock reconstruction starts in 1970 and does not exactly reproduce the authors' upstream portfolios; revised accounting and sparse common-year coverage limit interpretation. Do not claim 115/115 or silently adjust thresholds. The baseline independently matches 263 cells; those supplied constants are excluded. Preserve the user's pre-existing change to `Pitch/Extension_Pitch.docx`.

## November 18, 2026 — independent rubric audit

See `RUBRIC_AUDIT.md`, which supersedes any implication above that existing-workspace build success establishes clean-clone readiness. A fresh clone with copied raw caches and alternate data/output roots fails at `sector_clean` because the sector output directory does not exist when filter_counts.csv is written. The independent reviewer confirmed scientific-validation limitations. Instructor `jmbejara` currently has no private-repo access/invitation, main remains behind the feature branch, and PR #4 has no recorded review. Only the website eyebrow label was removed; no scientific fixes or merge were performed.


## November 18 remediation (supersedes the earlier audit status)

Read REMEDIATION.md and SOURCE_SNAPSHOTS.md. The clean-output bug is fixed; an isolated full-submission test now covers it. Source hash verification fails on missing/changed/unexpected inputs. Sector annual dates derive from settings.END_DATE. Report/registry inventory and captions are expanded, and missing portfolio-years have an explicit ledger. The suite passed 64 tests including the licensed-cache build. Baseline acceptance now covers 264 computed cells, with two historical smoothing constants excluded. The postwar smoothing convention discrepancy is disclosed. Exact early stock reconstruction and end-of-day strip equivalence remain scientific limitations, not resolved merely by passing engineering tests. Instructor access, main-branch merge and teammate review are outside the authorized fixes. Preserve the pre-existing Pitch document change.


## November 18 CI source-outage repair

CI failures at f675026 occurred in the author-package fetch before pytest, with Mendeley HTTP 500 reproduced locally. The downloader now retries transient failures (four attempts), validates all required archive members before promotion/extraction, and cleans rejected partial downloads. Synthetic downloader tests cover recovery, persistent outages, permanent HTTP errors, malformed/missing/duplicate/hash-mismatched members, and preservation of local edits. CI separates offline tests/registry checks from live-source replication; the latter must stay failed during a provider outage, never be silently skipped. An empty-cache isolated test run passed 72 tests with four documented data-dependent skips. Local cached-source full verification is distinct from a fresh online download.
