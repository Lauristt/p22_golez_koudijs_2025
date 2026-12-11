"""Aggregate review, with explicit measurement limitations and downloadable evidence."""

import json
import re
import shutil

import pandas as pd

from ..common import ROOT, sha256, write_json
from ..extension_report import page, table as base_table
from .comparison_view import (
    CSS as COMPARISON_CSS,
    comparisons,
    render as render_comparisons,
)
from .data import RESULTS, cache_dir, config
from .er_uncertainty import (
    ARTIFACTS as ER_ARTIFACTS,
    DIRECTORY as ER_DIRECTORY,
    section as er_uncertainty_section,
)
from .forecast import ARTIFACTS as FORECAST_ARTIFACTS, DIRECTORY as FORECAST
from .forecast_dynamics_review import SITE_FILES as DYNAMICS_FILES, dynamics_section
from .forecast_review import forecast_section
from .forecast_robustness import ARTIFACTS as ROBUST_ARTIFACTS, DIRECTORY as ROBUST
from .payout_slope import section as payout_slope_section
from .robustness_review import robustness_section


def industry_reference():
    """Read the official code, name and description from the cached French definitions."""
    rows = []
    for line in (cache_dir() / "industry.txt").read_text().splitlines():
        match = re.match(r"\s*(\d{1,2})\s+(\w+)\s+(.+)", line)
        if match:
            description = match[3].strip()
            rows.append(
                {
                    "industry_id": int(match[1]),
                    "industry_code": match[2],
                    "industry_name": description.split(" -- ")[0],
                    "definition": description,
                }
            )
    return pd.DataFrame(rows)


def table(frame):
    """Render a results frame as an HTML table with readable industry labels.

    Abbreviated industry names gain a code column and their full French label, year
    columns print as whole numbers (missing as an em dash), and underscores in
    column names become spaces.
    """
    display = frame.copy()
    if "industry_name" in display and "industry_code" not in display:
        reference = industry_reference().set_index("industry_code")
        position = display.columns.get_loc("industry_name")
        display.insert(
            position,
            "industry_code",
            display.industry_name.where(
                display.industry_name.isin(reference.index), "—"
            ),
        )
        display["industry_name"] = display.industry_name.replace(
            reference.industry_name.to_dict()
        )
    for col in [
        "window_start",
        "window_end",
        "start",
        "end",
        "first_year",
        "last_year",
    ]:
        if col in display:
            display[col] = display[col].map(
                lambda v: str(int(v)) if pd.notna(v) else "—"
            )
    display = display.rename(columns=lambda c: c.replace("_", " "))
    return base_table(display)


def build():
    """Write the Sector ER Tracker dashboard, its figures and downloadable CSVs."""
    cfg = config()
    est = pd.read_csv(RESULTS / "estimates.csv", dtype={"window": str})
    annual = pd.read_csv(RESULTS / "annual.csv")
    comparison = pd.read_csv(RESULTS / "comparison.csv")
    audit = json.loads((RESULTS / "construction.json").read_text())
    full = est[est.window == "full"]
    latest = est[
        (est.estimate_asof == cfg["annual_end_year"])
        & (est.portfolio == "All")
        & (est.industry_id > 0)
    ]
    body = f"""<h1>Sector ER Tracker</h1><p class="lead">Does the payout association persist within industries?</p>
<p><strong>Cash-dividend implementation.</strong> These estimates use split-adjusted cash-dividend events, annual stock formation and established dividend payers.
Independent data checks are linked below. Remaining differences in history and accounting timing mean the stock-level rebuild is not an exact reproduction of the authors' upstream portfolios.</p>
<p>Monthly stocks through {cfg["stock_end_month"]}; complete annual outcomes through {cfg["annual_end_year"]}.
Current revised source snapshot: {cfg["retrieval_cutoff"]}. French 12 SIC industries are not GICS sectors.</p>
<nav><a href="#comparison">Within-industry comparison</a><a href="#payout-slope">Figure 3 across industries</a><a href="#er-uncertainty">ER uncertainty and power</a><a href="#industry">Industry estimates</a>
<a href="#forecast-evaluation">Forecast evaluation</a><a href="#forecast-robustness">Statistical tests</a><a href="#forecast-dynamics">Timing and combinations</a><a href="#industry-reference">Industry code reference</a><a href="#method">Methods and limitations</a><a href="#downloads">Evidence files</a></nav>
<p><a href="../report/report.pdf">Read the complete generated report</a> · <a href="../quality/checks.html">Inspect data-validation gates</a></p><h2 id="comparison">Payout comparisons on the same years</h2>
<p>Low minus high is a difference in decomposition shares, not a return spread.
Industry-neutral portfolios use the same equal weights across all 12 industries on both sides.
Intervals use paired stationary-block draws across all four portfolios.</p>
{table(comparison) if len(comparison) else "<p>Insufficient common annual observations; no comparison reported.</p>"}
<figure><img src="figures/sector_comparison.svg" alt="Paired ER difference intervals"><figcaption>Paired 95% block-bootstrap intervals show whether the low-minus-high ER differences are distinguishable from zero; they are not return spreads.</figcaption></figure>
{payout_slope_section(table)}{er_uncertainty_section(table)}<h2 id="industry">Industry estimates</h2>
<p>ER and EDG are model-dependent contributions to variation in log dividend-price ratios.
They are not forecasts or R-squared values. Values outside [0, 1] are retained.
Wide intervals and instability flags argue against ranking industries.</p>
"""
    reference = industry_reference()
    names = reference.set_index("industry_code").industry_name.to_dict()
    selected = pd.concat(
        [latest[latest.window.isin(["20", "30", "40"])], full], ignore_index=True
    )
    display = comparisons(selected, annual)
    display.to_csv(RESULTS / "display_comparisons.csv", index=False)
    body += COMPARISON_CSS
    for window in ["20", "30", "40", "full"]:
        title = (
            f"{window}-year annual window ending {cfg['annual_end_year']}"
            if window != "full"
            else "Full-sample estimates, including aggregate-market sanity check"
        )
        body += (
            f"<details{' open' if window == 'full' else ''}><summary>{title}</summary>"
        )
        body += (
            render_comparisons(display[display.window == window], names) + "</details>"
        )
    body += '<p><a href="display_comparisons.csv">Download displayed estimates and reference means (CSV)</a></p>'
    body += forecast_section(
        pd.read_csv(FORECAST / "metrics.csv"),
        json.loads((FORECAST / "manifest.json").read_text())["protocol"],
        reference,
    )
    body += robustness_section(table)
    body += dynamics_section(table)
    from .accounting_timing import section as timing_section

    body += timing_section(table)
    reference.to_csv(RESULTS / "industry_reference.csv", index=False)
    body += '<h2 id="industry-reference">Industry code reference</h2><p>These are the Fama–French 12 industries, defined using SIC codes. The labels below come from the <a href="https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/Data_Library/det_12_ind_port.html">Kenneth French Data Library industry definitions</a>. They are not GICS sectors. Our portfolio formation rules are described below; we use the industry classification, not the French portfolio return series.</p>'
    body += table(reference)
    body += '<p>IDs 0 (Industry-neutral), −1 (Market-wide) and −2 (Paper-aligned market) are project comparison groups, not industries. <a href="industry_reference.csv">Download the code-to-name reference</a>. Analytical CSVs retain the original abbreviations as stable identifiers.</p>'
    body += """<h2 id="method">Methods and limitations</h2>
<ul><li>U.S. ordinary common shares on NYSE, AMEX and Nasdaq; January market-cap weights drifting within each year, annual stock formation,
lagged historical SIC. Delisting months remain in the panel. First observations and gaps lack reliable lagged classifications and are excluded.</li>
<li>Issuer payout is the ratio of ten consecutive fiscal years of common dividends to net income.
Missing windows and nonpositive cumulative earnings are excluded from sorts; firms must have positive dividends in all ten prior calendar years and ten available fiscal observations.
Issuer accounting is counted once; linked share classes use the largest class's lagged industry.</li>
<li>Historical accounts are revised; these results are retrospective, not point-in-time.</li>
<li>A price-only portfolio unit pays split-adjusted cash per beginning-of-month portfolio unit, then grows by the ex-distribution return.
Annual return includes the year's withdrawn cash dividends; CPI deflates year-end levels.
Invalid months break the unit history. Zero distributions are not replaced by epsilon.</li>
<li>Three regressions with intercepts use the identical consecutive annual pairs: next real return,
next real distribution growth, and next log D/P on current log D/P. Rho uses that predictor sample.
ER = beta(return)/(1 − rho beta(dp)); EDG = −beta(growth)/(1 − rho beta(dp)).
The coefficient restriction and denominator are in the estimates CSV.</li>
<li>95% percentile intervals use joint stationary blocks with expected length five years of regression pairs,
with 500 draws. Gaps force a new block; every observed year can be resampled, including short runs. These conditional intervals do not cover model misspecification,
measurement error or historical accounting revisions. Near-zero denominators and failure of the discounted
terminal condition are flagged, not hidden. No causal or trading-performance claim is made.</li>
<li>Data validation compares cash-event yields to independent total/ex-distribution return fields and reports coverage.
A two-state VAR adds lagged dividend growth as a specification sensitivity. Historical overlap with the authors' portfolios is reported separately. Accounting revisions, the shorter stock history and uncertainty still limit substantive conclusions.</li></ul>"""
    coverage = (
        annual.groupby(["industry_name", "portfolio"])
        .agg(
            first_year=("year", "min"),
            last_year=("year", "max"),
            annual_observations=("year", "size"),
            minimum_firms=("firm_count", "min"),
        )
        .reset_index()
    )
    body += (
        "<details><summary>Sample coverage</summary>" + table(coverage) + "</details>"
    )
    body += f"<p>Retained stock-months: {audit['retained_stock_months']:,}; delisting months retained: {audit['delisting_months_retained']:,}.</p>"
    body += '<h2 id="downloads">Evidence files</h2><ul>'
    for name in [
        "annual.csv",
        "estimates.csv",
        "comparison.csv",
        "var_sensitivity.csv",
        "payout_slope.csv",
        "payout_slope_points.csv",
        "construction.json",
        "sources.json",
        "industry_reference.csv",
    ]:
        body += f'<li><a href="{name}">{name}</a></li>'
    body += "</ul><p>Licensed individual observations remain local. Only aggregate derived results and source metadata are published.</p>"
    render_figures(est, comparison)
    sources = json.loads((cache_dir() / "sources.json").read_text())
    sources["current_analysis_config"] = cfg
    sources["cash_adjustment_hashes"] = {
        p.name: sha256(p)
        for p in sorted(cache_dir().glob("cash_adjustments_*.parquet"))
    }
    write_json(RESULTS / "sources.json", sources)
    html = page(
        "Sector ER Tracker", body, '<a href="../review/">Replication review</a>'
    )
    (RESULTS / "index.html").write_text(
        html.replace(
            "P22 replication and PayoutForecast",
            "P22 replication and Sector ER Tracker",
        )
    )


def site():
    """Copy the dashboard, figures and aggregate result files into docs/sector."""
    destination = ROOT / "docs/sector"
    destination.mkdir(parents=True, exist_ok=True)
    from .accounting_timing import (
        ARTIFACTS as timing_artifacts,
        DIRECTORY as timing_directory,
    )

    if (timing_directory / "manifest.json").exists():
        for name in timing_artifacts:
            target = destination / "accounting_timing" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(timing_directory / name, target)
    elif (destination / "accounting_timing").exists():
        # A pending dashboard must not expose stale optional results from an old build.
        shutil.rmtree(destination / "accounting_timing")
    shutil.copytree(RESULTS / "figures", destination / "figures", dirs_exist_ok=True)
    shutil.copy2(
        RESULTS / "display_comparisons.csv", destination / "display_comparisons.csv"
    )
    for name in ER_ARTIFACTS:
        target = destination / "er_uncertainty" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ER_DIRECTORY / name, target)
    for name in ROBUST_ARTIFACTS:
        target = destination / "forecast_robustness" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROBUST / name, target)
    for name in DYNAMICS_FILES:
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(RESULTS / name, target)
    for name in FORECAST_ARTIFACTS:
        target = destination / "forecast" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(FORECAST / name, target)
    for name in [
        "index.html",
        "annual.csv",
        "estimates.csv",
        "comparison.csv",
        "var_sensitivity.csv",
        "payout_slope.csv",
        "payout_slope_points.csv",
        "construction.json",
        "sources.json",
        "industry_reference.csv",
    ]:
        shutil.copy2(RESULTS / name, destination / name)


def render_figures(estimates, comparison):
    """Render the paired differences with their joint uncertainty at publication size."""
    import matplotlib.pyplot as plt

    from ..figures import save, theme

    theme()
    fig, ax = plt.subplots(figsize=(7, 3.6), layout="constrained")
    if len(comparison):
        for y, row in comparison.reset_index(drop=True).iterrows():
            ax.plot([row.lower, row.upper], [y, y], color="#5E6462", lw=1.2)
            ax.plot(row.low_minus_high_ER, y, "o", color="#1F6F5F", ms=6)
        ax.set_yticks(range(len(comparison)), comparison.comparison)
        ax.invert_yaxis()
    else:
        ax.text(
            0.5,
            0.5,
            "Insufficient common annual pairs",
            transform=ax.transAxes,
            ha="center",
        )
    ax.axvline(0, color="#B6B6B0", ls=":", lw=1)
    ax.set(
        xlabel="Low minus high expected-return share",
        title="Industry control and uncertainty in the payout comparison",
    )
    save(fig, "sector_comparison", RESULTS)
