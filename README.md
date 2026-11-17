# P22: Equity Duration and Predictability

Replication and extension of Benjamin Golez and Peter Koudijs (2025), *Equity duration and predictability*, Journal of Financial Economics **172**, 104114. [Paper DOI](https://doi.org/10.1016/j.jfineco.2025.104114).

**Status: Python baseline and PayoutForecast implemented.** Tables 1, 2, 4, 5, 6, 7 and Figures 1, 3 are generated from the authors’ Mendeley package. All 263 independently recomputed numeric table cells match published rounding; three Table 4 smoothing values remain explicitly labeled source constants. Tables 4, 5 and Figure 1 are updated through 2025 and Tables 1, 2 through August 2025 (see Update). Updating Tables 6 and 7, raw-stock reconstruction, and the final report remain future work. The team-selected annual forecasting extension and local review site are implemented. See [implementation and audit](REPLICATION.md).

## Team

Lauris Li (Yuting Li; Lauristt), Yiyao Wang (PriscillaWyy), Gary Miao (garymmmjw), Luke Zhu (1143051639Luke). Setup commits use Lauris Li; each teammate should use their own author identity for subsequent work.

## Clean-clone setup

Requires Git and [uv](https://docs.astral.sh/uv/). The project uses Python 3.12 and a committed lockfile. No MATLAB/LaTeX installation is needed. The default build uses the public authors’ package for the baseline and extension; no WRDS credentials are needed. The separate optional update needs CRSP and OptionMetrics access; see Update.

```bash
git clone git@github.com:Lauristt/p22_golez_koudijs_2025.git
cd p22_golez_koudijs_2025
uv sync --frozen
uv run doit site
uv run python src/serve_review.py
```

Open `http://127.0.0.1:8000/review/` while the server is running. Use `--port 8001` if port 8000 is occupied. All paths are resolved from the repository or configured data/output directories, not the original author’s laptop.

`uv run doit` downloads missing pinned inputs, cleans them, estimates the assigned exhibits and extension, and validates them. `uv run doit site` also builds the ChartBook documentation and assembles the local review under `docs/review/`. A second run skips unchanged work. `uv run doit accept` checks published-value agreement; `uv run doit checks` tests numerical methods and dependency rebuilding. For continuous local rebuilding, run `uv run python src/watch_pipeline.py`. The separate ChartBook site builds with `uv run doit site`. Template example analyses are not executed.

The baseline implementation is included on `main`. Raw inputs, generated outputs and personal study materials remain local and untracked.

For pip users, `requirements.txt` is exported from `uv.lock`; use Python 3.12 and a virtual environment, install with `pip install -r requirements.txt`, then run `doit`. To update dependencies, update `pyproject.toml`, run `uv lock`, and regenerate requirements with `uv export --no-hashes --no-dev --format requirements-txt --output-file requirements.txt`.

## Assigned scope

| Exhibit | Paper page | Workstream |
|---|---:|---|
| Table 1 | 4 | Strip/market summary statistics |
| Table 2 | 5 | Strip/market predictive regressions |
| Table 4 | 7 | Historical summary statistics |
| Figure 1, both panels | 8 | Payout and dividend-price history |
| Table 5 | 9 | Historical predictive regressions |
| Table 6 | 10 | Portfolio summary statistics |
| Table 7 | 10 | Portfolio predictive regressions |
| Figure 3 | 11 | Combined ER/payout summary |

Tables 8 and 9 are excluded.

## Data and configuration

[Authors' package, version 1](https://data.mendeley.com/datasets/fp6fryn7h3/1) is the first benchmark. Additional sources: Benjamin Golez's dividend-strip series; Golez-Koudijs (2018) historical series; CRSP and Compustat via WRDS; Davis-Fama-French book equity from Kenneth French. The course permits CRSP S&P 500 returns in place of Datastream. Package ingestion is implemented and pinned by file hashes; WRDS pulls and recent-data update code are implemented separately; their inputs are not included in a clone. Original inputs and outputs stay ignored locally because the package includes third-party data restrictions.

Optional ignored `.env` sets machine facts only: `DATA_DIR`, `OUTPUT_DIR` and `WRDS_USERNAME` (see `.env.example`; defaults live in `src/settings.py`). The analysis window `START_DATE`/`END_DATE` is a committed constant in `src/settings.py` and is never read from `.env`, environment variables or the command line, so the same commit always builds the same outputs. The replication always uses the paper's sample through 2022 (`baseline_end_year` in `config/replication.json`). `END_DATE` (currently 2025-12-31) sets how far the separately labelled update runs. Every doit task lists `src/settings.py` as a file dependency, so changing `END_DATE` reruns the pipeline; the update stops with a clear error if the pinned source does not cover the new year.

## Pipeline and next steps

Retain `.cruft.json`: this project was generated using `cruft create https://github.com/backofficedev/cookiecutter_chartbook`. Use `uv run cruft check` before reviewing future template updates.

The implemented dependency graph is original files → cleaned Parquet → estimates → figures → validation/report → hash history. `config/replication.json` contains baseline settings; `config/published_benchmarks.json` supplies validation references only, never estimator inputs.

## Update (Tables 1, 2, 4, 5 and Figure 1)

All update outputs are under `_output/replication/update/` (`tables/`, `figures/`, `comparison.csv`, `summary.json`, `source_checks.json`, `strip_source_checks.json`). The paper-sample replication is unchanged.

**Tables 4, 5 and Figure 1, through 2025.** The authors' U.S. 1871–2022 price, dividend and earnings columns are identical to the annual `price`, `d12` and `e12` series of Goyal, Welch and Zafirov (2024), and the authors' CPI growth equals Goyal's `infl` for 1914–2022. The pipeline downloads Goyal's pinned `Data2025.xlsx` (hash in `config/update_sources.json`), checks that overlap with a 1e-12 tolerance fixed in advance, appends 2023–`END_DATE`, and reruns the replication code.

**Tables 1 and 2, through August 2025.** No public dividend-strip series extends past 2022, so strips are rebuilt from WRDS: month-end SPX quotes from OptionMetrics (last available month 2025-08) and the CRSP S&P 500 file (`src/p22/pull_wrds.py`, cached in `_data/wrds/`). `src/p22/strip_construction.py` regresses call-minus-put mid prices on strike for each expiry (Theil–Sen; strikes 0.85–1.15 of the index; spreads at most 10% of the mid), which gives the strip price and the option-implied discount factor. It then projects each month's prices to be nondecreasing in maturity (dividends are nonnegative), interpolates the 18-month price and rolls the held strip every January and July, as in the paper. Months after 2022 are appended to the authors' file.

Validation against the authors' 1996–2022 series: the rebuilt 18-month strip price has correlation 0.988 and a median gap of 2.7%; the CRSP index equals the authors' index; and CRSP-implied monthly dividends are within 1.2% (median). Recomputing Tables 1/2 for 1996–2022 with the rebuilt strips (`update/strip_rebuild_1996_2022/`) gives strip ER 0.62, EDG 0.35 and D/P 67.2% (paper: 0.56, 0.40, 67.0%). Monthly strip returns are noisier than the authors' (correlation 0.54) because end-of-day quotes replace their intraday matches. These tolerances were chosen while making this comparison, not blind. The 2023–2025 months are about three times as volatile as earlier ones, so the strip update is less reliable than the market update.

**Did the results hold up?** For the market, the decomposition holds: through 2025 the post-1945 expected-return share is 0.89 (paper sample 0.91) and the dividend-growth share 0.12 (0.10). Return predictability alone is weaker: the post-1945 return t-statistic falls from 2.10 to 1.69. For strips, through August 2025 the strip ER is 0.77 against 0.96 for the market (paper: 0.56 vs 0.96). The short-duration claim still has the smaller expected-return share, but the gap narrows, and the noisier post-2022 strip data likely bias the strip ER upward (Section 2.2 of the paper). Table 4 smoothing is left blank where its sample changed. Tables 6 and 7 are not yet updated; they need a CRSP/Compustat portfolio rebuild.

**WRDS.** The strip update needs a WRDS account with CRSP and OptionMetrics. Set `WRDS_USERNAME` in `.env` and store the password through the WRDS `~/.pgpass` setup. The optional `uv run doit update` caches the WRDS files; later update runs reuse them. The public baseline and extension do not depend on this task. CI builds the public-data site and runs tests.

Next: reconstruct restricted raw-security portfolios from CRSP/Compustat (WRDS coverage now runs through 2025), update the strip and cross-section exhibits, recover the missing smoothing-estimation code, register approved outputs for publication, and complete the final submission materials.

Future work should go through teammate-reviewed pull requests. Every member must author at least one merged PR and review a teammate's PR under the course rubric.

## Extension

**Team-selected PayoutForecast is implemented; instructor approval has not been verified.** It compares the historical mean, dividend yield, and yield plus lagged payout and their interaction. Initial training targets are 1946–1980; expanding-window evaluation targets are 1981–2022. Payout is the ratio of ten-year dividend sums to earnings sums, ending one year before the forecast origin. Centering uses each training window only.

Run `uv run doit extension` for the standalone audit, or `uv run doit site` for the full review. Dates and resampling settings are committed in `config/extension.json`. Outputs under `_output/replication/extension/` include every forecast, coefficients and training centers, features, model metrics, loss comparisons, validation checks, figures and a hash manifest. The source dataset contract and timing checks are in `src/p22/extension_inputs.py`; compatible annual data must retain those field definitions and units.

The report computes out-of-sample R² against both benchmarks and conditional percentile intervals using 2,000 paired circular five-year-block resamples (seed 2026). It reports negative findings without changing the model. Intervals condition on the fitted forecast sequence and do not refit models or provide a formal nested-model test. The historical data are revised, and 2021–2022 were already examined in a separate exploratory exercise; do not describe the entire evaluation as an untouched holdout.

The website is generated from results, with no hardcoded empirical estimates. Changing tracked inputs, estimation code or configuration causes PyDoit to rebuild affected outputs; unchanged runs skip work. Generated pages and source data remain ignored. This local review does not automatically publish or verify the optional post-2022 update.

## Site and CI

`uv run doit site` builds the initial ChartBook site. GitHub Actions runs tests and a documentation build on pushes and PRs. A separate manual Pages workflow deploys `docs/` after GitHub Settings > Pages > Source is set to GitHub Actions. The setup site contains no paper screenshots or restricted data. Publishing the initial site does not imply the replication is complete.

## Milestones

Consultation by November 13, 2026; final group meeting by December 11, 2026. The graded main-branch snapshot is 24 hours before the booked final meeting. Meetings are not booked by this setup.

[Assignment](https://finm-32800.github.io/FinalProject/potential_final_projects.html) | [Rubric](https://finm-32800.github.io/FinalProject/final_project_rubric.html)

## Optional Sector ER Tracker prototype

A separate stock-level industry extension is available on the feature branch. With your own WRDS credentials, run `uv run doit sector_site`, then `uv run python src/serve_review.py` and open <http://127.0.0.1:8000/sector/>. It uses current CRSP data through September 2026 and complete annual outcomes through 2025. Raw data and the licensed local review are not pushed or included in the public build.

This first implementation uses an explicitly labeled effective-distribution proxy, not validated cash dividends. The strict industry-neutral comparison enforces a common sample and minimum observation requirement. See [construction, reproduction and remaining validation](docs_src/research/sector_tracker.md). The existing paper replication and PayoutForecast extension remain separate.
