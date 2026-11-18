# Project instructions

Read and follow `AGENTS.md`. Commit and submission attribution for Lauris Li must be exactly **Lauris Li**. Do not add assistant names, generated-by signatures, or Co-Authored-By trailers. Teammates must retain their own identities.

The assigned scope is Tables 1, 2, 4, 5, 6, 7 and Figures 1, 3. Tables 8 and 9 are excluded.

## Start here

Read `HANDOFF.md` for the verified local status, data inventory, known issues, and next implementation steps. The latest handoff was checked on November 13, 2026 against commit `d532e0a`. Recheck the working tree before acting; do not overwrite existing changes.

The team has selected **PayoutForecast**, as defined in `Pitch/Extension_Pitch.docx`. Preserve this direction and make only modest refinements unless Lauris explicitly requests a change. Do not replace it with a duration monitor, portfolio risk tool, or monthly trading strategy. Team agreement does not establish instructor approval.

The public baseline, PayoutForecast extension and local review website are implemented. `uv run doit site` builds them without WRDS credentials; `uv run python src/serve_review.py` serves `http://127.0.0.1:8000/review/`. Use `uv run doit update` separately for restricted-data sample updates. Distinguish contributor-reported update results from locally verified results. Read the current handoff before continuing.

Keep the handoff current when material decisions, data availability, verified results, or implementation status change. No update is needed for every small action. Record verification dates and limitations; never mark a feature complete merely because its source file exists.

### Sector ER Tracker (November 17, 2026)

New work is on `feature/sector-er-tracker`, never main/master. Start with `docs_src/research/sector_tracker.md`. Code: `src/p22/sector/`; settings: `config/sector.json`; optional commands: `uv run doit sector` / `uv run doit sector_site`. This is a local licensed-data prototype, separate from PayoutForecast. Current source data reach September 2026; annual analysis ends in 2025. Do not describe the CIZ effective-distribution proxy as cash dividends and enforce the minimum of 20 common annual pairs for neutral comparisons. Corporate-action cash reconciliation, external aggregate validation and richer specification remain outstanding. Keep data/report outputs out of Git and the public site. Preserve the pre-existing modification to `Pitch/Extension_Pitch.docx`; it was not part of this implementation.


### Rubric rebuild (November 18, 2026)
The user confirmed Sector ER Tracker was agreed at consultation. The default pipeline now targets the full submission, not PayoutForecast. Read README.md and docs_src/research/rubric_status.md before changing tasks. New cash-event extraction, clean panel, annual formations, cross-sectional update, data-quality artifacts, stationary block inference, VAR sensitivity, generated TeX/PDF, executed notebook and ChartBook staging replace the earlier proxy-only product. Preserve explicit scientific limitations and never quietly substitute a public-only CI build for the full submission.

Latest review: read `RUBRIC_AUDIT.md` before claiming submission readiness. The November 18 independent audit found a reproducible clean-output build failure: `sector/clean.py` writes filter_counts.csv before creating RESULTS. Existing-workspace and CI passes do not cover it. Scientific, registry, instructor-access and main-branch review gaps are listed there. Only the requested website eyebrow label was removed during this audit; broader fixes await the user's response to the findings.
