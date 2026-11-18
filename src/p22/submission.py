"""Generate a single LaTeX report, executed data-tour notebook and publication staging."""

import json
import os
import shutil
import subprocess
from pathlib import Path
import pandas as pd
from .common import OUT, ROOT, write_json, sha256
from .data_quality import QUALITY
from .sector.data import RESULTS

REPORT = OUT.parent / "report"
PUBLIC = ROOT / "_output/publication"


def ascii_text(value):
    """Normalize typography for portable pdfLaTeX without changing values."""
    return (
        str(value)
        .replace("–", "-")
        .replace("—", "--")
        .replace("−", "-")
        .replace("’", "'")
        .replace("²", "2")
    )


def tex_escape(value):
    """Escape ordinary prose, not LaTeX commands."""
    s = ascii_text(value)
    for a, b in [("&", r"\&"), ("%", r"\%"), ("_", r"\_"), ("#", r"\#")]:
        s = s.replace(a, b)
    return s


def tables():
    """Enumerate every displayed results table; observation ledgers remain data files."""
    items = []
    for folder, title in [
        (OUT, "Paper-sample replication"),
        (OUT / "update", "Updated data"),
    ]:
        for n in [1, 2, 4, 5, 6, 7]:
            path = folder / f"tables/table_{n}.csv"
            items.append((path, f"{title}: Table {n}. " + table_caption(n, folder)))
    for kind in ["author_common", "rebuild_common"]:
        for n in [6, 7]:
            items.append(
                (
                    OUT / f"update/{kind}/tables/table_{n}.csv",
                    f"Common-period {kind.replace('_', ' ')}: Table {n}. Differences isolate construction from the change in sample endpoint.",
                )
            )
    items.extend(
        [
            (
                QUALITY / "checks.csv",
                "Data validation. Each registered numerical gate is evaluated on observed data; failures are retained and halt acceptance.",
            ),
            (
                OUT / "update/cross_source_checks.csv",
                "Independent portfolio overlap. Correlations and stock-count ratios show remaining construction differences; this is not an exact-match acceptance claim.",
            ),
            (
                RESULTS / "comparison.csv",
                "Industry control. The low-minus-high ER difference and paired block interval describe association, not a return spread or a causal effect.",
            ),
            (
                RESULTS / "var_sensitivity.csv",
                "Richer specification. A two-state VAR adds lagged dividend growth; point estimates reveal forecasting-specification sensitivity and are not significance tests.",
            ),
            (
                OUT / "extension/metrics.csv",
                "Legacy PayoutForecast sensitivity. Out-of-sample loss comparisons are retained for transparency; Sector ER Tracker is the agreed extension.",
            ),
        ]
    )
    items.extend(
        [
            (
                RESULTS / "estimates.csv",
                "Industry estimates. Full samples and latest annual windows expose uncertainty; shares outside zero and one are retained. Blank cells indicate insufficient observations.",
            ),
            (
                OUT / "extension/loss_comparisons.csv",
                "Legacy forecast loss differences. Intervals spanning zero do not establish improved predictive accuracy.",
            ),
            (
                OUT / "extension/validation.csv",
                "Legacy timing and input checks. Passing these checks supports forecast alignment, not forecasting usefulness.",
            ),
            (
                OUT / "update/comparison.csv",
                "Historical update comparison. Updated estimates test whether the original-sample pattern persists; source coverage is reported separately.",
            ),
        ]
    )
    items.extend(
        (
            OUT / f"update/strip_rebuild_1996_2022/tables/table_{n}.csv",
            f"Common-period strip reconstruction: Table {n}. This isolates data reconstruction from changes in the endpoint; earlier strip diagnostic thresholds were exploratory.",
        )
        for n in [1, 2]
    )
    items.append(
        (
            RESULTS / "annual.csv",
            "Sector coverage. First and last years bound the sample; observation counts expose gaps and should not be mistaken for uninterrupted coverage.",
        )
    )
    return items


def table_caption(number, folder):
    """Derive takeaways from the table being displayed, never from fixed result text."""
    f = pd.read_csv(folder / f"tables/table_{number}.csv", index_col=0)
    if number in [2, 5, 7]:
        er = f.loc["ER"].dropna()
        return f"Estimated ER ranges from {er.min():.3f} to {er.max():.3f}; shares are model-dependent and are not clipped to zero or one."
    if number == 4:
        return "Summary statistics distinguish historical samples. Smoothing values marked with a star are supplied constants, not independent estimates; changed-sample smoothing is unavailable."
    return "Summary statistics describe the units, dispersion and eligible sample used by the predictive regressions; the update uses its explicitly reported coverage."


def report():
    """Write one self-contained generated TeX document and compile its PDF twice."""
    REPORT.mkdir(parents=True, exist_ok=True)
    validation = json.loads((OUT / "validation/summary.json").read_text())
    update = json.loads((OUT / "update/summary.json").read_text())
    cross = json.loads((OUT / "update/cross_summary.json").read_text())
    quality = json.loads((QUALITY / "summary.json").read_text())
    comparison = pd.read_csv(RESULTS / "comparison.csv")
    count = sum(t["recomputed_cells"] for t in validation["table_checks"])
    parts = [
        r"""\documentclass[10pt]{article}
\usepackage[margin=0.7in]{geometry}
\usepackage[T1]{fontenc}
\usepackage{lmodern,booktabs,longtable,graphicx,pdflscape,hyperref}
\pdfinfoomitdate=1
\pdftrailerid{}
\pdfsuppressptexinfo=15
\hypersetup{colorlinks=true,urlcolor=teal,linkcolor=black}
\usepackage{xcolor}
\setlength{\emergencystretch}{3em}
\title{Equity Duration and Predictability\\Replication, Update, and Sector ER Tracker}
\author{Yuting Li, Yiyao Wang, Gary Miao, and Luke Zhu}
\date{FINM 32800}
\begin{document}\maketitle
\section{Purpose and findings}
The project reproduces Golez and Koudijs (2025) and asks whether payout-related valuation decompositions persist within industries. The intended user is an equity researcher assessing whether an apparent valuation pattern reflects industry composition or unstable estimation. ER is a model-dependent expected-return contribution to log dividend-price variation, not an expected return or trading signal.
"""
    ]
    parts.append(
        tex_escape(
            f"The paper-sample translation reproduces {count} independently calculated numeric cells within the committed rounding tolerance. Three Table 4 smoothing constants remain unrecomputed because their estimation file is absent from the authors' package."
        )
    )
    parts.append("\n\\subsection{Recent-data update}\n" + tex_escape(update["verdict"]))
    parts.append(
        "\n"
        + tex_escape(
            f"The stock-level update covers {cross['first_year']}-{cross['last_year']}. Low/high tercile ER equals {cross['low_ER']:.3f}/{cross['high_ER']:.3f}. The ordering "
            + ("holds" if cross["direction_holds"] else "does not hold")
            + " in this construction. A shorter stock-history sample and overlap discrepancies prevent describing it as an exact extension of the original stock-selection code."
        )
    )
    parts.append(
        "\n\\subsection{Agreed extension}\nSector ER Tracker was confirmed as the consultation-agreed extension by the team on November 18, 2026. It compares payout groups within industries, equal industry weights across sides, and market-wide sorts on common years. Annual stock formation uses established dividend payers and lagged accounting. Historical revisions make the exercise pseudo-real-time.\n"
    )
    for _, r in comparison.iterrows():
        parts.append(
            tex_escape(
                f"{r.comparison}: low-minus-high ER is {r.low_minus_high_ER:.3f}, with a 95 percent paired stationary-block interval [{r.lower:.3f}, {r.upper:.3f}], using {int(r.n_obs)} annual outcomes. "
            )
        )
    parts.append(
        "\n\\section{Sources, construction, and limitations}\nThe baseline uses the authors' Mendeley version-one package. Updates use Goyal annual data, WRDS CRSP, Compustat, CCM and OptionMetrics. Historical SIC is mapped to Kenneth French industries; FRED CPI deflates annual values. Cash dividends are adjusted using daily and monthly cumulative share factors. Portfolio weights drift within each calendar year; industry sleeves are combined at identical monthly industry weights. Accounting net income and common dividends use matching issuer units. No current constituent list is imposed on history.\n"
    )
    parts.append(
        "Cash withdrawals differ from CRSP daily dividend reinvestment. The pipeline therefore checks separate cash-event and return fields, records filter attrition and sample breaks, and avoids silently filling unavailable outcomes. Table 4 smoothing remains an identified source limitation. Earlier strip-rebuild thresholds were exploratory, not selected blind. Registered new identity and cash-validation gates apply prospectively; the report does not claim that old results were unseen.\n"
    )
    parts.append("\n\\section{Data validation}\n" + tex_escape(quality["caption"]))
    parts.append(
        "\n\\section{Generated results}\nAll numerical results, captions containing estimates, tables and figures below are generated from pipeline artifacts. The archived forecasting exercise is a sensitivity appendix, not the consultation-agreed product.\n"
    )
    manifest = []
    for path, caption in tables():
        f = pd.read_csv(path)
        if path.name == "annual.csv":
            f = (
                f.groupby(["industry_name", "portfolio"])
                .agg(
                    first_year=("year", "min"),
                    last_year=("year", "max"),
                    annual_observations=("year", "size"),
                    minimum_firms=("firm_count", "min"),
                )
                .reset_index()
            )
        if path.name == "estimates.csv":
            f = f[
                (f.window == "full")
                | (
                    (f.estimate_asof == f.estimate_asof.max())
                    & (f.portfolio == "All")
                    & (f.industry_id > 0)
                )
            ]
            f = f[
                [
                    "industry_name",
                    "portfolio",
                    "window",
                    "n_obs",
                    "ER",
                    "ER_lower",
                    "ER_upper",
                    "EDG",
                    "denominator",
                ]
            ]
        if path.name == "checks.csv":
            for column in ["observed", "tolerance"]:
                f[column] = f[column].map(lambda value: f"{value:.3g}")
        if path.name == "validation.csv":
            f = f.drop(columns=["detail"], errors="ignore")
        # Long prose belongs in captions; preserve detailed checks in downloadable files.
        f = f.drop(columns=["meaning", "quality_flags"], errors="ignore")
        for c in f.select_dtypes(include="object"):
            f[c] = f[c].map(lambda x: ascii_text(x) if pd.notna(x) else "--")
        f.columns = [ascii_text(c) for c in f.columns]
        chunks = [f.iloc[i : i + 35] for i in range(0, len(f), 35)] or [f]
        for chunk in chunks:
            parts.append("\n\\begin{landscape}\\small\n")
            parts.append(
                chunk.to_latex(
                    index=False,
                    escape=True,
                    longtable=True,
                    float_format=lambda x: f"{x:.3f}",
                    na_rep="--",
                    caption=tex_escape(caption),
                )
            )
            parts.append("\n\\end{landscape}\n")
        manifest.append(
            dict(
                kind="table",
                path=str(path.relative_to(OUT.parent)),
                sha256=sha256(path),
            )
        )
    # All generated publication figures, including the original legacy sensitivity plots.
    figure_paths = sorted(
        set(
            [
                *OUT.glob("figures/*.png"),
                *(OUT / "update/figures").glob("*.png"),
                *(OUT / "extension").glob("*.png"),
                *(QUALITY / "figures").glob("*.png"),
                *(RESULTS / "figures").glob("*.png"),
            ]
        )
    )
    figure_dir = REPORT / "figures"
    figure_dir.mkdir(exist_ok=True)
    for i, path in enumerate(figure_paths):
        target = figure_dir / f"figure_{i}.png"
        shutil.copy2(path, target)
        if path.stem == "data_validation":
            caption = quality["caption"]
        elif "sector" in path.parts:
            caption = "Industry estimates and uncertainty show whether valuation comparisons are stable enough to interpret; wide intervals preclude ranking."
        elif path.stem == "figure_3":
            caption = "Payout and ER are compared descriptively across available historical and portfolio samples; the fitted relationship does not identify causation."
        elif path.stem == "figure_1":
            caption = "Trailing payout and dividend-price ratios document the valuation environment; the horizontal axis reports the calendar endpoint of each window."
        else:
            caption = (
                "Generated "
                + path.stem.replace("_", " ")
                + ". This diagnostic distinguishes estimated results from uncertainty and source limitations; see the associated tables."
            )
        parts.append(
            "\n\\begin{figure}[p]\\centering\n"
            + f"\\includegraphics[width=\\linewidth,height=.78\\textheight,keepaspectratio]{{figures/{target.name}}}\n"
            + f"\\caption{{{tex_escape(caption)}}}\\end{{figure}}\n"
        )
        manifest.append(
            dict(
                kind="figure",
                path=str(path.relative_to(OUT.parent)),
                sha256=sha256(path),
            )
        )
    parts.append(
        r"\clearpage\section{References}Golez, Benjamin, and Peter Koudijs (2025), Equity duration and predictability, Journal of Financial Economics 172, 104114. Replication package: \url{https://doi.org/10.17632/fp6fryn7h3.1}. CRSP methodology and data definitions: \url{https://www.crsp.org/}.\end{document}"
    )
    (REPORT / "report.tex").write_text("\n".join(parts))
    write_json(REPORT / "artifact_manifest.json", manifest)
    executable = shutil.which("pdflatex")
    if executable is None:
        raise RuntimeError(
            "Install a TeX distribution providing pdflatex; see README. The generated report.tex is ready."
        )
    env = dict(os.environ, SOURCE_DATE_EPOCH="1795046400", TZ="UTC")
    for _ in range(2):
        run = subprocess.run(
            [executable, "-interaction=nonstopmode", "-halt-on-error", "report.tex"],
            cwd=REPORT,
            env=env,
            capture_output=True,
            text=True,
        )
        if run.returncode:
            raise RuntimeError("LaTeX report failed: " + run.stdout[-3500:])


def notebook():
    """Execute a short tour of cleaned data, source checks and the agreed extension."""
    import nbformat
    from nbclient import NotebookClient

    PUBLIC.mkdir(parents=True, exist_ok=True)
    cells = [
        nbformat.v4.new_markdown_cell(
            "# Equity duration: a reproducible data tour\n\nThis notebook reads cleaned pipeline artifacts, explains their units and checks, and traces the agreed Sector ER Tracker analysis. It does not display individual licensed stock records."
        ),
        nbformat.v4.new_code_cell(
            """from pathlib import Path
import sys
root = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / '.cruft.json').exists())
sys.path.insert(0, str(root / 'src'))
import pandas as pd
from p22.common import CLEAN, OUT
from p22.sector.data import RESULTS
from p22.data_quality import QUALITY
history = pd.read_parquet(CLEAN / 'us_updated.parquet')
pd.DataFrame({'first_year':[int(history.Year.min())], 'last_year':[int(history.Year.max())], 'observations':[len(history)], 'duplicate_years':[int(history.Year.duplicated().sum())]})"""
        ),
        nbformat.v4.new_markdown_cell(
            "## Check the data before interpreting the estimates\n\nIndependent cash events and return fields use different reinvestment conventions. The pipeline checks their agreement, issuer links, portfolio weights and coverage. A check is not passed merely because an estimate looks like the paper."
        ),
        nbformat.v4.new_code_cell("pd.read_csv(QUALITY / 'checks.csv')"),
        nbformat.v4.new_markdown_cell(
            "## Paper replication versus updated inputs\n\nTables 6 and 7 use the authors' prepared portfolios for replication. The updated stock-level construction has a shorter available history. Its overlap diagnostics are reported rather than concealed."
        ),
        nbformat.v4.new_code_cell(
            "pd.read_csv(OUT / 'update/cross_source_checks.csv')"
        ),
        nbformat.v4.new_markdown_cell(
            "## Sector ER Tracker\n\nEstablished dividend payers are sorted within industries. Both sides have identical monthly industry weights. ER measures a model-dependent valuation decomposition, not an expected return. Wide intervals or a null result are valid findings."
        ),
        nbformat.v4.new_code_cell("pd.read_csv(RESULTS / 'comparison.csv')"),
        nbformat.v4.new_markdown_cell(
            "## Follow the calculation\n\nThe same consecutive annual pairs feed return, dividend-growth and dividend-price regressions. The next cell independently reruns the scalar estimator on one cleaned aggregate portfolio. The separate VAR sensitivity adds dividend growth as a forecasting state."
        ),
        nbformat.v4.new_code_cell(
            """from p22.sector.estimate import pairs, fit
from p22.sector.data import config
annual = pd.read_csv(RESULTS / 'annual.csv')
market = annual[(annual.industry_id == -2) & (annual.portfolio == 'All')]
pd.Series(fit(pairs(market), config()))"""
        ),
        nbformat.v4.new_markdown_cell(
            "## Rebuild and trace sources\n\nRun `uv run doit` with your own WRDS credentials to regenerate the complete submission. `uv run doit replicate checks` runs the public replication and tests without WRDS. Source descriptions and links are registered in ChartBook; data and output directories are machine settings, while analysis dates are committed."
        ),
    ]
    book = nbformat.v4.new_notebook(
        cells=cells,
        metadata={
            "kernelspec": {
                "display_name": "Python 3",
                "language": "python",
                "name": "python3",
            }
        },
    )
    # Kernel inherits the active uv environment; force its executable via a temporary spec.
    import sys
    from jupyter_client.kernelspec import KernelSpecManager
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as directory:
        kernel = Path(directory) / "p22"
        kernel.mkdir()
        (kernel / "kernel.json").write_text(
            json.dumps(
                {
                    "argv": [
                        sys.executable,
                        "-m",
                        "ipykernel_launcher",
                        "-f",
                        "{connection_file}",
                    ],
                    "display_name": "P22",
                    "language": "python",
                }
            )
        )
        manager = KernelSpecManager(kernel_dirs=[directory])
        from jupyter_client import KernelManager

        km = KernelManager(kernel_name="p22", kernel_spec_manager=manager)
        NotebookClient(
            book, km=km, timeout=120, resources={"metadata": {"path": str(ROOT)}}
        ).execute()
    # Remove execution-time metadata so repeat builds do not encode wall-clock time.
    for i, cell in enumerate(book.cells):
        cell.id = f"p22-cell-{i}"
        cell.metadata.pop("execution", None)
    nbformat.write(book, PUBLIC / "data_tour.ipynb")


def stage_publication():
    """Stage aggregate outputs only; no security-level observations or source workbooks."""
    PUBLIC.mkdir(parents=True, exist_ok=True)
    for path, name in [
        (OUT / "figure_data/figure_1.csv", "payout_history.csv"),
        (OUT / "figure_data/figure_3.csv", "baseline_decomposition.csv"),
        (OUT / "update/figure_data/figure_1.csv", "updated_payout_history.csv"),
        (OUT / "update/figure_data/figure_3.csv", "updated_decomposition.csv"),
        (QUALITY / "checks.csv", "data_checks.csv"),
        (QUALITY / "coverage.csv", "coverage.csv"),
        (QUALITY / "cash_reconciliation.csv", "cash_reconciliation.csv"),
        (RESULTS / "annual.csv", "sector_annual.csv"),
        (RESULTS / "estimates.csv", "sector_estimates.csv"),
        (RESULTS / "comparison.csv", "sector_comparison.csv"),
        (OUT / "update/cross_source_checks.csv", "portfolio_overlap.csv"),
    ]:
        shutil.copy2(path, PUBLIC / name)
    for path, name in [
        (OUT / "figures/figure_1.svg", "baseline_payout.svg"),
        (OUT / "figures/figure_3.svg", "baseline_decomposition.svg"),
        (OUT / "update/figures/figure_1.svg", "updated_payout.svg"),
        (OUT / "update/figures/figure_3.svg", "updated_decomposition.svg"),
        (QUALITY / "figures/data_validation.svg", "data_validation.svg"),
        (RESULTS / "figures/sector_comparison.svg", "sector_comparison.svg"),
    ]:
        shutil.copy2(path, PUBLIC / name)
    # Cleaned source metadata are recorded in the registry; raw licensed rows are not staged.
    for n in [1, 2, 4, 5, 6, 7]:
        shutil.copy2(OUT / f"tables/table_{n}.csv", PUBLIC / f"table_{n}.csv")
        shutil.copy2(
            OUT / f"update/tables/table_{n}.csv", PUBLIC / f"updated_table_{n}.csv"
        )
    shutil.copy2(REPORT / "report.pdf", PUBLIC / "report.pdf")

    write_json(
        PUBLIC / "manifest.json",
        {
            p.name: sha256(p)
            for p in sorted(PUBLIC.iterdir())
            if p.is_file() and p.name != "manifest.json"
        },
    )
