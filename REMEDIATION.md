# Rubric remediation — November 18, 2026

This records corrections to RUBRIC_AUDIT.md, not a claim of full marks. Instructor access, merging to main and teammate review were explicitly excluded by Lauris. All source changes remain on feature/sector-er-tracker. The existing Pitch/Extension_Pitch.docx change is not part of this work.

## Implemented

- Fixed the first-build missing output-directory failure. The full integration test copies only sources and the licensed raw snapshot into an empty checkout, uses different data/output roots, builds the PDF and website, then checks that the second run only executes the acceptance and source-integrity gates. This is distinct from a fresh online vendor extraction.
- Locked raw-input hashes separately from machine paths. Missing, changed or unexpected inputs stop the full build. Refresh produces an explicit review candidate; it cannot silently overwrite the approved lock. SOURCE_SNAPSHOTS.md explains exact-vintage access and software-version limitations.
- Derived the sector annual endpoint from committed END_DATE and rejected dates beyond complete stock-source coverage. A read-only provider audit confirms monthly stocks through September 2026, S&P 500 through December 2025 and SPX options through August 2025. The accessible provider has no 2026 OptionMetrics table. Complete annual stock outcomes end in 2025.
- Added independently calculated OLS/geometric-sum checks for VAR estimates, paired-comparison tests, calendar-coverage classification and source-drift tests.
- Added a portfolio-year coverage ledger and a gate against unexplained omissions. Explained missing years remain disclosed; this is not a claim of complete coverage.
- Removed interpolation and zero-return filling from the strip overlap comparison. Incomplete annual windows are excluded explicitly. The low monthly return correlation is now a diagnostic, not a falsely passing acceptance test; earlier exploratory thresholds remain identified as exploratory.
- Recomputed postwar Table 4 smoothing from annual inputs. Nominal growth reproduces the printed value, whereas real growth produces a different ratio. Both conventions are disclosed because the paper describes the summaries as real. Two historical supplied entries remain excluded from independent acceptance. The acceptance count is now 264 computed numeric cells.
- Registered all 11 retained figures and 33 dataframes, added the full numerical acceptance comparison and coverage ledger to the generated report, and replaced generic captions with generated findings and qualifications.

## Remaining scientific limitations

These cannot honestly be called resolved by stronger engineering:

1. **Two historical Table 4 smoothing entries:** the supplied author data do not include early annual earnings. The author's additional historical package has price/dividend/CPI data and a rolling payout ratio, not enough to identify the missing annual earnings. Need the underlying earnings series or the separate smoothing calculation. Do not manufacture it by inverting a rolling ratio.
2. **Independent stock reconstruction:** starts in 1970 rather than 1945 because of the configured stock start and missing pre-1950 clean-surplus implementation, and does not exactly reproduce the authors' prepared portfolios. Earlier CRSP data are accessible; see the follow-up investigation below. Dividend-growth overlap is weak for some groups. The conservative accounting publication lag, eligibility rules, revised accounting vintages and unavailable original upstream construction are possible explanations, not a proven attribution. Original exhibits are replicated from the authors' prepared portfolios; the independently constructed update must retain its separate label. An exact historical rebuild needs earlier stock/accounting sources and an independently justified reconstruction of the authors' formation conventions.
3. **Strip measurement:** reconstructed end-of-day option strips do not closely match monthly author returns. The author's linked strip package provides prepared series and analysis, not the original intraday quote construction needed to establish equivalence. It is an exploratory update, not a verified identical measurement. Do not tune thresholds or construction choices to the observed correlation.
4. **Ex-ante tolerances:** established numerical tolerances were retained. Neither old exploratory strip thresholds nor checks designed after observing this dataset can retroactively satisfy an ex-ante requirement. New structural checks enforce identities/coverage rather than fitting empirical thresholds.
5. **Exact source vintage:** hashes detect vendor revisions but cannot make an unavailable licensed vintage downloadable. Reproduction requires legally accessible matching inputs; do not publish licensed rows. The isolated integration test proves path/output independence with the current snapshot, not access to identical future vendor pulls.

The primary author page consulted was https://www.benjamin-golez.com/ . Source archives used for inspection remain ignored and are not redistributed. No request has been sent to the authors.

## Verification

The full suite passed 64 tests, including the isolated licensed-data submission build. A subsequent targeted regression test also verifies that one missing strip return invalidates all twelve affected overlapping annual outcomes. The generated report builds with pdflatex and is visually inspected; the pipeline produces a source verification receipt, baseline cell comparison, data-quality table/figure and full artifact registry. Re-run tests after subsequent code changes. Public CI may skip licensed-cache integration; that is not evidence that the full licensed pipeline ran in CI.

## Follow-up scientific investigation — November 18, 2026

This investigation changes no production estimator, source snapshot or acceptance tolerance. Reproduce the numerical diagnostics with `uv run python scripts/investigate_replication_gaps.py`; its aggregate JSON goes to OUTPUT_DIR/research/replication_gap_diagnostics.json. Subsample and horizon comparisons are exploratory, not new pass/fail rules. The public team label now reads Yuting Li (Lauristt).

### 1. Historical smoothing: missing inputs and a convention discrepancy

The original Table 4 MATLAB script explicitly says the smoothing estimates were calculated in a separate file, then assigns 0.21, 0.32 and 0.31 directly. The paper's Table 4 (printed page 7) defines the statistic as SD(log dividend growth)/SD(log earnings growth), drops negative earnings, and marks early/full-history results with a dagger because earnings are unavailable in part of the nineteenth century. Thus even the published target is not a complete, gap-free 1629–2022 earnings calculation.

The supplied early market workbook contains dividends, prices and CPI but no earnings; Dividends_Earnings contains only Year and DE, the trailing payout measure. A ratio of ten-year sums does not uniquely identify annual earnings without boundary conditions and consistent annual dividends. The missing estimation file also leaves the precise pooling/gap treatment unverified.

Using the available U.S. inputs, the 1871–1945 ratio is 0.5447 nominal / 0.5560 real, and 1871–2022 is 0.4107 / 0.4091. These shorter-period estimates cannot replace the paper's 0.32 and 0.31. For 1945–2022, nominal growth gives 0.2109 but real growth gives 0.2257. Matching 0.21 under one convention is not proof that this is the authors' exact calculation, given their real-variable caption. The useful request to the authors is the separate smoothing script and annual early earnings, including negative-year, gap and inflation treatment.

### 2. Stock reconstruction: the short sample is partly an implementation gap

A read-only WRDS query confirms 349,388 monthly stock rows before 1960, spanning December 1925–December 1959. Under the pipeline's domestic/USD/standard/consolidated Compustat filters there are no pre-1950 accounting rows. The current 1960 stock start plus ten prior dividend-paying years mechanically yields the 1970 formation start; it is incorrect to describe 1970 as the earliest available CRSP history.

The paper (Section 3.3.2, printed page 7) explicitly reconstructs pre-1950 earnings using clean surplus: earnings = change in book equity + repurchases − issuances + dividends. That step and the historical book-equity ingestion are absent from this implementation. Kenneth French still lists the relevant [historical book-equity dataset](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/Data_Library/det_historical_be_data.html), with records indexed by PERMNO and 1926–2001 observations. Its year denotes the Moody's manual publication year, available by June 30; treating it automatically as the fiscal year would introduce a timing error. Coverage and issuer mapping must be checked before claiming a completed 1945 rebuild.

The common 1970–2022 sample isolates a second problem. Return correlations range from 0.9925 to 0.9985 across the six portfolios, and mean firm-count ratios are approximately 0.977–0.998. Dividend-growth correlations are much weaker: All 0.8702, Low 0.3089, Medium 0.6630, High 0.7171, Below 0.5 0.7691 and Above 0.5 0.5217. Omitting 2022 raises Low only to 0.4005; the problem is not just the final year. Its correlation is 0.3041 in 1970–1995 and 0.2491 in 1996–2022. High return correlation alone therefore does not validate the dividend-growth decomposition.

Concrete construction differences to test separately:

- Of 46,165 eligible January security formations in 1970–2022, 38,373 (83.1%) use a fiscal closing year two years before formation. The paper describes the preceding ten years, whereas our conservative publication lag often uses an older accounting window. This is a legitimate real-time sensitivity, but cannot simply be assumed identical to the paper's retrospective construction.
- Our extra requirement of ten positive Compustat fiscal dividend observations excludes 1,317 January security formations that have ten calendar cash-paying years and a usable payout score. The paper states a calendar dividend-paying screen and nonmissing earnings; the extra fiscal payer condition is not established as equivalent.
- There are 536 January calendar-payer security observations with nonpositive ten-year earnings. Our implementation excludes them; the paper's main convention assigns them to the 99th payout percentile (and reports exclusion as a robustness check).

These counts are security-year observations, not unique companies, and do not attribute the growth discrepancy causally. Next priorities are one-change-at-a-time accounting-window/payer/negative-earnings comparisons, then security-level dividend cash-flow and portfolio-unit reconciliation for the largest discrepant years. Longer history alone cannot fix disagreement within the common sample.

### 3. Strips: evidence consistent with differenced price noise

The paper (Section 2.3, printed page 4) uses intraday matched puts/calls and implied interest rates. Our source is end-of-day OptionMetrics, with a Theil–Sen estimator, a 10% spread filter and isotonic maturity projection. The author’s [2024 study description](https://www.benjamin-golez.com/) explicitly discusses longer holding periods to mitigate measurement error. The methods and inputs are not identical.

Over 1996–2022, reconstructed 18-month price levels have correlation 0.9880 and median absolute relative error 2.67%. Yet all 310 matched monthly log-return observations have correlation 0.5245, with monthly log-return SD 0.1237 versus 0.0855 for the authors. For complete 12-month and 24-month windows, correlations rise only to 0.6191 (261 windows) and 0.6337 (215 windows). There are 25 missing reconstructed 18-month prices and 14 missing strategy returns, including the initial unavailable return. No missing month was filled for this investigation.

The lag-one autocorrelation of the log-return difference is −0.5115; that of the log 18-month price ratio is 0.0519. Differencing nearly independent price errors produces a negative lag-one pattern, so this supports a measurement-noise explanation. It is not a causal identification: the constant-maturity price series and held-expiry return strategy differ, and rollover/dividend construction can also matter. Strong price-level correlation is insufficient evidence of accurate returns.

A minor reporting issue also surfaced: splice_strips uses dropna().iloc[1:], which removes the first *available matched* return after missing rows have already been removed. The research diagnostic uses all matched observations (simple-return correlation 0.5406, versus roughly 0.536 in that legacy check). Any intended initial-calendar-month exclusion should happen before dropping missing data. This discrepancy is too small to explain the substantive return mismatch; production logic was not altered during this investigation.

Useful next work is to obtain matching quote/construction data, audit chosen expiries against the described 1.3–1.9-year strategy, and compare raw versus projected prices under a frozen specification. Do not select a new filter solely because it maximizes this already-inspected overlap correlation.

### 4. Tolerances: a provenance issue, not another missing dataset

The rubric asks for tolerances fixed before seeing results; it does not require a formal external preregistration service. The code/history is explicit that the price-correlation and median-gap thresholds were chosen while inspecting 1996–2022, and the strip constructor documents that its 10% spread filter was selected after overlap comparisons. Both the specification and these empirical thresholds are exploratory. Relabeling them, or putting them in a new config file, cannot change that chronology.

Keep the published-rounding rule and mathematically motivated identities distinct from those tuned empirical gates. Existing baseline agreement remains useful numerical evidence, but no new ex-ante claim should be made without supporting history. Freeze future measurement choices and tolerances in a dated commit before inspecting a genuinely untouched validation sample or future release, and report failures without retuning. The already-viewed 2023–2025 update is not an untouched holdout. Whether this satisfies partial rubric credit is for the instructor; it is not something a code change can guarantee.
