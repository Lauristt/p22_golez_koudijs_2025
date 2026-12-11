"""Content-dependent Python replication; raw data and generated results stay local."""

import json
import os
import subprocess
import sys
from pathlib import Path

from doit.tools import config_changed

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from p22.common import CLEAN, OUT, RAW
from p22.extension import ARTIFACTS, DIRECTORY
from p22.ingest import GROUP_FILES
from p22.pull_wrds import targets as wrds_targets
from p22.sector.accounting_timing import (
    ARTIFACTS as TIMING_ARTIFACTS,
    DIRECTORY as TIMING,
)
from p22.sector.er_uncertainty import (
    ARTIFACTS as ER_ARTIFACTS,
    DIRECTORY as ER_DIRECTORY,
)
from p22.sector.forecast import (
    ARTIFACTS as FORECAST_ARTIFACTS,
    DIRECTORY as FORECAST,
)
from p22.sector.forecast_combination import (
    ARTIFACTS as COMBINATION_ARTIFACTS,
    DIRECTORY as COMBINATION,
)
from p22.sector.forecast_cumulative import (
    ARTIFACTS as CUMULATIVE_ARTIFACTS,
    DIRECTORY as CUMULATIVE,
)
from p22.sector.forecast_robustness import (
    ARTIFACTS as ROBUST_ARTIFACTS,
    DIRECTORY as ROBUST,
)
from p22.sector.payout_slope import ARTIFACTS as PAYOUT_SLOPE_ARTIFACTS
from p22.strip_method_comparison import (
    ARTIFACTS as STRIP_METHOD_ARTIFACTS,
    DIRECTORY as STRIP_METHOD,
)

DOIT_CONFIG = {
    "backend": "sqlite3",
    "dep_file": os.environ.get("P22_DOIT_DB", ".doit-db.sqlite"),
    "default_tasks": ["submission"],
    "check_file_uptodate": "md5",
}
COMMON = [
    "src/p22/common.py",
    "src/settings.py",
    "config/replication.json",
    "pyproject.toml",
    "uv.lock",
    "dodo.py",
]
NUMERIC = [
    "src/p22/econometrics.py",
    "src/p22/output.py",
    "src/p22/smoothing.py",
    str(RAW / "olsnw.m"),
]
TABLES = [1, 2, 4, 5, 6, 7]


def run(stage, group=None):
    """Use this environment's interpreter and explicit import path."""
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    subprocess.run(
        [sys.executable, "-m", "p22.run", stage, *([group] if group else [])],
        cwd=ROOT,
        env=env,
        check=True,
    )


def stage(name, deps, targets, task_dep=(), group=None):
    """Build a doit task that runs one p22.run stage.

    Every stage depends on the shared COMMON files (settings, replication config,
    lockfile and this dodo.py) plus its own ``deps``. Because files are compared by
    MD5, editing any shared file, for example END_DATE in src/settings.py, marks
    every stage built here out of date, so the next doit run reruns them.
    """
    return {
        "actions": [(run, [name, group])],
        "file_dep": list(map(str, [*COMMON, "src/p22/run.py", *deps])),
        "targets": list(map(str, targets)),
        "task_dep": list(task_dep),
        "verbosity": 2,
    }


def table_targets(numbers):
    """List the CSV, HTML and LaTeX output paths for the given table numbers."""
    return [
        OUT / f"tables/table_{n}.{ext}"
        for n in numbers
        for ext in ["csv", "html", "tex"]
    ]


def figure_targets(names):
    """List the PNG and SVG output paths for the given figure names."""
    return [OUT / f"figures/{name}.{ext}" for name in names for ext in ["png", "svg"]]


def task_fetch():
    """Recover missing files from pinned Mendeley v1; never overwrite local edits."""
    files = json.loads((ROOT / "config/authors_package.json").read_text())["files"]
    return stage(
        "fetch",
        ["config/authors_package.json", "src/p22/fetch.py"],
        [RAW / name for name in files],
    )


def cleaned(group):
    """Return the tidy Parquet files that the ingest stage writes for a source group.

    The history group writes one file per source workbook; the summary group writes
    author_summary.parquet; every other group writes a single <group>.parquet.
    """
    if group == "history":
        return [CLEAN / (Path(n).stem + ".parquet") for n in GROUP_FILES[group]]
    return [
        CLEAN / ("author_summary.parquet" if group == "summary" else group + ".parquet")
    ]


def task_ingest():
    """Normalize each independent source group to Parquet."""
    for group, files in GROUP_FILES.items():
        task = stage(
            "ingest",
            ["src/p22/ingest.py", *[RAW / n for n in files]],
            cleaned(group),
            ["fetch"],
            group,
        )
        yield {"name": group, **task}


def task_tables():
    """Recompute only tables affected by data, analysis code or configuration changes."""
    mapping = {
        "strips": ([1, 2], ["Table_1_2_Dividend_Strip.m"]),
        "history": ([4, 5], ["Table_4_Time_Series.m", "Table_5_Time_Series.m"]),
        "portfolios": ([6, 7], ["Table_6_7_Cross_Section.m"]),
    }
    for group, (numbers, originals) in mapping.items():
        yield {
            "name": group,
            **stage(
                group,
                [
                    f"src/p22/{group}.py",
                    *NUMERIC,
                    *cleaned(group),
                    *[RAW / n for n in originals],
                ],
                [*table_targets(numbers), OUT / f"diagnostics/{group}.json"],
                [f"ingest:{group}"],
            ),
        }


def task_figures():
    """Figure 3 depends on computed tables, so estimates cannot become stale."""
    yield {
        "name": "payout",
        **stage(
            "payout",
            [
                "src/p22/figures.py",
                CLEAN / "Data_US_1871_2022.parquet",
                RAW / "Figure_1_2_Time_Series.m",
            ],
            [*figure_targets(["figure_1"]), OUT / "figure_data/figure_1.csv"],
            ["ingest:history"],
        ),
    }
    yield {
        "name": "summary",
        **stage(
            "summary",
            [
                "src/p22/figures.py",
                "src/p22/econometrics.py",
                *table_targets([4, 5, 6, 7]),
                *cleaned("summary"),
                RAW / "Figure_3_Summary.m",
            ],
            [
                *figure_targets(["figure_3", "figure_3_author_summary"]),
                *[
                    OUT / f"figure_data/{n}.csv"
                    for n in ["figure_3", "figure_3_author_summary"]
                ],
                *[
                    OUT / f"diagnostics/{n}.json"
                    for n in ["figure_3", "figure_3_author_summary"]
                ],
            ],
            ["tables:history", "tables:portfolios", "ingest:summary"],
        ),
    }


VALIDATION = [
    OUT / f"validation/{n}"
    for n in [
        "published_comparison.csv",
        "published_comparison.html",
        "summary.csv",
        "summary.json",
        "data_checks.json",
    ]
]


def task_validate():
    """Report published-value differences and fail on broken data identities."""
    return stage(
        "validate",
        [
            "src/p22/validation.py",
            "src/p22/figures.py",
            "src/p22/output.py",
            "config/published_benchmarks.json",
            *table_targets(TABLES),
            OUT / "figure_data/figure_3.csv",
            *[p for group in GROUP_FILES for p in cleaned(group)],
        ],
        [*VALIDATION, *figure_targets(["validation"])],
        ["tables", "figures"],
    )


def task_report():
    """Build a local HTML exhibit report with full-precision exports and caveats."""
    return stage(
        "report",
        [
            "src/p22/validation.py",
            "src/p22/output.py",
            *table_targets(TABLES),
            *VALIDATION,
            *figure_targets(
                ["figure_1", "figure_3", "figure_3_author_summary", "validation"]
            ),
        ],
        [OUT / "index.html"],
        ["validate"],
    )


def task_provenance():
    """Append a successful build's input/code/output hashes to local history."""
    files = json.loads((ROOT / "config/authors_package.json").read_text())["files"]
    return stage(
        "provenance",
        [
            *sorted((ROOT / "src/p22").rglob("*.py")),
            *sorted((ROOT / "config").glob("*.json")),
            *[DIRECTORY / name for name in ARTIFACTS],
            *[RAW / n for n in files],
            OUT / "index.html",
            *VALIDATION,
            *table_targets(TABLES),
            *figure_targets(
                ["figure_1", "figure_3", "figure_3_author_summary", "validation"]
            ),
        ],
        [OUT / "provenance/latest.json", OUT / "provenance/build_history.jsonl"],
        ["report", "extension"],
    )


UPDATE = OUT / "update"


def task_update_data():
    """Fetch the pinned Goyal file and splice it onto the authors' U.S. series."""
    return stage(
        "update_data",
        [
            "src/p22/update_data.py",
            "config/update_sources.json",
            CLEAN / "Data_US_1871_2022.parquet",
        ],
        [CLEAN / "us_updated.parquet", UPDATE / "source_checks.json"],
        ["ingest:history"],
    )


def task_wrds_pull():
    """Cache CRSP S&P 500 and month-end SPX options from WRDS (needs an account)."""
    return stage("wrds_pull", ["src/p22/pull_wrds.py"], wrds_targets())


def task_update_strips():
    """Rebuild strips from options, check them against the authors, splice."""
    return stage(
        "update_strips",
        [
            "src/p22/update_data.py",
            "src/p22/strip_construction.py",
            "src/p22/pull_wrds.py",
            "config/update_sources.json",
            CLEAN / "strips.parquet",
            *wrds_targets(),
        ],
        [
            CLEAN / "strips_rebuilt.parquet",
            CLEAN / "strips_updated.parquet",
            UPDATE / "strip_source_checks.json",
        ],
        ["wrds_pull", "ingest:strips", "update_data", "snapshot"],
    )


def task_strip_method_comparison():
    """Separate strip measurement changes from the extended sample endpoint."""
    from p22.strip_method_comparison import build_task

    return local_task(
        build_task,
        [
            "src/p22/strip_method_comparison.py",
            "src/p22/econometrics.py",
            "config/strip_method_comparison.json",
            CLEAN / "strips.parquet",
            CLEAN / "strips_rebuilt.parquet",
            CLEAN / "strips_updated.parquet",
        ],
        [STRIP_METHOD / name for name in STRIP_METHOD_ARTIFACTS],
        ["update_strips"],
    )


def task_update():
    """Recompute Tables 4/5 and Figure 1 through END_DATE beside the paper sample."""
    return stage(
        "update",
        [
            "src/p22/update.py",
            "src/p22/history.py",
            "src/p22/strips.py",
            "src/p22/figures.py",
            *NUMERIC,
            CLEAN / "us_updated.parquet",
            CLEAN / "strips_updated.parquet",
            CLEAN / "strips_rebuilt.parquet",
            *cleaned("history"),
            *cleaned("strips"),
            *table_targets([1, 2, 4, 5]),
        ],
        [
            *[
                UPDATE / f"tables/table_{n}.{e}"
                for n in [1, 2, 4, 5]
                for e in ["csv", "html", "tex"]
            ],
            *[
                UPDATE / f"strip_rebuild_1996_2022/tables/table_{n}.{e}"
                for n in [1, 2]
                for e in ["csv", "html", "tex"]
            ],
            *[UPDATE / f"figures/figure_1.{e}" for e in ["png", "svg"]],
            UPDATE / "figure_data/figure_1.csv",
            UPDATE / "comparison.csv",
            UPDATE / "summary.json",
        ],
        ["update_data", "update_strips", "tables:history", "tables:strips"],
    )


def task_extension():
    """Build the agreed public-data annual forecasting audit."""
    return stage(
        "extension",
        [
            "src/p22/extension.py",
            "src/p22/extension_inputs.py",
            "src/p22/extension_report.py",
            "config/extension.json",
            CLEAN / "Data_US_1871_2022.parquet",
        ],
        [DIRECTORY / name for name in ARTIFACTS],
        ["ingest:history"],
    )


def task_replicate():
    """Build the public baseline and extension; run update separately for WRDS."""
    return {"actions": None, "task_dep": ["provenance", "extension"]}


def accept():
    """Strict frozen-baseline acceptance, separate from experimental rebuilds."""
    summary = json.loads((OUT / "validation/summary.json").read_text())
    if not summary["data_checks_passed"] or any(
        t["differences"] for t in summary["table_checks"]
    ):
        raise RuntimeError(
            "Published baseline acceptance failed; inspect the validation report"
        )
    print(
        "Baseline accepted: 264 recomputed numeric cells; 2 supplied historical constants excluded."
    )


def task_accept():
    """Fail unless the rebuilt baseline passes data checks and matches the tables."""
    return {"actions": [accept], "task_dep": ["replicate"]}


def task_checks():
    """Run numerical and dependency-invalidation tests."""
    return {"actions": [[sys.executable, "-m", "pytest", "-q"]], "verbosity": 2}


def build_site():
    """Build the ChartBook site, then copy the report, tracker and checks into docs/.

    ChartBook's forced rebuild clears docs/, so the review pages, Sector ER Tracker
    files, report PDF, data-quality outputs and update tables are copied in after
    it, and the release manifest is written last.
    """
    executable = Path(sys.executable).parent / (
        "chartbook.exe" if sys.platform == "win32" else "chartbook"
    )
    env = dict(os.environ, LC_ALL="C", LANG="C", LC_CTYPE="C")
    subprocess.run([str(executable), "docs", "build", "-f"], env=env, check=True)
    from p22.review_site import build

    build()
    import shutil

    from p22.data_quality import QUALITY
    from p22.sector.report import site as sector_site
    from p22.submission import REPORT

    sector_site()
    destination = ROOT / "docs/report"
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir()
    for name in ["report.pdf", "report.tex", "artifact_manifest.json"]:
        shutil.copy2(REPORT / name, destination / name)
    shutil.copytree(REPORT / "figures", destination / "figures")
    shutil.copytree(QUALITY, ROOT / "docs/quality", dirs_exist_ok=True)
    shutil.copytree(
        OUT / "update", ROOT / "docs/review/replication/update", dirs_exist_ok=True
    )
    from p22.site_release import build_manifest

    build_manifest()


def task_site():
    """Build the separate ChartBook documentation site."""
    return {
        "actions": [build_site],
        "uptodate": [
            config_changed(
                subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
                ).strip()
            )
        ],
        "file_dep": [
            "dodo.py",
            "README.md",
            "chartbook.toml",
            "docs_src/sector_methodology.md",
            ROOT / "_output/publication/manifest.json",
            "src/p22/review_site.py",
            *[STRIP_METHOD / name for name in STRIP_METHOD_ARTIFACTS],
            "src/p22/site_release.py",
            "src/p22/navigation.py",
            OUT.parent / "sector/index.html",
            OUT.parent / "sector/industry_reference.csv",
            "src/p22/extension_report.py",
            OUT / "index.html",
            OUT / "provenance/latest.json",
            *[DIRECTORY / name for name in ARTIFACTS],
            *table_targets(TABLES),
            *VALIDATION,
            *figure_targets(
                ["figure_1", "figure_3", "figure_3_author_summary", "validation"]
            ),
            *map(str, Path("docs_src/site").rglob("*.md")),
        ],
        "targets": [
            "docs/index.html",
            "docs/site_release.json",
            "docs/sector/display_comparisons.csv",
            *[f"docs/sector/er_uncertainty/{name}" for name in ER_ARTIFACTS],
            *[f"docs/sector/forecast_robustness/{name}" for name in ROBUST_ARTIFACTS],
            *[f"docs/sector/forecast/{name}" for name in FORECAST_ARTIFACTS],
            "docs/review/index.html",
            *[
                f"docs/review/strip_method_comparison/{name}"
                for name in STRIP_METHOD_ARTIFACTS
            ],
            "docs/review/replication/index.html",
            "docs/review/replication/provenance/latest.json",
            "docs/review/replication/provenance/build_history.jsonl",
            *[f"docs/review/replication/{p.relative_to(OUT)}" for p in VALIDATION],
            *[
                f"docs/review/replication/figure_data/{name}.csv"
                for name in ["figure_1", "figure_3", "figure_3_author_summary"]
            ],
            *[f"docs/review/replication/extension/{name}" for name in ARTIFACTS],
            *[
                f"docs/review/replication/tables/table_{n}.{ext}"
                for n in TABLES
                for ext in ["csv", "html", "tex"]
            ],
            *[
                f"docs/review/replication/figures/{name}.{ext}"
                for name in [
                    "figure_1",
                    "figure_3",
                    "figure_3_author_summary",
                    "validation",
                ]
                for ext in ["png", "svg"]
            ],
        ],
        "task_dep": ["replicate", "publication"],
    }


# Licensed-data stages in the full submission; skipped by the public CI profile.
def task_sector_fetch():
    """Cache CRSP/Compustat/link data from WRDS, French SIC map and FRED CPI."""
    from p22.sector.data import fetch, targets

    return {
        "actions": [fetch],
        "file_dep": [
            "src/settings.py",
            "src/p22/sector/data.py",
            "src/p22/common.py",
            "dodo.py",
            "config/sector.json",
        ],
        "targets": list(map(str, targets())),
        "verbosity": 2,
    }


def task_sector_cash():
    """Fetch split factors for USD cash-dividend ex-dates."""
    from p22.sector.cash_data import fetch, targets

    return local_task(
        fetch, ["src/p22/sector/cash_data.py"], targets(), ["sector_fetch"]
    )


def task_sector_clean():
    """Normalize restricted inputs into typed source tables only."""
    from p22.sector.cash_data import targets as cash_targets
    from p22.sector.clean import build
    from p22.sector.data import targets

    return local_task(
        build,
        ["src/p22/sector/clean.py", "config/sector.json", *targets(), *cash_targets()],
        [
            CLEAN / "sector_inputs" / name
            for name in [
                "stocks.parquet",
                "accounts.parquet",
                "cash_events.parquet",
                "links.parquet",
                "metadata.json",
            ]
        ],
        ["sector_cash", "snapshot"],
    )


def task_sector_features():
    """Apply research timing, payout windows and historical universe screens."""
    from p22.sector.data import RESULTS, cache_dir
    from p22.sector.features import build

    return local_task(
        build,
        [
            "src/p22/sector/features.py",
            "src/p22/sector/clean.py",
            cache_dir() / "industry.txt",
            *[
                CLEAN / "sector_inputs" / name
                for name in [
                    "stocks.parquet",
                    "accounts.parquet",
                    "cash_events.parquet",
                    "links.parquet",
                    "metadata.json",
                ]
            ],
        ],
        [
            CLEAN / "sector_stock_months.parquet",
            RESULTS / "cleaning.json",
            RESULTS / "filter_counts.csv",
        ],
        ["sector_clean"],
    )


def task_sector_construct():
    """Construct annually formed dividend-paying portfolios and cash units."""
    from p22.sector.annual_portfolios import build
    from p22.sector.data import RESULTS, cache_dir

    return local_task(
        build,
        [
            "src/p22/sector/annual_portfolios.py",
            "src/p22/sector/construct.py",
            "src/p22/sector/features.py",
            CLEAN / "sector_stock_months.parquet",
            cache_dir() / "accounting.parquet",
            cache_dir() / "cpi.csv",
            RESULTS / "cleaning.json",
        ],
        [
            RESULTS / n
            for n in [
                "monthly.parquet",
                "annual.csv",
                "construction.json",
                "formations.csv",
            ]
        ],
        ["sector_features"],
    )


def task_sector_estimate():
    """Estimate ER/EDG per industry and payout group, full sample and rolling."""
    from p22.sector.data import RESULTS
    from p22.sector.estimate import build

    return {
        "actions": [build],
        "file_dep": [
            "src/settings.py",
            "src/p22/sector/data.py",
            "src/p22/common.py",
            "dodo.py",
            str(RESULTS / "annual.csv"),
            "src/p22/sector/estimate.py",
            "config/sector.json",
        ],
        "targets": [str(RESULTS / n) for n in ["estimates.csv", "comparison.csv"]],
        "task_dep": ["sector_construct"],
        "verbosity": 2,
    }


def task_sector_er_uncertainty():
    """Diagnose ER ratio uncertainty and run conditional finite-sample experiments."""
    from p22.sector.data import RESULTS
    from p22.sector.er_uncertainty import build

    def generate():
        build()

    return local_task(
        generate,
        [
            "src/p22/sector/er_uncertainty.py",
            "src/p22/sector/er_power.py",
            "src/p22/sector/estimate.py",
            "src/p22/figures.py",
            "src/p22/submission.py",
            "config/er_uncertainty.json",
            RESULTS / "annual.csv",
        ],
        [ER_DIRECTORY / name for name in ER_ARTIFACTS],
        ["sector_construct"],
    )


def task_sector():
    """Render the Sector ER Tracker dashboard from estimates and forecast results."""
    from p22.sector.data import RESULTS, cache_dir
    from p22.sector.report import build

    return {
        "actions": [build],
        "file_dep": [
            "src/settings.py",
            "src/p22/sector/data.py",
            "src/p22/common.py",
            "dodo.py",
        ]
        + [
            str(RESULTS / n)
            for n in [
                "annual.csv",
                "estimates.csv",
                "comparison.csv",
                "construction.json",
                "var_sensitivity.csv",
            ]
        ]
        + [
            str(cache_dir() / "sources.json"),
            str(cache_dir() / "industry.txt"),
            "src/p22/sector/report.py",
            "src/p22/sector/comparison_view.py",
            "src/p22/sector/forecast_review.py",
            "src/p22/sector/robustness_review.py",
            "src/p22/sector/forecast_dynamics_review.py",
            "src/p22/sector/payout_slope.py",
            "src/p22/sector/er_uncertainty.py",
            *[ER_DIRECTORY / name for name in ER_ARTIFACTS],
            "src/p22/sector/accounting_timing.py",
            "config/sector_timing.json",
            *[TIMING / name for name in TIMING_ARTIFACTS if (TIMING / name).exists()],
            *[RESULTS / name for name in PAYOUT_SLOPE_ARTIFACTS],
            *[ROBUST / name for name in ROBUST_ARTIFACTS],
            *[CUMULATIVE / name for name in CUMULATIVE_ARTIFACTS],
            *[COMBINATION / name for name in COMBINATION_ARTIFACTS],
            *[FORECAST / name for name in FORECAST_ARTIFACTS],
            "src/p22/extension_report.py",
            "config/sector.json",
        ],
        "targets": [
            str(RESULTS / n)
            for n in [
                "index.html",
                "industry_reference.csv",
                "display_comparisons.csv",
                "sources.json",
                "figures/sector_comparison.svg",
                "figures/sector_comparison.png",
            ]
        ],
        "task_dep": [
            "sector_estimate",
            "sector_robustness",
            "sector_payout_slope",
            "sector_er_uncertainty",
            "sector_forecast_robustness",
            "data_quality",
            "sector_forecast",
            "sector_forecast_cumulative",
            "sector_forecast_combination",
        ],
    }


def task_sector_site():
    """Copy the Sector ER Tracker files into docs/sector after the ChartBook build."""
    from p22.sector.report import site

    # Always recopy after ChartBook's clean rebuild. Never scheduled in CI/Pages.
    return {"actions": [site], "task_dep": ["site", "sector"], "uptodate": [False]}


def local_task(action, dependencies, targets, task_dep=()):
    """Track shared configuration and portable paths for the submission stages."""
    return {
        "actions": [action],
        "file_dep": list(
            map(
                str,
                [
                    *COMMON,
                    "config/sector.json",
                    "config/data_validation.json",
                    "src/p22/sector/data.py",
                    *dependencies,
                ],
            )
        ),
        "targets": list(map(str, targets)),
        "task_dep": list(task_dep),
        "verbosity": 2,
    }


def task_sector_forecast():
    """Supplementary out-of-sample forecasts using the tracker portfolios."""
    from p22.sector.data import RESULTS
    from p22.sector.forecast import build

    return local_task(
        build,
        [
            "src/p22/sector/forecast.py",
            "src/p22/sector/estimate.py",
            "src/p22/extension_report.py",
            "config/sector_forecast.json",
            RESULTS / "annual.csv",
        ],
        [FORECAST / n for n in FORECAST_ARTIFACTS],
        ["sector_construct"],
    )


def task_sector_forecast_robustness():
    """Clark-West tests, Campbell-Thompson restrictions, economic value, start years."""
    from p22.sector.forecast_robustness import build
    from p22.update_data import RAW_GOYAL

    return local_task(
        build,
        [
            "src/p22/sector/forecast_robustness.py",
            "src/p22/sector/forecast.py",
            "src/p22/sector/estimate.py",
            "src/p22/update_data.py",
            "config/sector_forecast.json",
            "config/sector_forecast_robustness.json",
            "config/update_sources.json",
            RAW_GOYAL,
            FORECAST / "features.csv",
            FORECAST / "forecasts.csv",
        ],
        [ROBUST / n for n in ROBUST_ARTIFACTS],
        ["sector_forecast"],
    )


def task_sector_forecast_cumulative():
    """Cumulative loss differences showing when payout information helped or hurt."""
    from p22.sector.forecast_cumulative import build

    return local_task(
        build,
        [
            "src/p22/sector/forecast_cumulative.py",
            "src/p22/extension_report.py",
            FORECAST / "forecasts.csv",
            FORECAST / "metrics.csv",
        ],
        [CUMULATIVE / n for n in CUMULATIVE_ARTIFACTS],
        ["sector_forecast"],
    )


def task_sector_forecast_combination():
    """Mean and DMSPE combinations of the dividend-yield and payout forecasts."""
    from p22.sector.forecast_combination import build

    return local_task(
        build,
        [
            "src/p22/sector/forecast_combination.py",
            "src/p22/sector/forecast.py",
            "config/sector_forecast.json",
            "config/sector_forecast_combination.json",
            FORECAST / "forecasts.csv",
            FORECAST / "metrics.csv",
        ],
        [COMBINATION / n for n in COMBINATION_ARTIFACTS],
        ["sector_forecast"],
    )


def task_sector_robustness():
    """Add the two-state VAR forecasting-specification sensitivity."""
    from p22.sector.data import RESULTS
    from p22.sector.robustness import build

    return local_task(
        build,
        ["src/p22/sector/robustness.py", RESULTS / "annual.csv"],
        [RESULTS / "var_sensitivity.csv"],
        ["sector_construct"],
    )


def task_sector_payout_slope():
    """Test the paper's Figure 3 payout-ER slope across industry payout groups."""
    from p22.sector.data import RESULTS
    from p22.sector.payout_slope import build

    return local_task(
        build,
        [
            "src/p22/sector/payout_slope.py",
            "src/p22/sector/estimate.py",
            "src/p22/figures.py",
            RESULTS / "annual.csv",
            OUT / "figure_data/figure_3.csv",
        ],
        [RESULTS / name for name in PAYOUT_SLOPE_ARTIFACTS],
        ["sector_construct", "figures:summary"],
    )


def task_sector_timing():
    """Rebuild accounting-timing variants in isolation and compare aggregate results."""
    from p22.sector.accounting_timing import (
        ARTIFACTS,
        DIRECTORY,
        required_inputs,
        run_task,
    )
    from p22.sector.data import cache_dir

    return local_task(
        run_task,
        [
            "config/sector_timing.json",
            "config/sector.json",
            "config/sector_forecast.json",
            "src/p22/sector/accounting_timing.py",
            "src/p22/sector/features.py",
            "src/p22/sector/annual_portfolios.py",
            "src/p22/sector/construct.py",
            "src/p22/sector/estimate.py",
            "src/p22/sector/payout_slope.py",
            "src/p22/sector/forecast.py",
            *required_inputs(CLEAN / "sector_inputs", cache_dir()),
        ],
        [DIRECTORY / name for name in ARTIFACTS],
        ["sector_clean"],
    )


def task_cross_update():
    """Complete updated cross-sectional Tables 6/7 and Figure 3."""
    from p22.cross_update import build
    from p22.sector.data import RESULTS

    targets = [
        CLEAN / "portfolios_updated.parquet",
        UPDATE / "cross_source_checks.csv",
        UPDATE / "cross_summary.json",
        UPDATE / "figure_data/figure_3.csv",
        UPDATE / "figures/figure_3.svg",
        UPDATE / "figures/figure_3.png",
    ]
    for folder in [UPDATE, UPDATE / "author_common", UPDATE / "rebuild_common"]:
        targets += [
            folder / f"tables/table_{n}.{e}"
            for n in [6, 7]
            for e in ["csv", "tex", "html"]
        ]
    return local_task(
        build,
        [
            "src/p22/cross_update.py",
            "src/p22/portfolios.py",
            "src/p22/output.py",
            "src/p22/econometrics.py",
            "src/p22/figures.py",
            RESULTS / "annual.csv",
            CLEAN / "portfolios.parquet",
            UPDATE / "tables/table_4.csv",
            UPDATE / "tables/table_5.csv",
        ],
        targets,
        ["update", "sector_construct"],
    )


def task_data_quality():
    """Enforce registered data gates and generate an explanatory table and figure."""
    from p22.data_quality import QUALITY, build
    from p22.sector.data import RESULTS

    return local_task(
        build,
        [
            "src/p22/data_quality.py",
            "src/p22/coverage.py",
            "src/p22/figures.py",
            CLEAN / "sector_stock_months.parquet",
            CLEAN / "portfolios.parquet",
            CLEAN / "strips.parquet",
            RESULTS / "construction.json",
            RESULTS / "filter_counts.csv",
            RESULTS / "monthly.parquet",
            RESULTS / "annual.csv",
        ],
        [
            QUALITY / n
            for n in [
                "checks.csv",
                "checks.html",
                "coverage.csv",
                "cash_reconciliation.csv",
                "industry_coverage.csv",
                "annual_coverage.csv",
                "summary.json",
                "figures/data_validation.svg",
                "figures/data_validation.png",
            ]
        ],
        ["sector_construct", "ingest:portfolios", "ingest:strips"],
    )


def task_final_report():
    """Generate and compile the single LaTeX submission document."""
    from p22.data_quality import QUALITY
    from p22.sector.data import RESULTS
    from p22.submission import REPORT, report

    dependencies = [
        "src/p22/submission.py",
        "src/p22/sector/accounting_timing.py",
        *[TIMING / name for name in TIMING_ARTIFACTS if (TIMING / name).exists()],
        "src/p22/latex.py",
        "src/p22/sector/er_uncertainty.py",
        *[ER_DIRECTORY / name for name in ER_ARTIFACTS],
        OUT.parent / "snapshot_verification.json",
        *table_targets(TABLES),
        *VALIDATION,
        QUALITY / "summary.json",
        QUALITY / "checks.csv",
        QUALITY / "annual_coverage.csv",
        OUT / "diagnostics/history.json",
        RESULTS / "annual.csv",
        UPDATE / "summary.json",
        UPDATE / "cross_summary.json",
        UPDATE / "cross_source_checks.csv",
        RESULTS / "comparison.csv",
        RESULTS / "display_comparisons.csv",
        RESULTS / "var_sensitivity.csv",
        RESULTS / "payout_slope.csv",
        RESULTS / "estimates.csv",
        UPDATE / "comparison.csv",
        *[UPDATE / f"tables/table_{n}.csv" for n in TABLES],
        "src/p22/strip_method_comparison.py",
        *[STRIP_METHOD / name for name in STRIP_METHOD_ARTIFACTS],
        *[UPDATE / f"strip_rebuild_1996_2022/tables/table_{n}.csv" for n in [1, 2]],
        *[
            UPDATE / f"{kind}/tables/table_{n}.csv"
            for kind in ["author_common", "rebuild_common"]
            for n in [6, 7]
        ],
        *figure_targets(
            ["figure_1", "figure_3", "figure_3_author_summary", "validation"]
        ),
        QUALITY / "figures/data_validation.png",
        RESULTS / "figures/sector_comparison.png",
        RESULTS / "figures/payout_slope.png",
        UPDATE / "figures/figure_1.png",
        UPDATE / "figures/figure_3.png",
        *[DIRECTORY / n for n in ARTIFACTS],
        *[FORECAST / n for n in FORECAST_ARTIFACTS],
        *[ROBUST / n for n in ROBUST_ARTIFACTS],
        *[CUMULATIVE / n for n in CUMULATIVE_ARTIFACTS],
        *[COMBINATION / n for n in COMBINATION_ARTIFACTS],
    ]
    return local_task(
        report,
        dependencies,
        [
            REPORT / "report.tex",
            REPORT / "report.pdf",
            REPORT / "artifact_manifest.json",
        ],
        [
            "replicate",
            "strip_method_comparison",
            "cross_update",
            "sector",
            "sector_forecast",
            "sector_forecast_robustness",
            "sector_forecast_cumulative",
            "sector_forecast_combination",
            "data_quality",
            "snapshot",
        ],
    )


def task_tour():
    """Execute the data and analysis tour notebook from cleaned pipeline artifacts."""
    from p22.data_quality import QUALITY
    from p22.sector.data import RESULTS
    from p22.submission import PUBLIC, notebook

    return local_task(
        notebook,
        [
            "src/p22/submission.py",
            CLEAN / "us_updated.parquet",
            QUALITY / "checks.csv",
            UPDATE / "cross_source_checks.csv",
            RESULTS / "annual.csv",
            RESULTS / "comparison.csv",
        ],
        [PUBLIC / "data_tour.ipynb"],
        ["cross_update", "data_quality", "sector"],
    )


def task_publication():
    """Stage only aggregate derived outputs for registered ChartBook assets."""
    from p22.data_quality import QUALITY
    from p22.sector.data import RESULTS
    from p22.submission import EXTRA_PUBLICATION, PUBLIC, REPORT, stage_publication

    deps = [
        REPORT / "report.pdf",
        REPORT / "artifact_manifest.json",
        PUBLIC / "data_tour.ipynb",
        RESULTS / "estimates.csv",
        RESULTS / "annual.csv",
        RESULTS / "comparison.csv",
        QUALITY / "coverage.csv",
        QUALITY / "cash_reconciliation.csv",
        OUT / "figure_data/figure_1.csv",
        OUT / "figure_data/figure_3.csv",
        UPDATE / "figure_data/figure_1.csv",
        UPDATE / "figure_data/figure_3.csv",
    ]
    names = [
        "payout_history.csv",
        "baseline_decomposition.csv",
        "updated_payout_history.csv",
        "updated_decomposition.csv",
        "data_checks.csv",
        "coverage.csv",
        "cash_reconciliation.csv",
        "sector_annual.csv",
        "sector_estimates.csv",
        "sector_comparison.csv",
        "portfolio_overlap.csv",
        "baseline_payout.svg",
        "baseline_decomposition.svg",
        "updated_payout.svg",
        "updated_decomposition.svg",
        "data_validation.svg",
        "sector_comparison.svg",
        "report.pdf",
        "manifest.json",
    ]
    names += list(EXTRA_PUBLICATION)
    deps += list(EXTRA_PUBLICATION.values())
    names += [f"{prefix}table_{n}.csv" for prefix in ["", "updated_"] for n in TABLES]
    return local_task(
        stage_publication,
        ["src/p22/submission.py", *deps],
        [PUBLIC / n for n in names],
        ["final_report", "tour"],
    )


def task_submission():
    """Build the full rubric submission; credentials and a TeX installation are required."""
    return {"actions": None, "task_dep": ["accept", "data_quality", "site"]}


def task_publish():
    """Explicitly publish aggregate outputs; never push the private source repository."""
    from p22.publish import publish

    return {"actions": [publish], "task_dep": ["submission"]}


def task_snapshot():
    """Report source differences without blocking analysis of newly fetched data."""
    from p22.snapshot import LOCK, compare

    return {
        "verbosity": 2,
        "actions": [
            (compare, [], {"destination": OUT.parent / "snapshot_verification.json"})
        ],
        "file_dep": [
            "src/settings.py",
            "src/p22/snapshot.py",
            str(LOCK),
        ],
        "uptodate": [
            False
        ],  # Also detect newly added raw files on otherwise idle builds.
        "targets": [str(OUT.parent / "snapshot_verification.json")],
        "task_dep": ["fetch", "sector_cash", "wrds_pull", "update_data"],
    }


def task_snapshot_verify():
    """Explicitly enforce exact baseline bytes in the current populated cache."""
    from p22.snapshot import verify

    return {
        "actions": [
            (verify, [], {"destination": OUT.parent / "snapshot_verification.json"})
        ],
        "uptodate": [False],
    }


def task_snapshot_candidate():
    """Explicitly write a candidate source lock for review; never overwrite the approved lock."""
    from p22.snapshot import candidate

    return {
        "actions": [(candidate, [OUT.parent / "snapshot_candidate.json"])],
        "verbosity": 2,
    }


def task_source_availability():
    """Explicit read-only provider coverage check, separate from reproducible builds."""
    from p22.availability import audit

    return {"actions": [audit], "verbosity": 2}
