# Project instructions

Read and follow `AGENTS.md`. Commit and submission attribution for Lauris Li must be exactly **Lauris Li**. Do not add assistant names, generated-by signatures, or Co-Authored-By trailers. Teammates must retain their own identities.

The assigned scope is Tables 1, 2, 4, 5, 6, 7 and Figures 1, 3. Tables 8 and 9 are excluded.

## Start here

Read `HANDOFF.md` for the verified local status, data inventory, known issues, and next implementation steps. The latest handoff was checked on November 13, 2026 against commit `d532e0a`. Recheck the working tree before acting; do not overwrite existing changes.

The consultation-agreed extension is **Sector ER Tracker**, confirmed by Lauris on November 18, 2026. PayoutForecast is retained only as a legacy sensitivity appendix. Run `uv run doit` for the complete licensed-data submission, and `uv run doit replicate checks` for the public CI profile. Read README.md, SOURCE_SNAPSHOTS.md and REMEDIATION.md before continuing.

Keep the handoff current when material decisions, data availability, verified results, or implementation status change. No update is needed for every small action. Record verification dates and limitations; never mark a feature complete merely because its source file exists.

### Sector ER Tracker (November 17, 2026)

New work is on `feature/sector-er-tracker`, never main/master. Start with `docs_src/research/sector_tracker.md`. Code: `src/p22/sector/`; settings: `config/sector.json`; optional commands: `uv run doit sector` / `uv run doit sector_site`. This is a local licensed-data prototype, separate from PayoutForecast. Current source data reach September 2026; annual analysis ends in 2025. Do not describe the CIZ effective-distribution proxy as cash dividends and enforce the minimum of 20 common annual pairs for neutral comparisons. Corporate-action cash reconciliation, external aggregate validation and richer specification remain outstanding. Keep data/report outputs out of Git and the public site. Preserve the pre-existing modification to `Pitch/Extension_Pitch.docx`; it was not part of this implementation.


### Rubric rebuild (November 18, 2026)
The user confirmed Sector ER Tracker was agreed at consultation. The default pipeline now targets the full submission, not PayoutForecast. Read README.md and docs_src/research/rubric_status.md before changing tasks. New cash-event extraction, clean panel, annual formations, cross-sectional update, data-quality artifacts, stationary block inference, VAR sensitivity, generated TeX/PDF, executed notebook and ChartBook staging replace the earlier proxy-only product. Preserve explicit scientific limitations and never quietly substitute a public-only CI build for the full submission.

Latest review and fixes: the clean-output failure is fixed and covered by a full isolated integration test. Read REMEDIATION.md for current evidence and remaining scientific limitations; RUBRIC_AUDIT.md records the earlier findings. Raw sources are hash-locked and ordinary builds fail on drift. Do not merge to main, invite collaborators or claim teammate review on Lauris's behalf; those items were explicitly excluded from this remediation.
