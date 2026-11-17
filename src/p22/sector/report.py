"""Local-only review, with explicit prototype limitations and downloadable evidence."""

import json
import shutil
import pandas as pd
from ..common import ROOT
from ..extension_report import page, table as base_table
from .data import RESULTS, cache_dir, config


def table(frame):
    display = frame.copy()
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
    cfg = config()
    est = pd.read_csv(RESULTS / "estimates.csv", dtype={"window": str})
    annual = pd.read_csv(RESULTS / "annual.csv")
    comparison = pd.read_csv(RESULTS / "comparison.csv")
    audit = json.loads((RESULTS / "construction.json").read_text())
    cols = [
        "industry_name",
        "portfolio",
        "window_start",
        "window_end",
        "n_obs",
        "ER",
        "ER_lower",
        "ER_upper",
        "EDG",
        "EDG_lower",
        "EDG_upper",
        "denominator",
        "quality_flags",
    ]
    full = est[est.window == "full"]
    latest = est[
        (est.estimate_asof == cfg["annual_end_year"])
        & (est.portfolio == "All")
        & (est.industry_id > 0)
    ]
    body = f"""<p class="eyebrow">Research prototype · Local licensed-data review</p>
<h1>Sector ER Tracker</h1><p class="lead">Does the payout association persist within industries?</p>
<p><strong>Measurement work remains.</strong> These estimates use effective distributions inferred from
CRSP CIZ total and ex-distribution returns, not validated cash dividends. They are exploratory and must
not yet be used as evidence that the paper's cash-payout mechanism holds across industries.</p>
<p>Monthly stocks through {cfg['stock_end_month']}; complete annual outcomes through {cfg['annual_end_year']}.
Current revised source snapshot: {cfg['retrieval_cutoff']}. French 12 SIC industries are not GICS sectors.</p>
<nav><a href="#comparison">Within-industry comparison</a><a href="#industry">Industry estimates</a>
<a href="#method">Methods and limitations</a><a href="#downloads">Evidence files</a></nav>
<h2 id="comparison">Payout comparisons on the same years</h2>
<p>Low minus high is a difference in decomposition shares, not a return spread.
Industry-neutral portfolios use the same equal weights across all 12 industries on both sides.
Intervals use paired moving-block draws across all four portfolios.</p>
{table(comparison) if len(comparison) else '<p>Insufficient common annual observations; no comparison reported.</p>'}
<h2 id="industry">Industry estimates</h2>
<p>ER and EDG are model-dependent contributions to variation in log dividend-price ratios.
They are not forecasts or R-squared values. Values outside [0, 1] are retained.
Wide intervals and instability flags argue against ranking industries.</p>
"""
    for window in ["20", "30", "40"]:
        body += (
            f'<details><summary>{window}-year annual window ending {cfg["annual_end_year"]}</summary>'
            + table(latest[latest.window == window][cols])
            + "</details>"
        )
    body += (
        "<details open><summary>Full-sample estimates, including aggregate-market sanity check</summary>"
        + table(full[cols])
        + "</details>"
    )
    body += """<h2 id="method">Methods and limitations</h2>
<ul><li>U.S. ordinary common shares on NYSE, AMEX and Nasdaq; lagged market-cap weights, monthly rebalancing,
lagged historical SIC. Delisting months remain in the panel. First observations and gaps lack reliable lagged classifications and are excluded.</li>
<li>Issuer payout is the ratio of ten consecutive fiscal years of common dividends to net income.
Missing windows and nonpositive cumulative earnings are excluded from sorts; zero payouts remain eligible.
Issuer accounting is counted once; linked share classes use the largest class's lagged industry.</li>
<li>Accounting availability uses the latest of fiscal date plus six months, preliminary date and final date.
Historical revisions remain: this is pseudo-real-time, not point-in-time. Accounts older than two years are excluded.</li>
<li>A price-only portfolio unit pays P(previous) × (R − Rx), then grows by (1 + Rx).
Annual return includes the year's withdrawn effective distributions; CPI deflates year-end levels.
Invalid months break the unit history. Zero distributions are not replaced by epsilon.</li>
<li>Three regressions with intercepts use the identical consecutive annual pairs: next real return,
next real distribution growth, and next log D/P on current log D/P. Rho uses that predictor sample.
ER = beta(return)/(1 − rho beta(dp)); EDG = −beta(growth)/(1 − rho beta(dp)).
The coefficient restriction and denominator are in the estimates CSV.</li>
<li>95% percentile intervals use joint noncircular five-year moving blocks of regression pairs,
with 500 draws. Blocks cannot cross gaps. These conditional intervals do not cover model misspecification,
measurement error or historical accounting revisions. Near-zero denominators and failure of the discounted
terminal condition are flagged, not hidden. No causal or trading-performance claim is made.</li>
<li>Still required before substantive conclusions: split-adjusted cash-dividend reconciliation,
external aggregate-market benchmark, richer forecasting specification, accounting-timing sensitivity,
and robustness to industry weights and sample eligibility. The return-derived proxy is not a completed
cash-dividend implementation of the research brief.</li></ul>"""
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
    body += f'<p>Retained stock-months: {audit["retained_stock_months"]:,}; delisting months retained: {audit["delisting_months_retained"]:,}.</p>'
    body += '<h2 id="downloads">Evidence files</h2><ul>'
    for name in [
        "annual.csv",
        "estimates.csv",
        "comparison.csv",
        "cash_diagnostics.csv",
        "construction.json",
        "sources.json",
    ]:
        body += f'<li><a href="{name}">{name}</a></li>'
    body += "</ul><p>Licensed inputs remain local. This report is excluded from the default public site build and Git history.</p>"
    shutil.copy2(cache_dir() / "sources.json", RESULTS / "sources.json")
    html = page("Sector ER Tracker", body, '<a href="/review/">Replication review</a>')
    (RESULTS / "index.html").write_text(html)


def site():
    destination = ROOT / "docs/sector"
    destination.mkdir(parents=True, exist_ok=True)
    for name in [
        "index.html",
        "annual.csv",
        "estimates.csv",
        "comparison.csv",
        "cash_diagnostics.csv",
        "construction.json",
        "sources.json",
    ]:
        shutil.copy2(RESULTS / name, destination / name)
