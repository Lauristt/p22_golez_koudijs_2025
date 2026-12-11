# P22: Equity Duration and Predictability

Replication and update of Golez and Koudijs (2025), *Equity duration and predictability*, Journal of Financial Economics **172**, 104114, plus **Sector ER Tracker**, the consultation-agreed extension (see [Extension](#extension)), with supplementary **Sector PayoutForecast** analysis. [Paper DOI](https://doi.org/10.1016/j.jfineco.2025.104114).

Team: Yuting Li (Lauristt), Yiyao Wang (PriscillaWyy), Gary Miao (garymmmjw), and Luke Zhu (1143051639Luke). Each contributor uses their own Git identity.

**[View the published ChartBook website](https://lauristt.github.io/p22-equity-duration-site/index.html)** — replication results, the extension, data documentation, and the generated report.

## Explore the results

ChartBook and Sector ER Tracker are parts of the **same website**:

- [Sector ER Tracker](https://lauristt.github.io/p22-equity-duration-site/sector/) — industry estimates and payout comparisons.
- [Forecast evaluation](https://lauristt.github.io/p22-equity-duration-site/sector/#forecast-evaluation) — supplementary forecasts and downloadable evidence.
- [Statistical tests](https://lauristt.github.io/p22-equity-duration-site/sector/#forecast-robustness) — predictive-accuracy tests and robustness tables.
- [Replication exhibits](https://lauristt.github.io/p22-equity-duration-site/review/replication/index.html) and [complete report](https://lauristt.github.io/p22-equity-duration-site/report/report.pdf).

GitHub Pages shows the **last published build**. Merging source changes does not automatically update it. New sections on a review branch become public only after explicit publication; preview that branch locally first.

## Build the complete submission

Requires Git, [uv](https://docs.astral.sh/uv/), Python 3.12, and a TeX distribution providing `pdflatex` and standard packages (`booktabs`, `longtable`, `pdflscape`, `lmodern`, `hyperref`). TeX Live works on Linux/Windows; MacTeX works on macOS. Fresh retrieval needs your own WRDS access to CRSP, Compustat, CCM and OptionMetrics. Exact replay needs authorized access to the reviewed private snapshot described below. No credentials or licensed input files are shipped.

```sh
git clone git@github.com:Lauristt/p22_golez_koudijs_2025.git
cd p22_golez_koudijs_2025
uv sync --frozen
cp .env.example .env
# Set WRDS_USERNAME and DATA_DIR in .env; configure your WRDS ~/.pgpass.
# Approve Duo when prompted. Use an empty DATA_DIR for fresh retrieval.
uv run doit
uv run doit checks
uv run python src/serve_review.py
```

### Preview locally

After the server command above, open [ChartBook](http://127.0.0.1:8000/), [Sector ER Tracker](http://127.0.0.1:8000/sector/), [forecast evaluation](http://127.0.0.1:8000/sector/#forecast-evaluation), [statistical tests](http://127.0.0.1:8000/sector/#forecast-robustness), or [the report](http://127.0.0.1:8000/report/report.pdf). These addresses serve your local build, not GitHub Pages. Nothing depends on the original author's local filesystem. For pip users: create a Python 3.12 virtual environment, install `requirements.txt`, and run `doit`.

The default `doit` target is `submission`: fetch → clean → replicate/update/extend → enforce validation → generate LaTeX/PDF and execute the notebook → stage aggregate publication outputs → build ChartBook. A repeat run skips unchanged analytical tasks; source comparisons and acceptance checks still run. `uv run doit site` builds the same full review site. With no WRDS access, `uv run doit replicate checks` runs the public original-sample replication and tests, but is **not** the complete submission. CI runs independent offline tests and registry checks in one job, and live-source replication/acceptance plus integration tests in another. A source outage fails the replication job while allowing the offline tests to report their results.

**Choose the reproduction mode before building.** Fresh retrieval requires your own subscriptions and may reflect vendor revisions. Exact replay requires the reviewed snapshot through an authorized channel; the repository does not download or grant access to that private bundle. Follow [the snapshot restore instructions](SOURCE_SNAPSHOTS.md#reproduce-the-reviewed-release) before `doit` for that route. Fixed dates alone cannot guarantee identical bytes across different input vintages or software/TeX environments.

Fresh retrieval builds with the downloaded data even when their hashes differ from the reviewed baseline. Differences are reported in `OUTPUT_DIR/snapshot_verification.json`, including baseline and current hashes. This report does not assert that observations changed: ordering or serialization can also change file bytes. For optional exact replay and refreshing an existing cache, see [Source snapshots](SOURCE_SNAPSHOTS.md).

Data-dependent tests use the configured `DATA_DIR`, including a restored snapshot outside `_data`. They skip only when the required inputs are absent.

Raw downloads are cached and resumed; an initial full WRDS build can take time. The author-package downloader retries transient HTTP/network errors up to four attempts and checks archive integrity and required members, and reports changed member hashes. If Mendeley remains unavailable, replication stops explicitly; run `uv run pytest -q` to check independent code using the inputs available locally. Hash differences are informational; do not loosen scientific validation tolerances to work around an outage. A missing subscription or failed validation stops the dependent work rather than substituting data. The PDF build stops with an installation instruction if `pdflatex` is absent.

## What the pipeline delivers

- Assigned baseline Tables **1, 2, 4, 5, 6, 7** and Figures **1, 3**. Tables 8/9 are outside scope.
- Recent-data versions of the same exhibits. Annual outcomes end in **2025**; accessible OptionMetrics SPX data end in **August 2025**, and the stock cache reaches **September 2026**. Partial 2026 data are not treated as full-year outcomes.
- A paper-aligned stock-level cross-section using established dividend payers, January portfolio formation, terciles and absolute 0.5 payout groups. The available ten-year historical screen limits this reconstruction to **1970–2025**; it is compared against the authors' portfolios over common years rather than silently spliced onto incompatible units.
- Supplementary **Sector PayoutForecast**: expanding-window out-of-sample forecasts of next-year real returns from dividend yield and payout for every industry, within-industry payout group and market-wide payout sort, plus a pooled within-industry model, paired bootstrap intervals, an in-sample mechanism test and blocking timing checks.
- The agreed **Sector ER Tracker**: historical SIC industries, within-industry payout groups, identical monthly industry weights on both sides, common-sample comparison with market-wide sorts, full-sample and trailing-window estimates, joint uncertainty and a richer two-state VAR sensitivity.
- Independent data checks, an explanatory validation table and coverage/reconciliation figure, an executed data-tour notebook, and one generated LaTeX document containing displayed results tables and all publication figures.
- Registered ChartBook dataframes, charts, notebook and report, with source metadata and raw-to-result lineage. Publication staging contains aggregate derived outputs, never individual stock/accounting records or source workbooks.

## Strip measurement sensitivity

`uv run doit strip_method_comparison` compares author, reconstructed and hybrid dividend-strip series over matched historical and extended outcome calendars. It separates the change in strip measurement from the extension of the sample, reports own-sample estimates alongside matched results, and retains gaps and coverage. The generated report and `/review/strip_method_comparison/` review page include ER/EDG contrasts and price/return agreement. This exploratory analysis needs the licensed strip cache; missing inputs stop it explicitly. See [method and direct-input instructions](docs_src/strip_method_comparison.md).

## Extension

**Agreed extension: Sector ER Tracker.** The team confirmed this scope on November 18, 2026 and reaffirmed that forecasting is supplementary during PR #6 review. The tracker asks whether payout-related valuation decompositions persist within industries, helping an equity researcher distinguish payout associations from industry composition and unstable estimation.

### Supplementary forecast evaluation

Sector PayoutForecast builds on the tracker's annual portfolios. It asks whether dividend yield and the lagged ten-year payout ratio improve next-year real-return forecasts beyond the historical mean and dividend yield alone. It is available in the existing dashboard at `/sector/#forecast-evaluation`, with an industry/group selector, observed evaluation years, missing years, scores, intervals, and downloadable evidence.

For each classification and target year, three nested OLS models are refitted on earlier outcomes only:

| Model | Next-year real log return regressed on |
|---|---|
| Historical mean | constant |
| Dividend yield | constant, dp |
| Payout interaction | constant, dp, payout, dp × payout |

A pooled model fits the within-industry Low/High sleeves jointly with sleeve intercepts. Separate classifications include each industry, its payout groups, and the market-wide sorts. OOS R² is one minus the ratio of squared forecast losses on identical portfolio-years; positive values mean lower error. Pooled losses sum across the observed sleeves within each year. The negative interaction coefficient is a motivated supplementary hypothesis, not a direct replication of the paper's decomposition.

`uv run doit sector_forecast` generates the analysis; `uv run doit` builds the integrated dashboard and report. Settings are committed in `config/sector_forecast.json`. Paired stationary-bootstrap intervals use expected block length five years and restart at calendar gaps and sample endpoints, retaining short runs. This corrects the initial circular row-based bootstrap after review; it is not an ex-ante claim. Models are not refitted per draw, and the intervals are descriptive rather than a formal nested-model test. Revised accounts and retrospective portfolio formation make this pseudo-out-of-sample, not a real-time backtest.

**Forecast robustness** (`uv run doit sector_forecast_robustness`, settings in `config/sector_forecast_robustness.json`) asks whether the null result depends on how forecasts are scored:

- *Clark–West (2007) tests.* One-sided MSPE-adjusted tests for each nested comparison correct for the estimation noise that penalizes the larger model. Benjamini–Hochberg q-values account for testing 44 overlapping classifications.
- *Campbell–Thompson (2008) restrictions.* A wrong-sign effective dp slope falls back to the historical mean, and forecasts are floored at an ex-ante real bill rate (year-end T-bill yield less that year's inflation, from the Goyal annual file).
- *Economic value.* A mean-variance investor (risk aversion 3, weight in [0, 1.5]) splits between each portfolio and real bills. The certainty-equivalent gain over the historical-mean investor is in percentage points per year, with no transaction costs.
- *Evaluation start.* Expanding-window forecasts do not depend on the first scored year, so one ledger is scored from 1991, 1996, 2001, 2006 and 2011, and every start is reported. The build checks that this ledger reproduces the baseline forecasts exactly.

The report caption is generated from these outputs.

**When payout helped** (`uv run doit sector_forecast_cumulative`) plots the cumulative squared-error gain of each nested model over its benchmark by target year, in the style of Goyal and Welch (2008), for the pooled within-industry sleeves and the paper-aligned market portfolio. An episode table names the best and worst years, where each curve peaks and how much the single most influential year drives the score. The build checks that every curve's final running R² equals the reported OOS R².

**Combination forecasts** (`uv run doit sector_forecast_combination`, settings in `config/sector_forecast_combination.json`) test the standard remedy for unstable predictors (Rapach, Strauss and Zhou 2010): the equal-weighted average of the dividend-yield and payout-interaction forecasts, and a discounted-MSPE combination whose weights use only years realized before each forecast origin. Both are scored against the historical mean like the single models, whose scores the build reproduces exactly. The cumulative curves, turning points and combination scores also appear on the Sector ER Tracker dashboard under **Timing and combinations**, and the site release check requires their files.

Tests cover independent OLS calculations, training-only centering, future-data perturbations, common scoring samples, and calendar gaps. Null results are retained. The aggregate-market forecast on the authors' long series remains a sensitivity appendix. Neither forecasting exercise replaces Sector ER Tracker as the agreed extension.

### Reading industry magnitudes

The 20/30/40-year and full-sample tables show ER and EDG with intervals, plus a signed ER-minus-industry-mean label. Only All-industry portfolios with identical actual regression years enter the equal-weight reference. The largest shared-year group is used; the table states its size and years. Other samples and Low/High rows retain their estimates without a misleading relative label. Aggregate checks never enter the reference mean. Color describes magnitude, not significance or investment merit. The displayed values and references are downloadable and included in the report.

## What Sector ER Tracker is for

An equity researcher can use it to assess whether payout-related valuation decomposition differences persist within industries and whether those comparisons survive uncertainty and specification changes. ER is a contribution to variation in log dividend-price ratios; it is **not** a return forecast, R-squared, Treasury-duration estimate or trading recommendation. A null result or wide interval is an informative product output.

The primary universe requires positive dividends in all ten preceding calendar years and ten available fiscal observations, plus usable earnings and time-valid CCM links. Negative cumulative earners are excluded.

Cash dividends use ex-date amounts and cumulative share factors to adjust for splits. Monthly portfolio units withdraw cash, and annual returns include those withdrawals. Stock weights drift between January formations; terminal delisting proceeds are reinvested pro rata in survivors. Industry sleeves are recombined with identical equal weights each month. Historical accounts are revised; these results are retrospective, not point-in-time.

## Validation and scientific limitations

`config/published_benchmarks.json` retains the original published-rounding rule: absolute tolerance **0.0051**, exact integer counts, no fitting to target cells. The baseline has reproduced **264** independently computed numeric cells. **Two historical Table 4 smoothing entries remain author-supplied constants**, because early earnings and the separate estimation file are absent; they are excluded from independent acceptance counts. The postwar nominal-growth ratio is now recomputed; its real-growth counterpart is separately disclosed because the paper describes the summaries as real. The two historical entries remain an unresolved replication limitation.

`config/data_validation.json` retains the registered cash/annual-construction gates: numerical identities and weight sums, unique stock-month keys, cash-event matching, and agreement between cash-event yields and independent total/ex-distribution return fields. Every check writes its observation and tolerance. Coverage and filter counts are reported rather than forced to an invented target. Failed gates stop acceptance. The added omission-ledger gate checks a structural identity (zero unexplained omissions); it is a remediation check, not a retrospective claim of preregistration.

The earlier strip-rebuild price diagnostics used exploratory thresholds after viewing historical results. The return correlation is explicitly diagnostic (not marked passed). Missing historical strip prices and returns stay missing; only complete calendar windows enter the overlap estimates. They are explicitly not presented as blind preregistered validation. The current stock rebuild also differs from the authors' prepared portfolios in available history, reporting lag and eligibility. Its overlap correlations, missing earnings years and sample counts are exposed. Missing realized earnings invalidate earnings-dependent summaries; they are not filled with invented values. These limits prevent honestly claiming every rubric item is fully resolved.

The primary uncertainty calculation uses a joint stationary time-series bootstrap with expected block length five annual pairs and a committed seed. Calendar gaps force block restarts, and all four comparison portfolios share draws. Intervals do not cover model misspecification or historical data revisions. Near-zero denominators and discounted terminal-condition failures remain visible. The richer VAR uses the matrix long-run mapping, not the scalar formula applied to a multivariable regression.

## Configuration, reproducibility and sources

Copy `.env.example` to ignored `.env` for **machine facts and credentials only**: `DATA_DIR`, `OUTPUT_DIR`, `WRDS_USERNAME`. Passwords stay in the WRDS/libpq password file. `PGPASSFILE` may point to your own alternative credential file. Do not put secrets in commands, notebooks or Git.

`START_DATE` and `END_DATE` are committed constants in `src/settings.py`; `.env`, environment and command-line date overrides are ignored. The sector annual endpoint derives from END_DATE and is checked against complete source coverage. Workstream lookbacks, stock retrieval cutoff and bootstrap settings are committed JSON configuration. Extending the analysis horizon requires a committed configuration change, not each machine's clock. Author and Goyal downloads report differences from their baseline hashes. The full pipeline compares raw inputs against `config/source_snapshot.json` and reports missing baseline paths, changed bytes and unexpected files without blocking analysis. Actual required inputs and scientific validation remain enforced. Historical vendors can revise data within fixed dates, so fresh builds need not match the reviewed release byte for byte. See [Source snapshots](SOURCE_SNAPSHOTS.md) for reproduction and explicit refresh commands. Generated scientific artifacts avoid run-time timestamps; the local append-only build history is operational metadata.

Sources: [Mendeley package v1](https://doi.org/10.17632/fp6fryn7h3.1), pinned Goyal annual data (`config/update_sources.json`), WRDS CRSP/Compustat/CCM/OptionMetrics, [Kenneth French industry definitions](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html), and [FRED CPIAUCSL](https://fred.stlouisfed.org/series/CPIAUCSL). Every registered dataframe has source descriptions and links in `chartbook.toml`.

Data cleaning is separate from analysis: `ingest.py`, `update_data.py` and `sector/clean.py` produce tidy inputs; `history.py`, `strips.py`, `portfolios.py`, `cross_update.py` and the sector analysis modules estimate results. `submission.py` renders the final artifacts. Source data, PDFs of the paper, credentials and generated reports are ignored by Git.

Retain `.cruft.json`, which records initialization with `cruft create https://github.com/backofficedev/cookiecutter_chartbook`. `uv.lock` pins dependencies; `requirements.txt` is its pip export. Refresh it after a dependency change with `uv export --no-hashes --no-dev --format requirements-txt --output-file requirements.txt`.

## Publication and collaboration

The source repository remains private. The generated site is published separately as the [Equity Duration ChartBook](https://lauristt.github.io/p22-equity-duration-site/index.html) from the public `Lauristt/p22-equity-duration-site` repository. After building and inspecting locally, run `uv run doit publish` with Git/gh authentication to update only its `gh-pages` branch. No WRDS credentials are needed in GitHub Actions, and no raw caches are uploaded. Publication is explicit, never part of an ordinary build. The implementation from PR #4 has been merged into `main`, which is the default branch for the build instructions above. Future substantive changes should use separate branches and teammate-reviewed pull requests; the rubric grades the `main` snapshot at the submission cutoff. Do not rewrite shared history or overwrite a teammate's Git identity.

[Sector methodology](docs_src/sector_methodology.md)

### Publish and verify current results

After teammate review and merging, build the latest `main` with `uv run doit` and inspect the tracker’s **Forecast evaluation** and **Statistical tests** sections. The latter exposes all four robustness checks and complete aggregate CSV downloads. Calculations are unchanged by the presentation layer; individual licensed rows remain private.

Run `uv run doit publish` to update the separate public site. A source merge alone does not deploy it. The build creates `site_release.json` with the source commit, a tracked-worktree-change flag and hashes of required public results. Publication rejects missing sections, empty CSVs, mismatched artifact bytes and a stale source commit. After GitHub Pages finishes deploying, run:

```sh
PYTHONPATH=src uv run python -m p22.site_release --url https://lauristt.github.io/p22-equity-duration-site/ --expected-commit "$(git rev-parse HEAD)"
```

Alternatively dispatch **Check public Pages publication** with that full commit SHA. This checks the actual deployed tracker, forecast and test downloads, PDF and notebook—not just whether the homepage responds. It does not pull fresh WRDS data or change committed analysis dates.

### Cleaning and research features

`sector_clean` writes typed stock, fiscal-accounting, cash-event and link tables under the configured data directory. `sector_features` separately applies rolling payout windows, accounting timing, historical payer screens and issuer-industry choices. `sector_construct` then forms portfolios, and estimation remains in its own tasks. This separation preserves the existing retrospective timing and portfolio definitions.

The [ER uncertainty and conditional power analysis](docs_src/er_uncertainty.md) diagnoses the existing paired intervals and evaluates their finite-sample size, power and coverage. It can run from the public aggregate annual CSV without WRDS credentials using `uv run python -m p22.sector.er_uncertainty --annual /path/to/annual.csv`.

**Accounting timing sensitivity** is an optional experiment: run `uv run doit sector_timing`, then rerun `uv run doit sector final_report` to include its tables in the dashboard and report. The default pipeline does not automatically perform the two extra security-level rebuilds. Settings are in `config/sector_timing.json`; the direct CLI is `uv run python -m p22.sector.accounting_timing --help`.

The experiment rebuilds prior-calendar-year and reporting-availability portfolios from the same tidy sources into isolated private directories. Baseline artifacts and configuration remain unchanged. Reporting availability selects the latest fiscal period released on or before formation, and waits for every constituent of the trailing payout window. Coverage, membership overlap, January formation-weight changes, full-sample and common-year ER, payout slopes, and matched pseudo-out-of-sample forecast scores are exported to `_output/sector/accounting_timing/`. Formation-weight change is not realized trading turnover. Paired intervals reuse the same calendar draws across both modes; forecast training keys are intersected before fitting and the final evaluation ledger is matched by sleeve, origin, target, scope and model.

The generated report includes exact sample years and omissions. Revised histories cannot establish point-in-time availability, and changed portfolio membership changes realized return targets. This is exploratory construction sensitivity. The command fails with a missing-input list if the licensed CRSP/Compustat/CCM cache is unavailable; published baseline aggregates cannot substitute for those rows. Only aggregates enter the dashboard, report and downloads. A freshly retrieved source cache is identified by its hashes and must not be described as the locked release vintage.
