"""Render supplementary forecast evidence within the Sector ER Tracker dashboard."""

from html import escape

import pandas as pd

from ..extension_report import table


def forecast_section(metrics, protocol, reference):
    """Render actual scores and uncertainty; no live prediction or trading claim."""
    names = reference.set_index("industry_code").industry_name.to_dict()
    groups = list(metrics.groupby(["scope_id", "scope", "portfolio"], sort=True))
    options, panels = [], []
    for index, ((sid, scope, portfolio), rows) in enumerate(groups):
        label = f"{names.get(scope, scope)} · {portfolio}" if sid != -99 else scope
        key = f"forecast-{index}"
        options.append(f'<option value="{key}">{escape(label)}</option>')
        start, end = int(rows.first_target.min()), int(rows.last_target.max())
        missing = rows.missing_target_years.dropna().astype(str).unique()
        gaps = ", ".join(missing) if len(missing) else "None"
        display = rows[["model", "benchmark", "rmse_pp", "r2_oos"]].copy()
        display["Interval"] = [
            f"[{lo:.3f}, {hi:.3f}]" if pd.notna(lo) and pd.notna(hi) else "—"
            for lo, hi in zip(rows.lower, rows.upper)
        ]
        display = display.rename(
            columns={
                "model": "Forecast model",
                "benchmark": "Benchmark",
                "rmse_pp": "RMSE (log pp)",
                "r2_oos": "OOS R²",
            }
        )
        n_years = int(rows.n_years.iloc[0])
        n_predictions = int(rows.n_forecasts.iloc[0])
        panels.append(
            f'<details class="forecast-result" id="{key}" open><summary>{escape(label)}</summary>'
            f'<p class="note">Target years {start}–{end} · {n_years} observed years · '
            f"{n_predictions} forecasts per model. Missing target years inside this range: {escape(gaps)}.</p>"
            + table(display)
            + "</details>"
        )
    pooled = metrics[
        (metrics.scope_id == -99) & (metrics.model == "Payout interaction")
    ]
    mean = pooled[pooled.benchmark == "Historical mean"].iloc[0]
    sign = "lower" if mean.r2_oos > 0 else "higher" if mean.r2_oos < 0 else "equal"
    headline = (
        f"The pooled payout-interaction model has {sign} squared forecast error than the historical mean: "
        f"OOS R² = {mean.r2_oos:.3f}, interval [{mean.lower:.3f}, {mean.upper:.3f}]."
    )
    interval = int(round(protocol["interval_level"] * 100))
    return f"""<section id="forecast-evaluation" aria-labelledby="forecast-title">
<h2 id="forecast-title">Forecast evaluation</h2>
<p class="lead">Does the in-sample pattern help predict next-year returns?</p>
<p><strong>Supplementary analysis.</strong> Sector ER Tracker remains the agreed extension.
These forecasts reuse its annual industry and payout portfolios; they do not replace the decomposition above.</p>
<p>{escape(headline)}</p>
<p>OOS R² compares squared forecast errors with a benchmark. Positive means lower error; negative means higher error.
It is different from the tracker's ER decomposition share. RMSE is measured in real log-return percentage points; lower is better.</p>
<div id="forecast-controls" hidden><label for="forecast-scope">Industry or comparison group</label>
<select id="forecast-scope">{"".join(options)}</select></div>
<div id="forecast-results" aria-live="polite">{"".join(panels)}</div>
<p class="note">Each comparison uses identical portfolio-years for both models. The pooled model fits a separate intercept for each industry/payout sleeve and sums squared errors across the observed sleeves within each year; changing coverage changes the set of sleeves scored.</p>
<details><summary>Forecast design and interpretation</summary>
<p>Expanding-window OLS compares the historical mean, dividend yield alone, and dividend yield plus payout and their interaction.
Training outcomes precede each target year; centering uses training data only. Forecasting starts no earlier than
{protocol["evaluation_start"]}, after at least {protocol["minimum_training_pairs"]} training years.</p>
<p>{interval}% percentile intervals use {protocol["bootstrap_draws"]:,} paired stationary-bootstrap draws with expected block length
{protocol["bootstrap_block_years"]} years. Calendar gaps and the sample boundary force a fresh block; short runs remain eligible.
The models are not refitted in each draw. These conditional intervals are descriptive, not a nested-model significance test.</p>
<p>Revised historical accounts and retrospective portfolio construction make this a pseudo-out-of-sample exercise,
not a real-time backtest. No live forecast, transaction-cost, alpha or trading-performance claim is made.
Classifications overlap; counts of positive results are not independent tests.</p></details>
<p><a href="forecast/metrics.csv">Download forecast scores</a> · <a href="forecast/forecasts.csv">Forecast ledger</a> ·
<a href="forecast/validation.csv">Timing checks</a> · <a href="forecast/manifest.json">Settings and provenance</a></p>
</section>
<style>
#forecast-controls label{{display:block;font-weight:600;margin-bottom:8px}}
#forecast-scope{{font:inherit;padding:12px 40px 12px 12px;max-width:100%;width:650px;border:1px solid #929995;border-radius:0;background-color:#fff;color:#171717;appearance:none;background-image:linear-gradient(45deg,transparent 50%,#404040 50%),linear-gradient(135deg,#404040 50%,transparent 50%);background-position:calc(100% - 19px) 50%,calc(100% - 14px) 50%;background-size:5px 5px;background-repeat:no-repeat}}
.forecast-result td:nth-child(2),.forecast-result th:nth-child(2){{text-align:left}}
#forecast-results table{{min-width:640px}}
</style>
<script>
(() => {{
 const controls = document.getElementById('forecast-controls');
 const selector = document.getElementById('forecast-scope');
 const panels = document.querySelectorAll('.forecast-result');
 const update = () => panels.forEach(panel => {{panel.hidden = panel.id !== selector.value; panel.open = !panel.hidden;}});
 selector.addEventListener('change', update); controls.hidden = false; update();
}})();
</script>"""
