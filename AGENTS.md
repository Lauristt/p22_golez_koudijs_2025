# Project conventions

Use the current contributor's own Git identity. For work performed for Lauris Li in this setup, the repository-local author and committer name is `Lauris Li`, with `156524798+Lauristt@users.noreply.github.com`. Do not append Codex, Claude, AI signatures, or assistant co-author trailers to commits or submissions. Do not overwrite teammates' identities.

Keep source PDFs, exhibit screenshots, restricted raw data, credentials, and `.env` out of all Git history. Commit scripts, provenance, and original explanatory prose. `.env.example` may contain placeholders only.

Run `uv run doit` for the full submission (WRDS and pdflatex required). `uv run doit replicate checks` is the public-data CI profile. The consultation-agreed extension is Sector PayoutForecast (out-of-sample return forecasts from dividend yield and payout across stock classifications; see the README Extension section). Sector ER Tracker is its companion in-sample decomposition. Data cleaning, portfolio construction, estimation, validation and publication are separate stages. Two historical Table 4 smoothing constants remain unrecomputed and earlier strip thresholds were exploratory; never claim those limitations are resolved without evidence. Keep all individual licensed rows and source workbooks out of publication staging.

Future substantive work should use pull requests reviewed by a teammate. Preserve `.cruft.json` for template updates.
