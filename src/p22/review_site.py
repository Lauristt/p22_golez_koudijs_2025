"""Assemble the local review site inside the built ChartBook documentation."""

import json
import shutil

from .common import OUT, ROOT
from .extension_report import page
from .strip_method_comparison import (
    ARTIFACTS as STRIP_ARTIFACTS,
    DIRECTORY as STRIP_METHOD,
)


def build():
    destination = ROOT / "docs/review"
    destination.mkdir(parents=True, exist_ok=True)
    # Copy only public-baseline analysis outputs; never publish raw data or WRDS updates.
    baseline = destination / "replication"
    baseline.mkdir(exist_ok=True)
    for name in [
        "tables",
        "figures",
        "figure_data",
        "validation",
        "extension",
        "provenance",
    ]:
        target = baseline / name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(OUT / name, target)
    # Explicit aggregate allowlist excludes monthly source levels and option quotes.
    strip_target = destination / "strip_method_comparison"
    if strip_target.exists():
        shutil.rmtree(strip_target)
    for name in STRIP_ARTIFACTS:
        target = strip_target / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(STRIP_METHOD / name, target)
    # Publish a stable snapshot, not the machine's append-only operational history.
    latest = baseline / "provenance/latest.json"
    (baseline / "provenance/build_history.jsonl").write_text(
        json.dumps(json.loads(latest.read_text())) + "\n"
    )
    baseline_html = (OUT / "index.html").read_text()
    baseline_html = baseline_html.replace(
        "<body>",
        '<body><nav><a href="../index.html">Project review</a> · <a href="extension/index.html">Legacy forecasting appendix</a></nav>',
        1,
    )
    (baseline / "index.html").write_text(baseline_html, encoding="utf-8")
    validation = json.loads((OUT / "validation/summary.json").read_text())
    count = sum(t["recomputed_cells"] for t in validation["table_checks"])
    differences = sum(t["differences"] for t in validation["table_checks"])
    body = f"""<p class="eyebrow">FINM 32800 / Research review</p>
<h1>Equity duration<br>and predictability</h1>
<p class="lead">A reproducible replication of Golez and Koudijs (2025), followed by Sector ER Tracker: a test of whether payout-related valuation differences persist within industries.</p>
<h2>Start with the evidence</h2><p><a href="replication/index.html">Read the replicated tables and figures →</a></p>
<p>{count} independently recomputed numeric cells; {differences} differences beyond the fixed comparison tolerance. Two historical Table 4 smoothing values are supplied constants, not independently estimated. The recomputed postwar value uses nominal growth; the real-growth counterpart is disclosed in the report. Portfolio inputs are the authors’ prepared portfolios.</p>
<p><a href="../sector/index.html">Review the agreed Sector ER Tracker →</a> · <a href="../report/report.pdf">Complete generated report</a></p>
<p>Compare payout groups within industries, inspect paired uncertainty and audit source coverage. The earlier forecasting exercise is retained as a legacy sensitivity appendix.</p>
<p><a href="../sector/index.html#forecast-evaluation">Supplementary forecast evaluation</a> reuses the tracker portfolios to compare next-year return forecasts against the historical mean and dividend yield. It supplements the agreed decomposition extension.</p>
<p><a href="strip_method_comparison/index.html">Strip measurement and sample-horizon comparison</a> separates changing strip inputs from extending outcome dates, with common-calendar estimates, coverage and measurement diagnostics.</p>
<h2>What this review includes</h2><ul><li>Original-sample Tables 1, 2, 4, 5, 6, 7 and Figures 1, 3.</li><li>The agreed industry extension, data-validation evidence and recent-data update.</li><li>Generated validation results, with limitations alongside the evidence.</li></ul>
<p>The post-2022 update uses additional sources including WRDS and is available in the generated report. Tables 8 and 9 are outside the assigned scope.</p>
<h2>Run it on your laptop</h2><pre>uv sync --frozen\nuv run doit\nuv run python src/serve_review.py</pre>
<p>Run these commands from the cloned repository. The build retrieves the pinned public authors’ package and generates results locally. The server listens on your own machine only. No personal paths are required; the full build needs your own WRDS credentials and pdflatex.</p>
<p><a href="../index.html">Open the ChartBook documentation</a> · <a href="https://doi.org/10.1016/j.jfineco.2025.104114">Read the paper citation</a></p>"""
    (destination / "index.html").write_text(
        page(
            "P22 research review",
            body,
            '<a href="index.html">Overview</a><a href="replication/index.html">Replication</a><a href="../sector/index.html">Sector ER Tracker</a>',
        ),
        encoding="utf-8",
    )
