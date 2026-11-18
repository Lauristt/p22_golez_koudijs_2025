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
2. **Independent stock reconstruction:** starts in 1970 rather than 1945 and does not exactly reproduce the authors' prepared portfolios. Dividend-growth overlap is weak for some groups. The conservative accounting publication lag, eligibility rules, revised accounting vintages and unavailable original upstream construction are possible explanations, not a proven attribution. Original exhibits are replicated from the authors' prepared portfolios; the independently constructed update must retain its separate label. An exact historical rebuild needs earlier stock/accounting sources and an independently justified reconstruction of the authors' formation conventions.
3. **Strip measurement:** reconstructed end-of-day option strips do not closely match monthly author returns. The author's linked strip package provides prepared series and analysis, not the original intraday quote construction needed to establish equivalence. It is an exploratory update, not a verified identical measurement. Do not tune thresholds or construction choices to the observed correlation.
4. **Ex-ante tolerances:** established numerical tolerances were retained. Neither old exploratory strip thresholds nor checks designed after observing this dataset can retroactively satisfy an ex-ante requirement. New structural checks enforce identities/coverage rather than fitting empirical thresholds.
5. **Exact source vintage:** hashes detect vendor revisions but cannot make an unavailable licensed vintage downloadable. Reproduction requires legally accessible matching inputs; do not publish licensed rows. The isolated integration test proves path/output independence with the current snapshot, not access to identical future vendor pulls.

The primary author page consulted was https://www.benjamin-golez.com/ . Source archives used for inspection remain ignored and are not redistributed. No request has been sent to the authors.

## Verification

The full suite passed 64 tests, including the isolated licensed-data submission build. A subsequent targeted regression test also verifies that one missing strip return invalidates all twelve affected overlapping annual outcomes. The generated report builds with pdflatex and is visually inspected; the pipeline produces a source verification receipt, baseline cell comparison, data-quality table/figure and full artifact registry. Re-run tests after subsequent code changes. Public CI may skip licensed-cache integration; that is not evidence that the full licensed pipeline ran in CI.
