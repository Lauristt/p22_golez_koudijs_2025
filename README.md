# P22: Equity Duration and Predictability

Replication and update of Golez and Koudijs (2025), *Equity duration and predictability*, Journal of Financial Economics **172**, 104114, plus **Sector PayoutForecast**, the consultation-agreed extension (see [Extension](#extension)), and its companion **Sector ER Tracker**. [Paper DOI](https://doi.org/10.1016/j.jfineco.2025.104114).

Team: Yuting Li (Lauristt), Yiyao Wang (PriscillaWyy), Gary Miao (garymmmjw), and Luke Zhu (1143051639Luke). Each contributor uses their own Git identity.

**[View the published ChartBook website](https://lauristt.github.io/p22-equity-duration-site/index.html)** — replication results, the extension, data documentation, and the generated report.

## Build the complete submission

Requires Git, [uv](https://docs.astral.sh/uv/), Python 3.12, and a TeX distribution providing `pdflatex` and standard packages (`booktabs`, `longtable`, `pdflscape`, `lmodern`, `hyperref`). TeX Live works on Linux/Windows; MacTeX works on macOS. Fresh retrieval needs your own WRDS access to CRSP, Compustat, CCM and OptionMetrics. Exact replay needs authorized access to the reviewed private snapshot described below. No credentials or licensed input files are shipped.

```sh
git clone git@github.com:Lauristt/p22_golez_koudijs_2025.git
cd p22_golez_koudijs_2025
uv sync --frozen
cp .env.example .env
# For exact release replay, obtain the reviewed snapshot through an approved
# institutional channel, then restore into a NEW directory:
uv run python src/snapshot_bundle.py restore /path/to/release.snapshot.zip --data-dir ./release_data
# Set DATA_DIR=release_data in .env. No WRDS connection is needed for replay.
uv run doit
uv run doit checks
uv run python src/serve_review.py
```

Open <http://127.0.0.1:8000/> for ChartBook, `/sector/` for the agreed extension, and `/report/report.pdf` for the complete generated report. Nothing depends on the original author's local filesystem. For pip users: create a Python 3.12 virtual environment, install `requirements.txt`, and run `doit`.

The default `doit` target is `submission`: fetch → clean → replicate/update/extend → enforce validation → generate LaTeX/PDF and execute the notebook → stage aggregate publication outputs → build ChartBook. A repeat run skips unchanged analytical tasks; source-integrity and acceptance gates still run. `uv run doit site` builds the same full review site. With no WRDS access, `uv run doit replicate checks` runs the public original-sample replication and tests, but is **not** the complete submission. CI runs independent offline tests and registry checks in one job, and live-source replication/acceptance plus integration tests in another. A source outage fails the replication job while allowing the offline tests to report their results.

For fresh retrieval instead of exact replay, set WRDS_USERNAME in `.env`, configure your WRDS `~/.pgpass`, and follow the explicit refresh procedure in [Source snapshots](SOURCE_SNAPSHOTS.md). Do not expect a newly revised vendor extract to match a historical release.

Raw downloads are cached and resumed; an initial full WRDS build can take time. The author-package downloader retries transient HTTP/network errors up to four attempts and validates all required member hashes before accepting an archive. If Mendeley remains unavailable, replication stops explicitly; run `uv run pytest -q` to check independent code using the inputs available locally. Do not bypass source hashes or loosen tolerances to work around an outage. A missing subscription or failed validation stops the dependent work rather than substituting data. The PDF build stops with an installation instruction if `pdflatex` is absent.

## What the pipeline delivers

- Assigned baseline Tables **1, 2, 4, 5, 6, 7** and Figures **1, 3**. Tables 8/9 are outside scope.
- Recent-data versions of the same exhibits. Annual outcomes end in **2025**; accessible OptionMetrics SPX data end in **August 2025**, and the stock cache reaches **September 2026**. Partial 2026 data are not treated as full-year outcomes.
- A paper-aligned stock-level cross-section using established dividend payers, January portfolio formation, terciles and absolute 0.5 payout groups. The available ten-year historical screen limits this reconstruction to **1970–2025**; it is compared against the authors' portfolios over common years rather than silently spliced onto incompatible units.
- The agreed **Sector PayoutForecast**: expanding-window out-of-sample forecasts of next-year real returns from dividend yield and payout for every industry, within-industry payout group and market-wide payout sort, plus a pooled within-industry model, paired bootstrap intervals, an in-sample mechanism test and blocking timing checks.
- The companion **Sector ER Tracker**: historical SIC industries, within-industry payout groups, identical monthly industry weights on both sides, common-sample comparison with market-wide sorts, full-sample and trailing-window estimates, joint uncertainty and a richer two-state VAR sensitivity.
- Independent data checks, an explanatory validation table and coverage/reconciliation figure, an executed data-tour notebook, and one generated LaTeX document containing displayed results tables and all publication figures.
- Registered ChartBook dataframes, charts, notebook and report, with source metadata and raw-to-result lineage. Publication staging contains aggregate derived outputs, never individual stock/accounting records or source workbooks.

## Extension

**Agreed at the consultation (week 7):** PayoutForecast, applied across stock classifications. The question is whether information available at each year-end, the log dividend-price ratio and the lagged ten-year payout ratio, improves forecasts of next-year real returns beyond the historical mean and beyond dividend yield alone, and whether that differs across classifications of stocks. The paper shows a larger in-sample expected-return share for low-payout (long-duration) equity; it does not test whether that becomes a usable forecasting rule.

**What we built.** `src/p22/sector/forecast.py` (`uv run doit sector_forecast`) uses the annual sector portfolios built for Tables 6/7: French-12 industries with low/high payout groups inside each industry, market-wide payout sorts and the paper-aligned terciles and 0.5 split. For every classification and every target year from 1996 to the last complete year, it refits three nested OLS models on earlier outcomes only:

| Model | Next-year real log return regressed on |
|---|---|
| Historical mean | constant |
| Dividend yield | constant, dp |
| Payout interaction | constant, dp, payout, dp × payout |

A pooled model fits all within-industry payout sleeves jointly with one intercept per sleeve, so cross-sectional payout differences inform the slopes. An in-sample pooled regression with year-clustered errors tests the paper's sign (a negative dp × payout coefficient). The aggregate-market version on the authors' 1871–2022 series (`src/p22/extension.py`, evaluated 1981–2022) is kept as the single-series form of the same question.

**Who would use it.** An asset-allocation or equity researcher deciding whether to add payout information to a dividend-yield forecasting model for a sector or style portfolio. They can rerun it with new data by changing `END_DATE`, and inspect every forecast's training cutoff in the ledger.

**How we know it worked.** Settings (first target year, minimum 20 training years, bootstrap block length and seed) are committed in `config/sector_forecast.json` before results. Success is reproducible delivery, not a positive sign: out-of-sample R² against both benchmarks on identical years, 95 percent paired block-bootstrap intervals, and blocking checks that later data never change earlier forecasts. A null or negative result is reported as the answer. An exploratory pilot on the authors' payout portfolios (1981–2022) was run before the settings were committed and also found negative out-of-sample R².

**Change in emphasis.** After the consultation the pipeline was first built around Sector ER Tracker, an in-sample decomposition by industry. It now serves as the companion explanation of where predictability appears in sample; the forecasting question above is the agreed deliverable.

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

`START_DATE` and `END_DATE` are committed constants in `src/settings.py`; `.env`, environment and command-line date overrides are ignored. The sector annual endpoint derives from END_DATE and is checked against complete source coverage. Workstream lookbacks, stock retrieval cutoff and bootstrap settings are committed JSON configuration. Updating data requires a reviewed configuration change, not each machine's clock. Author and Goyal downloads have fixed source hashes. All raw inputs are additionally locked by expected SHA-256 in config/source_snapshot.json; the full pipeline fails on missing, changed or unexpected files. Historical vendors can revise data, so a fresh pull may fail the lock and require a reviewed refresh. See [Source snapshots](SOURCE_SNAPSHOTS.md) for reproduction and explicit refresh commands. Generated scientific artifacts avoid run-time timestamps; the local append-only build history is operational metadata.

Sources: [Mendeley package v1](https://doi.org/10.17632/fp6fryn7h3.1), pinned Goyal annual data (`config/update_sources.json`), WRDS CRSP/Compustat/CCM/OptionMetrics, [Kenneth French industry definitions](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html), and [FRED CPIAUCSL](https://fred.stlouisfed.org/series/CPIAUCSL). Every registered dataframe has source descriptions and links in `chartbook.toml`.

Data cleaning is separate from analysis: `ingest.py`, `update_data.py` and `sector/clean.py` produce tidy inputs; `history.py`, `strips.py`, `portfolios.py`, `cross_update.py` and the sector analysis modules estimate results. `submission.py` renders the final artifacts. Source data, PDFs of the paper, credentials and generated reports are ignored by Git.

Retain `.cruft.json`, which records initialization with `cruft create https://github.com/backofficedev/cookiecutter_chartbook`. `uv.lock` pins dependencies; `requirements.txt` is its pip export. Refresh it after a dependency change with `uv export --no-hashes --no-dev --format requirements-txt --output-file requirements.txt`.

## Publication and collaboration

The source repository remains private. The generated site is published separately as the [Equity Duration ChartBook](https://lauristt.github.io/p22-equity-duration-site/index.html) from the public `Lauristt/p22-equity-duration-site` repository. After building and inspecting locally, run `uv run doit publish` with Git/gh authentication to update only its `gh-pages` branch. No WRDS credentials are needed in GitHub Actions, and no raw caches are uploaded. Publication is explicit, never part of an ordinary build. The implementation from PR #4 has been merged into `main`, which is the default branch for the build instructions above. Future substantive changes should use separate branches and teammate-reviewed pull requests; the rubric grades the `main` snapshot at the submission cutoff. Do not rewrite shared history or overwrite a teammate's Git identity.

[Sector methodology](docs_src/sector_methodology.md)
