# Project conventions

Use the current contributor's own Git identity. For work performed for Lauris Li in this setup, the repository-local author and committer name is `Lauris Li`, with `156524798+Lauristt@users.noreply.github.com`. Do not append Codex, Claude, AI signatures, or assistant co-author trailers to commits or submissions. Do not overwrite teammates' identities.

Keep source PDFs, exhibit screenshots, restricted raw data, credentials, and `.env` out of all Git history. Commit scripts, provenance, and original explanatory prose. `.env.example` may contain placeholders only.

Run `uv run doit` for the full submission (WRDS and pdflatex required). `uv run doit replicate checks` is the public-data CI profile. Sector ER Tracker is the agreed extension, confirmed by the user on November 18, 2026; Sector PayoutForecast is supplementary forecast evaluation in the tracker dashboard; aggregate-market PayoutForecast remains a sensitivity appendix. Data cleaning, portfolio construction, estimation, validation and publication are separate stages. Two historical Table 4 smoothing constants remain unrecomputed and earlier strip thresholds were exploratory; never claim those limitations are resolved without evidence. Keep all individual licensed rows and source workbooks out of publication staging.

Future substantive work should use pull requests reviewed by a teammate. Preserve `.cruft.json` for template updates.
