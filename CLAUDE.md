# Project instructions

Read and follow `AGENTS.md`. Attribution for work performed for Lauris Li is exactly **Lauris Li**, without assistant signatures or coauthor trailers. Preserve teammates’ identities and existing working-tree changes.

The assigned replication is Tables 1, 2, 4, 5, 6, 7 and Figures 1, 3. The consultation-agreed extension is **Sector ER Tracker**. Sector PayoutForecast is supplementary analysis integrated into the tracker dashboard; the aggregate forecast remains a sensitivity appendix.

Read `README.md`, `SOURCE_SNAPSHOTS.md`, and `docs_src/sector_methodology.md`. Run `uv run doit` for the full licensed-data submission, or `uv run doit replicate checks` for the public CI profile. Do not confuse the latter with a full build. Ordinary builds report source hash differences and continue with available data; scientific validation still applies. Exact snapshot verification and bundle restore/export remain strict. Use a new DATA_DIR for fresh retrieval; do not silently overwrite the reviewed baseline.

Work on the current feature branch, not main/master. Do not merge, invite collaborators, or claim teammate review on the user's behalf. Keep licensed rows, source PDFs, credentials, and generated outputs out of Git. Pitch documents, investigation scripts, and research/audit notes are deprecated branch content: preserve them locally but do not stage or publish them.

Retain scientific limitations in the generated report: two historical smoothing entries remain unrecomputed, independently reconstructed portfolios differ from authors’ prepared series, option-strip measurements are not equivalent, and exploratory tolerances cannot be described as preregistered. Accounting construction is retrospective, not point-in-time.
