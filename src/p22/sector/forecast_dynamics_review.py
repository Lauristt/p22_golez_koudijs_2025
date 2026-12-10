"""Render forecast timing and combination results within the Sector ER Tracker dashboard."""

from html import escape

import pandas as pd

from .forecast_combination import (
    ARTIFACTS as COMBINATION_ARTIFACTS,
    COMBINATIONS,
    DIRECTORY as COMBINATION,
)
from .forecast_cumulative import (
    ARTIFACTS as CUMULATIVE_ARTIFACTS,
    DIRECTORY as CUMULATIVE,
    featured,
)

ANCHOR = "forecast-dynamics"
# Site paths relative to docs/sector, shared by the page links and the release check.
SITE_FILES = [
    *[f"forecast_cumulative/{name}" for name in CUMULATIVE_ARTIFACTS],
    *[f"forecast_combination/{name}" for name in COMBINATION_ARTIFACTS],
]
SINGLE = ["Dividend yield", "Payout interaction"]


def episode_table(episodes):
    """Featured episodes with short headers; every value comes from episodes.csv."""
    f = featured(episodes)
    return pd.DataFrame(
        {
            "Classification": f.panel,
            "Model": f.model,
            "Benchmark": f.benchmark,
            "Years with a gain": [
                f"{p} of {n}" for p, n in zip(f.positive_years, f.n_years)
            ],
            "Best year": f.best_year,
            "Worst year": f.worst_year,
            "Largest year share": f.largest_year_share.round(3),
            "Peak year": f.peak_year,
            "Final cumulative gain": f.final_cumulative.round(3),
            "OOS R²": f.final_r2.round(3),
        }
    )


def combination_summary(metrics):
    """Count classifications per model; the pooled model is reported separately."""
    single = metrics[metrics.scope_id != -99]
    pooled = metrics[metrics.scope_id == -99].set_index("model")
    rows = []
    for model in [*COMBINATIONS, *SINGLE]:
        g = single[single.model == model]
        p = pooled.loc[model] if model in pooled.index else None
        rows.append(
            {
                "Forecast": model,
                "Combination": "Yes" if model in COMBINATIONS else "No",
                "Positive OOS R²": f"{int((g.r2_oos > 0).sum())} of {len(g)}",
                "Interval above zero": int((g.lower > 0).sum()),
                "Median OOS R²": round(float(g.r2_oos.median()), 3),
                "Pooled OOS R²": "—"
                if p is None
                else f"{p.r2_oos:.3f} [{p.lower:.3f}, {p.upper:.3f}]",
            }
        )
    return pd.DataFrame(rows)


def weight_range(weights):
    """Smallest and largest pooled DMSPE weight on the payout interaction."""
    w = weights[weights.scope_id == -99]["Payout interaction"]
    return float(w.min()), float(w.max())


def dynamics_section(render_table, cumulative=CUMULATIVE, combination=COMBINATION):
    """Show when forecasts gained or lost and whether combining them helped."""
    episodes = pd.read_csv(cumulative / "episodes.csv")
    metrics = pd.read_csv(combination / "metrics.csv")
    low, high = weight_range(pd.read_csv(combination / "weights.csv"))
    pooled = featured(episodes)
    pooled = pooled[
        (pooled.panel == pooled.panel.iloc[0])
        & (pooled.model == "Payout interaction")
        & (pooled.benchmark == "Historical mean")
    ].iloc[0]
    parts = [
        f'<section id="{ANCHOR}"><h2>When forecasts gained, and whether combining them helps</h2>',
        "<p>Supplementary to Sector ER Tracker. Both checks reuse the forecast ledger above; neither adds a predictor or changes a model.</p>",
        "<h3>Cumulative squared-error gain</h3>",
        "<p>Each line accumulates the benchmark's squared error minus the model's, by target year (Goyal and Welch 2008). "
        "A rising line means the model forecast better that year; the final value divided by cumulative benchmark loss is the reported out-of-sample R². "
        f"For the {escape(str(pooled.panel).lower())}, the payout interaction gains in {int(pooled.positive_years)} of {int(pooled.n_years)} years "
        f"and ends at {pooled.final_cumulative:.3f} (R² {pooled.final_r2:.3f}).</p>",
        '<figure><img src="forecast_cumulative/figures/cumulative_sse.svg" alt="Cumulative squared-error gain by target year for the featured classifications">'
        "<figcaption>Curves are descriptive and carry no confidence band. Pooled years with more observed sleeves carry more weight.</figcaption></figure>",
        "<details open><summary>Turning points for the featured classifications</summary>",
        "<p>Largest year share is the fraction of all absolute yearly differences contributed by the single most influential year.</p>",
        render_table(episode_table(episodes)),
        '<p><a href="forecast_cumulative/cumulative.csv">Download every curve (CSV)</a> · '
        '<a href="forecast_cumulative/episodes.csv">Download turning points for all classifications (CSV)</a></p></details>',
        "<h3>Forecast combinations</h3>",
        "<p>The standard remedy for unstable predictors averages their forecasts (Rapach, Strauss and Zhou 2010). "
        "The mean combination weights the two regression forecasts equally; the DMSPE combination (Stock and Watson 2004) weights them by "
        "discounted past squared errors, using only years realized before each forecast origin. All rows are scored against the historical mean "
        f"with the same calendar-aware bootstrap. In the pooled model the DMSPE weight on the payout interaction stays between {low:.2f} and {high:.2f}.</p>",
        "<details open><summary>Combination scores across classifications</summary>",
        "<p>Counts refer to overlapping classifications, not independent discoveries. Intervals spanning zero do not establish improved accuracy.</p>",
        render_table(combination_summary(metrics)),
        '<p><a href="forecast_combination/metrics.csv">Download scores for every classification (CSV)</a> · '
        '<a href="forecast_combination/weights.csv">Download DMSPE weights by year (CSV)</a> · '
        '<a href="forecast_combination/forecasts.csv">Download combined forecasts (CSV)</a></p></details>',
        '<p class="note">Only two nested forecasts are combined, so diversification is limited. Revised data make these pseudo-out-of-sample results. '
        '<a href="forecast_cumulative/manifest.json">Timing provenance</a> · '
        '<a href="forecast_combination/manifest.json">Combination settings and provenance</a></p></section>',
    ]
    return "\n".join(parts)
