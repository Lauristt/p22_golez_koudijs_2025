# Rubric audit and evidence

This is an engineering/scientific evidence map, not a prediction of points awarded.

| Requirement | Pipeline evidence | Remaining qualification |
| --- | --- | --- |
| Original replication | `replicate`, `accept`, published comparison CSV and baseline tests | Two historical Table 4 smoothing constants are not independently recomputed. |
| Update | `update` and `cross_update`, updated Tables 1/2/4/5/6/7 and Figures 1/3 | Source-specific endpoints; stock reconstruction starts in 1970 and overlap is not exact. |
| Data validation | `data_quality`, registered gate JSON, checks table, cash reconciliation and coverage figure | Earlier strip thresholds were exploratory; no retrospective claim of blind selection. |
| Agreed extension | Sector ER Tracker, confirmed by user on November 18, 2026; annual portfolios, stationary intervals, VAR sensitivity | No causal or trading interpretation; coverage and instability can withhold estimates. |
| Single report | `final_report` writes one generated TeX/PDF and an artifact manifest | Requires a TeX installation. |
| ChartBook and notebook | Canonical registry, `tour`, `publication`, `site` | Publication must be verified at the actual Pages URL, not inferred from a local build. |
| Clean-clone PyDoit | Default `submission`; README credentials/TeX/environment instructions | An isolated full build with relocated caches is tested. WRDS subscriptions and the reviewed source vintage are external prerequisites. Public CI skips licensed extraction. |
| Separation of concerns | Ingestion/cleaning modules separate from analysis/report modules | Legacy prototype retained only as an explicitly labeled diagnostic route. |
| Generated statistics | Tables and numeric captions read generated artifacts | Methodological constants are configured; no empirical results are manually pasted into the report. |
| Tests and CI | Unit tests, baseline numerical acceptance, real-data gates, Actions on push/PR | Tests needing licensed caches may skip in CI, never silently fabricate sources. |
| Clean Git history | Audit all reachable tracked paths; raw files and secrets stay ignored | Template-owned sample assets must not be confused with copyrighted source papers. |
| Configuration | Dates fixed in settings.py; machine facts in .env; reviewed workstream JSON | Every raw input is hash-locked; drift fails closed. Vendor vintage access remains external. |
| Template/dependencies | .cruft.json, uv.lock, requirements.txt | No copied source workbooks in the clone. |
| Documentation | Module/function descriptions and handoff notes | Team must review and merge the feature PR before the grading snapshot. |

No threshold is loosened simply to make an estimate agree with the paper. Failures and missing coverage are part of the report.
