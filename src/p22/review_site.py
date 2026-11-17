"""Assemble the local review site inside the built ChartBook documentation."""

import json
import shutil
from .common import ROOT, OUT
from .extension_report import page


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
    baseline_html = (OUT / "index.html").read_text()
    baseline_html = baseline_html.replace(
        "<body>",
        '<body><nav><a href="../index.html">Project review</a> · <a href="extension/index.html">PayoutForecast extension</a></nav>',
        1,
    )
    (baseline / "index.html").write_text(baseline_html, encoding="utf-8")
    validation = json.loads((OUT / "validation/summary.json").read_text())
    count = sum(t["recomputed_cells"] for t in validation["table_checks"])
    differences = sum(t["differences"] for t in validation["table_checks"])
    body = f"""<p class="eyebrow">FINM 32800 / Research review</p>
<h1>Equity duration<br>and predictability</h1>
<p class="lead">A reproducible replication of Golez and Koudijs (2025), followed by a test of whether payout information improves annual market-return forecasts.</p>
<h2>Start with the evidence</h2><p><a href="replication/index.html">Read the replicated tables and figures →</a></p>
<p>{count} independently recomputed numeric cells; {differences} differences beyond the fixed comparison tolerance. Three Table 4 smoothing values are supplied constants, not independently estimated. Portfolio inputs are the authors’ prepared portfolios.</p>
<p><a href="replication/extension/index.html">Review the PayoutForecast extension →</a></p>
<p>Three models, expanding training windows, and dated forecasts for 1981–2022. Inspect loss comparisons, uncertainty, timing checks and every forecast.</p>
<h2>What this review includes</h2><ul><li>Original-sample Tables 1, 2, 4, 5, 6, 7 and Figures 1, 3.</li><li>The team-selected annual forecasting extension and downloadable audit results.</li><li>Generated validation results, with limitations alongside the evidence.</li></ul>
<p>The separate post-2022 update requires additional sources, including WRDS. It is not built or presented as verified by this public-data review. Tables 8 and 9 are outside the assigned scope.</p>
<h2>Run it on your laptop</h2><pre>uv sync --frozen\nuv run doit site\nuv run python src/serve_review.py</pre>
<p>Run these commands from the cloned repository. The build retrieves the pinned public authors’ package and generates results locally. The server listens on your own machine only. No personal paths or credentials are required.</p>
<p><a href="../index.html">Open the ChartBook documentation</a> · <a href="https://doi.org/10.1016/j.jfineco.2025.104114">Read the paper citation</a></p>"""
    (destination / "index.html").write_text(
        page(
            "P22 research review",
            body,
            '<a href="index.html">Overview</a><a href="replication/index.html">Replication</a><a href="replication/extension/index.html">Extension</a>',
        ),
        encoding="utf-8",
    )
