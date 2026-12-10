"""Render generated forecasting robustness results and aggregate evidence links."""

import pandas as pd

from .forecast_robustness import DIRECTORY


def robustness_section(render_table, directory=DIRECTORY):
    """Show all four checks without treating null results as forecasting value."""
    parts = [
        """<section id="forecast-robustness"><h2>Forecast statistical tests and robustness</h2>
<p>Supplementary to Sector ER Tracker. These checks reuse the forecast evaluation above.
They test whether its conclusions depend on scoring, restrictions, investment assumptions or the evaluation period.</p>"""
    ]
    checks = [
        (
            "summary.csv",
            "Summary across classifications",
            "Counts refer to overlapping classifications, not independent discoveries.",
        ),
        (
            "clark_west.csv",
            "Clark–West predictive-accuracy tests",
            "One-sided adjusted tests for nested forecasts. Read p-values alongside Benjamini–Hochberg q-values across classifications; pooled rows have no cross-classification q-value.",
        ),
        (
            "restricted.csv",
            "Campbell–Thompson forecast restrictions",
            "Wrong-sign slopes revert to the historical mean and forecasts are floored at an ex-ante real bill rate. Positive out-of-sample R² means lower squared error than the stated benchmark; intervals are conditional bootstrap intervals.",
        ),
        (
            "economic_value.csv",
            "Economic value under allocation assumptions",
            "Certainty-equivalent gains are annual percentage points relative to the historical-mean investor. Risk aversion and portfolio-weight bounds are committed settings. Transaction costs are excluded; these are retrospective simulations, not implementable profits.",
        ),
        (
            "start_years.csv",
            "Evaluation-start sensitivity",
            "The same expanding-window ledger is scored from each listed start year. All start dates are shown; intervals spanning zero do not establish improved accuracy.",
        ),
    ]
    for filename, title, caption in checks:
        frame = pd.read_csv(directory / filename)
        parts.append(
            f"<details{' open' if filename == 'summary.csv' else ''}><summary>{title}</summary><p>{caption}</p>"
        )
        parts.append(render_table(frame))
        parts.append(
            f'<p><a href="forecast_robustness/{filename}">Download complete {title.lower()} (CSV)</a></p></details>'
        )
    parts.append("""<p class="note">Revised accounts and retrospective portfolio formation remain limitations.
The bill-rate floor uses origin-year inflation; December CPI is released after year-end.
Statistical significance, forecast accuracy and economic value answer different questions.</p>
<p><a href="forecast_robustness/manifest.json">Robustness settings and source provenance</a> ·
<a href="forecast/mechanism.csv">In-sample interaction coefficients and inference (CSV)</a></p></section>""")
    return "\n".join(parts)
