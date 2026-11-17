"""Content-dependent Python replication; raw data and generated results stay local."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from p22.common import CLEAN, OUT, RAW
from p22.ingest import GROUP_FILES
from p22.pull_wrds import targets as wrds_targets
from p22.extension import ARTIFACTS, DIRECTORY

DOIT_CONFIG = {
    "backend": "sqlite3",
    "dep_file": os.environ.get("P22_DOIT_DB", ".doit-db.sqlite"),
    "default_tasks": ["replicate"],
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
NUMERIC = ["src/p22/econometrics.py", "src/p22/output.py", str(RAW / "olsnw.m")]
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
    return {
        "actions": [(run, [name, group])],
        "file_dep": list(map(str, [*COMMON, "src/p22/run.py", *deps])),
        "targets": list(map(str, targets)),
        "task_dep": list(task_dep),
        "verbosity": 2,
    }


def table_targets(numbers):
    return [
        OUT / f"tables/table_{n}.{ext}"
        for n in numbers
        for ext in ["csv", "html", "tex"]
    ]


def figure_targets(names):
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
            *sorted((ROOT / "src/p22").glob("*.py")),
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
        ["wrds_pull", "ingest:strips", "update_data"],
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
        "Baseline accepted: 263 recomputed numeric cells; 3 supplied constants excluded."
    )


def task_accept():
    return {"actions": [accept], "task_dep": ["replicate"]}


def task_checks():
    """Run numerical and dependency-invalidation tests."""
    return {"actions": [[sys.executable, "-m", "pytest", "-q"]], "verbosity": 2}


def build_site():
    executable = Path(sys.executable).parent / (
        "chartbook.exe" if sys.platform == "win32" else "chartbook"
    )
    env = dict(os.environ, LC_ALL="C", LANG="C", LC_CTYPE="C")
    subprocess.run([str(executable), "docs", "build", "-f"], env=env, check=True)
    from p22.review_site import build

    build()


def task_site():
    """Build the separate ChartBook documentation site."""
    return {
        "actions": [build_site],
        "file_dep": [
            "dodo.py",
            "README.md",
            "chartbook.toml",
            "src/p22/review_site.py",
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
            "docs/review/index.html",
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
        "task_dep": ["replicate"],
    }


# Optional licensed-data research; never part of the public/default pipeline.
def task_sector_fetch():
    from p22.sector.data import fetch, targets

    return {
        "actions": [fetch],
        "file_dep": [
            "src/settings.py",
            "src/p22/sector/data.py",
            "src/p22/common.py",
            "dodo.py",
            "src/p22/sector/data.py",
            "config/sector.json",
            "src/settings.py",
        ],
        "targets": list(map(str, targets())),
        "verbosity": 2,
    }


def task_sector_construct():
    from p22.sector.construct import build
    from p22.sector.data import RESULTS, targets

    return {
        "actions": [build],
        "file_dep": [
            "src/settings.py",
            "src/p22/sector/data.py",
            "src/p22/common.py",
            "dodo.py",
        ]
        + list(map(str, targets()))
        + ["src/p22/sector/construct.py", "config/sector.json"],
        "targets": [
            str(RESULTS / n)
            for n in [
                "monthly.parquet",
                "annual.csv",
                "construction.json",
                "cash_diagnostics.csv",
            ]
        ],
        "task_dep": ["sector_fetch"],
        "verbosity": 2,
    }


def task_sector_estimate():
    from p22.sector.estimate import build
    from p22.sector.data import RESULTS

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


def task_sector():
    from p22.sector.report import build
    from p22.sector.data import RESULTS, cache_dir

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
                "cash_diagnostics.csv",
            ]
        ]
        + [
            str(cache_dir() / "sources.json"),
            "src/p22/sector/report.py",
            "src/p22/extension_report.py",
            "config/sector.json",
        ],
        "targets": [str(RESULTS / "index.html"), str(RESULTS / "sources.json")],
        "task_dep": ["sector_estimate"],
    }


def task_sector_site():
    from p22.sector.report import site

    # Always recopy after ChartBook's clean rebuild. Never scheduled in CI/Pages.
    return {"actions": [site], "task_dep": ["site", "sector"], "uptodate": [False]}
