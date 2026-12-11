"""Generate a single LaTeX report, executed data-tour notebook and publication staging."""

import json
import math
import shutil
from pathlib import Path

import pandas as pd

from .common import OUT, ROOT, sha256, write_json
from .data_quality import QUALITY
from .sector.accounting_timing import DIRECTORY as TIMING, NOTICE as TIMING_NOTICE
from .sector.data import RESULTS
from .sector.er_uncertainty import (
    DIRECTORY as ER_DIRECTORY,
    empirical_caption as er_caption,
    power_caption,
)
from .sector.forecast import DIRECTORY as FORECAST
from .sector.forecast_combination import DIRECTORY as COMBINATION
from .sector.forecast_cumulative import (
    DIRECTORY as CUMULATIVE,
    featured as cumulative_featured,
)
from .sector.forecast_robustness import DIRECTORY as ROBUST
from .sector.payout_slope import caption as payout_slope_caption
from .strip_method_comparison import (
    DIRECTORY as STRIP_METHOD,
    caption as strip_method_caption,
)

REPORT = OUT.parent / "report"
PUBLIC = ROOT / "_output/publication"


def source_comparison_statement(comparison):
    """Describe baseline byte agreement without inferring economic revisions."""
    total = comparison["checked_files"]
    if comparison["passed"]:
        return (
            f"All {total} baseline input files match the reviewed snapshot byte for "
            "byte, with no missing or additional files."
        )
    return (
        f"Inputs differ from the reviewed baseline: {len(comparison['changed'])} "
        f"of {total} baseline files have changed bytes, "
        f"{len(comparison['missing'])} baseline files are missing, and "
        f"{len(comparison['unexpected'])} additional files are present. "
        "This report uses the available input data. Hash differences can reflect "
        "ordering, serialization or vendor revisions; they do not by themselves "
        "establish changed observations. Estimates may differ from the reviewed "
        "release; scientific validation remains enforced."
    )


def interval_interpretation(lower, upper):
    """Describe the interval sign without presuming a scientific ordering."""
    if not (math.isfinite(lower) and math.isfinite(upper)) or lower > upper:
        return "A valid interval is unavailable; no uncertainty-based payout ordering is reported."
    if lower <= 0 <= upper:
        return "The interval includes zero, so this sample does not establish a payout ordering within industries."
    direction = "higher" if lower > 0 else "lower"
    return f"The interval excludes zero: low-payout ER is {direction} than high-payout ER under this specification. This conditional comparison does not establish causation or robustness to model choice."


def forecast_interpretation(metrics):
    """Compare realized forecast RMSE without treating point estimates as inference."""
    indexed = metrics.set_index("model").rmse_log_pp
    names = ["Payout interaction", "Dividend yield", "Historical mean"]
    if not all(
        name in indexed and math.isfinite(indexed[name]) and indexed[name] >= 0
        for name in names
    ):
        return "Comparable forecast RMSE values are unavailable; no forecast ranking is reported."
    value = indexed["Payout interaction"]
    comparisons = []
    for name in names[1:]:
        benchmark = indexed[name]
        relation = (
            "lower than"
            if value < benchmark
            else "higher than"
            if value > benchmark
            else "equal to"
        )
        comparisons.append(f"{relation} {name.lower()}")
    return (
        "The interaction RMSE is "
        + " and ".join(comparisons)
        + ". These are sample performance comparisons, not evidence of statistically established forecasting improvement."
    )


def forecast_caption(metrics):
    """Generate both numerical ranking and qualified interpretation from current metrics."""
    interpretation = forecast_interpretation(metrics)
    if "unavailable" in interpretation:
        return interpretation
    best = metrics.loc[metrics.rmse_log_pp.idxmin()]
    interaction = metrics[metrics.model == "Payout interaction"].iloc[0]
    return f"A lowest-RMSE model is {best.model} ({best.rmse_log_pp:.2f} log percentage points); the payout-interaction RMSE is {interaction.rmse_log_pp:.2f}. {interpretation}"


def sector_forecast_headline():
    m = pd.read_csv(FORECAST / "metrics.csv")
    m = m[m.model == "Payout interaction"]
    vs_mean = m[m.benchmark == "Historical mean"]
    vs_yield = m[m.benchmark == "Dividend yield"]
    pooled = vs_mean[vs_mean.scope_id == -99].iloc[0]
    pooled_yield = vs_yield[vs_yield.scope_id == -99].iloc[0]
    return vs_mean, vs_yield, pooled, pooled_yield


def sector_forecast_caption():
    """Summarize supplementary forecasts from its generated metrics, never fixed text."""
    vs_mean, vs_yield, pooled, pooled_yield = sector_forecast_headline()
    single = vs_mean[vs_mean.scope_id != -99]
    positive = int((single.r2_oos > 0).sum())
    excluded = int((single.lower > 0).sum())
    return (
        f"Payout-interaction forecasts beat the historical mean (positive out-of-sample R2) in {positive} of {len(single)} classifications; "
        f"{excluded} have a 95 percent block-bootstrap interval above zero. The pooled within-industry model has R2 {pooled.r2_oos:.3f} "
        f"[{pooled.lower:.3f}, {pooled.upper:.3f}] against the mean and {pooled_yield.r2_oos:.3f} against dividend yield alone, over target years "
        f"{int(pooled.first_target)}-{int(pooled.last_target)}. Classifications overlap, so counts are not independent tests."
    )


def mechanism_caption():
    row = pd.read_csv(FORECAST / "mechanism.csv").set_index("term").loc["dp x payout"]
    sign = (
        "negative, consistent with the supplementary hypothesis"
        if row.coefficient < 0
        else "nonnegative, contrary to the supplementary hypothesis"
    )
    significance = (
        "its 95 percent interval excludes zero"
        if row.lower > 0 or row.upper < 0
        else "its 95 percent interval includes zero"
    )
    return (
        f"In-sample pooled test with sleeve intercepts and year-clustered errors. The dp-by-payout coefficient is {row.coefficient:.3f} "
        f"[{row.lower:.3f}, {row.upper:.3f}], {sign}; {significance}."
    )


def sector_forecast_summary():
    vs_mean, vs_yield, pooled, pooled_yield = sector_forecast_headline()
    return (
        "At each year-end from the first target year, three nested OLS models are refitted on outcomes observed earlier: the historical mean, "
        "the dividend-price ratio alone, and the dividend-price ratio with the lagged ten-year payout ratio and their interaction. "
        "Models are fitted separately for every classification and jointly across within-industry payout sleeves with one intercept per sleeve. "
        "Settings are committed; the calendar-aware stationary-bootstrap correction follows review. "
        + sector_forecast_caption()
        + " "
        + mechanism_caption()
        + " A null or negative result is the answer to the supplementary question. These retrospective data cannot establish real-time forecast performance."
    )


def forecast_robustness_caption():
    """Summarize the robustness checks from their generated summary, never fixed text."""
    t = pd.read_csv(ROBUST / "summary.csv").set_index(
        ["analysis", "model", "benchmark"]
    )
    cw = t.loc[("Clark-West test", "Payout interaction", "Historical mean")]
    cwy = t.loc[("Clark-West test", "Payout interaction", "Dividend yield")]
    ct = t.loc[("Restricted R2 (CT)", "Payout interaction", "Historical mean")]
    cty = t.loc[("Restricted R2 (CT)", "Dividend yield", "Historical mean")]
    ce = t.loc[("CER gain (pp per year)", "Payout interaction", "Historical mean")]
    value = pd.read_csv(ROBUST / "economic_value.csv")
    sleeves = value[(value.scope_id == -99) & (value.model == "Payout interaction")]
    starts = pd.read_csv(ROBUST / "start_years.csv")
    s = starts[starts.model == "Payout interaction"]
    above = int((s.pooled_lower > 0).sum())
    return (
        f"Clark-West tests reject equal accuracy in favour of the payout-interaction model against the historical mean at the one-sided 5 percent level in {int(cw.favourable)} of {int(cw.classifications)} classifications "
        f"({int(cw.strict)} after Benjamini-Hochberg adjustment) and against dividend yield alone in {int(cwy.favourable)} ({int(cwy.strict)} adjusted); pooled statistics are {cw.pooled:.2f} (one-sided {cw.pooled_detail}) and {cwy.pooled:.2f} (one-sided {cwy.pooled_detail}). "
        f"Campbell-Thompson restrictions (wrong-sign dp slopes revert to the mean; forecasts are floored at an ex-ante real bill rate) give pooled R2 {ct.pooled:.3f} {ct.pooled_detail} for the payout interaction and {cty.pooled:.3f} {cty.pooled_detail} for dividend yield; "
        f"{int(ct.favourable)} of {int(ct.classifications)} classifications have positive restricted payout-interaction R2. "
        f"A mean-variance investor gains certainty-equivalent return in {int(ce.favourable)} of {int(ce.classifications)} classifications (median {ce['median']:.2f} percentage points per year; in the pooled model, {int((sleeves.cer_gain_pp > 0).sum())} of {len(sleeves)} sleeves gain). "
        f"Across first scored years {int(s.evaluation_start.min())}-{int(s.evaluation_start.max())}, pooled payout-interaction R2 ranges from {s.pooled_r2.min():.3f} to {s.pooled_r2.max():.3f}, "
        f"and {above} of {len(s)} pooled intervals lie above zero. The start grid is reported in full, not selected."
    )


def start_years_caption():
    n = int(pd.read_csv(ROBUST / "start_years.csv").classifications.max())
    return (
        f"Evaluation-start sensitivity. One expanding-window ledger is scored from each first target year against the historical mean, over {n} classifications; "
        "forecasts do not depend on the start, which only changes the scored window. Positive counts single classifications with R2 above zero; pooled bounds are 95 percent calendar-aware bootstrap intervals."
    )


def cumulative_caption():
    """Describe when payout information helped, from the generated episode table."""
    e = cumulative_featured(pd.read_csv(CUMULATIVE / "episodes.csv"))
    e = e[(e.model == "Payout interaction") & (e.benchmark == "Historical mean")]
    pooled, market = e.iloc[0], e.iloc[1]
    return (
        "Cumulative squared-error gain of the payout-interaction model over the historical mean, by target year (Goyal-Welch style); "
        "a rising line means the model forecast better that year. "
        f"For the pooled within-industry sleeves the yearly gain is positive in {int(pooled.positive_years)} of {int(pooled.n_years)} years; "
        f"the worst year is {int(pooled.worst_year)} and the best is {int(pooled.best_year)}, and the single most influential year "
        f"accounts for {pooled.largest_year_share:.0%} of all absolute yearly differences. The curve ends at {pooled.final_cumulative:.3f}, "
        f"which divided by cumulative benchmark loss is the reported R2 {pooled.final_r2:.3f}. "
        f"For the paper-aligned market portfolio of all payers the gain is positive in {int(market.positive_years)} of {int(market.n_years)} years, "
        f"peaking in {int(market.peak_year)} at {market.peak_cumulative:.3f} and ending at {market.final_cumulative:.3f} (R2 {market.final_r2:.3f}). "
        "The build checks that every curve's final running R2 equals the reported OOS R2. Curves are descriptive and carry no confidence band."
    )


def cumulative_table_caption():
    return (
        "When payout information helped. For the featured classifications and each nested comparison: years with a positive yearly gain, "
        "the best and worst single years, the share of absolute yearly differences from the most influential year, where the cumulative gain "
        "peaks, and its final value and implied OOS R2. All classifications are in the published cumulative and episode files."
    )


def combination_caption():
    """Compare combination and single-model forecasts from generated metrics."""
    m = pd.read_csv(COMBINATION / "metrics.csv")
    single = m[m.scope_id != -99]
    pooled = m[m.scope_id == -99].set_index("model")

    def count(model):
        g = single[single.model == model]
        return (
            int((g.r2_oos > 0).sum()),
            len(g),
            int((g.lower > 0).sum()),
            g.r2_oos.median(),
        )

    labels = {
        "Mean combination": "mean combination",
        "DMSPE combination": "DMSPE combination",
        "Dividend yield": "dividend yield",
        "Payout interaction": "payout interaction",
    }
    parts = []
    for model, label in labels.items():
        positive, n, above, median = count(model)
        parts.append(
            f"{label} {positive} of {n} (median {median:.3f}, {above} with interval above zero)"
        )
    mean, dmspe = pooled.loc["Mean combination"], pooled.loc["DMSPE combination"]
    w = pd.read_csv(COMBINATION / "weights.csv")
    w = w[w.scope_id == -99]["Payout interaction"]
    return (
        "Combination forecasts (Rapach, Strauss and Zhou 2010) average the dividend-yield and payout-interaction forecasts, equally or with "
        "discounted-MSPE weights that use only target years realized before each forecast origin. Positive out-of-sample R2 against the historical mean: "
        + "; ".join(parts)
        + f". Pooled within-industry R2 is {mean.r2_oos:.3f} [{mean.lower:.3f}, {mean.upper:.3f}] for the mean combination and "
        f"{dmspe.r2_oos:.3f} [{dmspe.lower:.3f}, {dmspe.upper:.3f}] for DMSPE, against {pooled.loc['Dividend yield'].r2_oos:.3f} and "
        f"{pooled.loc['Payout interaction'].r2_oos:.3f} for the single models. In the pooled model the DMSPE weight on the payout interaction stays between "
        f"{w.min():.2f} and {w.max():.2f}"
        + (
            ", so the two combinations nearly coincide"
            if w.max() - w.min() < 0.05 and abs(w.mean() - 0.5) < 0.05
            else ""
        )
        + ". Component scores are checked against the baseline metrics."
    )


# Every retained publication chart and its aggregate input has an explicit registry entry.
EXTRA_PUBLICATION = {
    "sector_er_diagnostics.csv": ER_DIRECTORY / "diagnostics.csv",
    "sector_er_simulation.csv": ER_DIRECTORY / "simulation_metrics.csv",
    "sector_er_draws.csv": ER_DIRECTORY / "bootstrap_draws.csv",
    "sector_er_uncertainty.svg": ER_DIRECTORY / "figures/er_uncertainty.svg",
    "sector_er_power.svg": ER_DIRECTORY / "figures/er_power.svg",
    "sector_display_comparisons.csv": RESULTS / "display_comparisons.csv",
    "var_sensitivity.csv": RESULTS / "var_sensitivity.csv",
    "sector_payout_slope.csv": RESULTS / "payout_slope.csv",
    "sector_payout_slope_points.csv": RESULTS / "payout_slope_points.csv",
    "sector_payout_slope.svg": RESULTS / "figures/payout_slope.svg",
    "industry_reference.csv": RESULTS / "industry_reference.csv",
    "annual_coverage.csv": QUALITY / "annual_coverage.csv",
    "validation_summary.csv": OUT / "validation/summary.csv",
    "published_comparison.csv": OUT / "validation/published_comparison.csv",
    **{
        f"strip_method_{name}.csv": STRIP_METHOD / f"{name}.csv"
        for name in [
            "estimates",
            "contrasts",
            "coverage",
            "agreement",
            "window_audit",
            "validation",
        ]
    },
    "strip_method_comparison.svg": STRIP_METHOD / "figures/strip_method_comparison.svg",
    "author_summary.csv": OUT / "figure_data/figure_3_author_summary.csv",
    "forecast_ledger.csv": OUT / "extension/forecasts.csv",
    "forecast_metrics.csv": OUT / "extension/metrics.csv",
    "forecast_validation.csv": OUT / "extension/validation.csv",
    "forecast_loss_comparisons.csv": OUT / "extension/loss_comparisons.csv",
    "baseline_validation.svg": OUT / "figures/validation.svg",
    "author_summary.svg": OUT / "figures/figure_3_author_summary.svg",
    "forecast_predictions.svg": OUT / "extension/forecasts.svg",
    "forecast_loss.svg": OUT / "extension/loss.svg",
    "forecast_validation.svg": OUT / "extension/validation.svg",
    "sector_forecast_ledger.csv": FORECAST / "forecasts.csv",
    "sector_forecast_metrics.csv": FORECAST / "metrics.csv",
    "sector_forecast_mechanism.csv": FORECAST / "mechanism.csv",
    "sector_forecast_validation.csv": FORECAST / "validation.csv",
    "sector_forecast_r2.svg": FORECAST / "figures/forecast_r2.svg",
    "sector_forecast_robustness_summary.csv": ROBUST / "summary.csv",
    "sector_forecast_clark_west.csv": ROBUST / "clark_west.csv",
    "sector_forecast_restricted.csv": ROBUST / "restricted.csv",
    "sector_forecast_economic_value.csv": ROBUST / "economic_value.csv",
    "sector_forecast_start_years.csv": ROBUST / "start_years.csv",
    "sector_forecast_cumulative.csv": CUMULATIVE / "cumulative.csv",
    "sector_forecast_episodes.csv": CUMULATIVE / "episodes.csv",
    "sector_forecast_cumulative_sse.svg": CUMULATIVE / "figures/cumulative_sse.svg",
    "sector_forecast_combination_metrics.csv": COMBINATION / "metrics.csv",
    "sector_forecast_combination_weights.csv": COMBINATION / "weights.csv",
}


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


def detailed_robustness_panels(frame):
    """Preserve every field and row in readable panels with repeated identifying keys."""
    grouping = [c for c in ["model", "benchmark", "restriction"] if c in frame]
    keys = [c for c in ["scope", "portfolio"] if c in frame]
    for values, group in frame.groupby(grouping, sort=False, dropna=False):
        values = values if isinstance(values, tuple) else (values,)
        label = "; ".join(f"{key}: {value}" for key, value in zip(grouping, values))
        remaining = [c for c in frame if c not in grouping + keys]
        for offset in range(0, len(remaining), 4):
            yield label, group[keys + remaining[offset : offset + 4]]


def validate_report_coverage(manifest):
    """Require the dashboard's core result tables in the generated report inventory."""
    required = {
        *(
            f"replication/strip_method_comparison/{name}.csv"
            for name in ["estimates", "contrasts", "coverage", "agreement"]
        ),
        *(
            f"sector/forecast_robustness/{name}.csv"
            for name in [
                "summary",
                "start_years",
                "clark_west",
                "restricted",
                "economic_value",
            ]
        ),
        "sector/comparison.csv",
        "sector/er_uncertainty/diagnostics.csv",
        "sector/er_uncertainty/simulation_metrics.csv",
        "sector/estimates.csv",
        "sector/display_comparisons.csv",
        "sector/payout_slope.csv",
        "sector/forecast/metrics.csv",
        "sector/forecast/mechanism.csv",
    }
    included = {entry["path"] for entry in manifest if entry["kind"] == "table"}
    missing = required - included
    if missing:
        raise ValueError(f"Dashboard results missing from report: {sorted(missing)}")


def tables():
    """Enumerate every displayed results table; observation ledgers remain data files."""
    items = [
        (
            STRIP_METHOD / "estimates.csv",
            "Strip method and sample comparison. "
            + strip_method_caption(pd.read_csv(STRIP_METHOD / "estimates.csv")),
        ),
        (
            STRIP_METHOD / "contrasts.csv",
            "Strip descriptive contrasts on matched outcome calendars. Differences change measurement, extend the sample with a fixed method, or combine both. They are not causal effects or significance tests.",
        ),
        (
            STRIP_METHOD / "coverage.csv",
            "Strip calendar coverage. All outcome windows require 12 consecutive valid monthly returns and inflation and 13 valid dividend levels. Omitted windows are retained in the downloadable audit.",
        ),
        (
            STRIP_METHOD / "agreement.csv",
            "Strip measurement agreement on observed common months. Correlation and RMSE are descriptive; earlier construction thresholds remain exploratory.",
        ),
    ]
    for folder, title in [
        (OUT, "Paper-sample replication"),
        (OUT / "update", "Updated data"),
    ]:
        for n in [1, 2, 4, 5, 6, 7]:
            path = folder / f"tables/table_{n}.csv"
            items.append((path, f"{title}: Table {n}. " + table_caption(n, folder)))
    items.extend(
        [
            (
                ROBUST / "clark_west.csv",
                "Detailed Clark-West tests. One-sided p-values test incremental predictive accuracy; q-values adjust across overlapping classifications. Small unadjusted p-values alone do not establish a robust forecasting gain.",
            ),
            (
                ROBUST / "restricted.csv",
                "Detailed restricted forecasts. Positive out-of-sample R2 indicates lower error than the historical mean; intervals spanning zero do not establish improvement. The bill-rate floor uses origin-year inflation, whose December value is released after year-end.",
            ),
            (
                ROBUST / "economic_value.csv",
                "Detailed economic-value simulation. CER gains are annual percentage points relative to the historical-mean investor under committed risk aversion and weight bounds. Transaction costs are excluded and retrospective accounts prevent interpreting these as attainable profits.",
            ),
        ]
    )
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
                RESULTS / "payout_slope.csv",
                payout_slope_caption(),
            ),
            (
                ER_DIRECTORY / "diagnostics.csv",
                er_caption(
                    pd.read_csv(ER_DIRECTORY / "diagnostics.csv"),
                    pd.read_csv(ER_DIRECTORY / "comparisons.csv"),
                ),
            ),
            (
                ER_DIRECTORY / "simulation_metrics.csv",
                power_caption(pd.read_csv(ER_DIRECTORY / "simulation_metrics.csv")),
            ),
            (
                RESULTS / "var_sensitivity.csv",
                "Richer specification. A two-state VAR adds lagged dividend growth; point estimates reveal forecasting-specification sensitivity and are not significance tests.",
            ),
            (
                FORECAST / "metrics.csv",
                sector_forecast_caption(),
            ),
            (
                FORECAST / "mechanism.csv",
                mechanism_caption(),
            ),
            (
                ROBUST / "summary.csv",
                "Sector PayoutForecast robustness. " + forecast_robustness_caption(),
            ),
            (
                ROBUST / "start_years.csv",
                start_years_caption(),
            ),
            (
                CUMULATIVE / "episodes.csv",
                cumulative_table_caption(),
            ),
            (
                COMBINATION / "metrics.csv",
                combination_caption(),
            ),
            (
                FORECAST / "validation.csv",
                "Sector PayoutForecast timing checks. Shocking later outcomes and predictors leaves every earlier forecast unchanged, training always ends before the target year and all models are scored on identical portfolio-years. These checks support alignment, not forecasting value.",
            ),
            (
                OUT / "extension/metrics.csv",
                "Aggregate-market PayoutForecast on the authors' 1871-2022 series, a supplementary aggregate-market sensitivity. Out-of-sample loss comparisons use expanding windows from 1946.",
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
                "Aggregate-market forecast loss differences. Intervals spanning zero do not establish improved predictive accuracy.",
            ),
            (
                OUT / "extension/validation.csv",
                "Aggregate-market timing and input checks. Passing these checks supports forecast alignment, not forecasting usefulness.",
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
    items.append(
        (
            OUT / "validation/published_comparison.csv",
            "Cell-by-cell replication acceptance. Numeric cells are compared with the frozen printed-value tolerance; supplied historical smoothing constants are explicitly excluded from independent evidence.",
        )
    )
    items.append(
        (
            QUALITY / "annual_coverage.csv",
            "Annual coverage reasons. Counts distinguish eligibility failures, incomplete calendar years and invalid monthly observations; unexplained omissions stop the pipeline.",
        )
    )
    items.append(
        (
            RESULTS / "display_comparisons.csv",
            "Descriptive industry comparisons. ER-minus-mean uses only All portfolios with identical actual regression years; aggregate checks are excluded from the reference. Blank differences identify incomparable samples. A positive difference is not statistical significance or higher expected returns.",
        )
    )
    if (TIMING / "manifest.json").exists():
        items.extend(
            [
                (
                    TIMING / "er_timing_change.csv",
                    "Accounting timing: change in Low-minus-High ER, reporting availability minus prior calendar year. Identical calendar draws across both modes give paired 95 percent intervals. "
                    + TIMING_NOTICE,
                ),
                (
                    TIMING / "slope_timing_change.csv",
                    "Accounting timing: change in payout slope, in ER per 10 percentage points of payout. Groups and calendar years are shared across modes; intervals use paired stationary draws.",
                ),
                (
                    TIMING / "forecast_metrics.csv",
                    "Accounting timing: pooled forecasts fitted on identical training keys and scored on common evaluation keys. Portfolio return targets still differ across modes. R2 and RMSE describe construction sensitivity, not a real-time forecasting advantage.",
                ),
            ]
        )
    return items


def table_caption(number, folder):
    """Derive takeaways from the table being displayed, never from fixed result text."""
    f = pd.read_csv(folder / f"tables/table_{number}.csv", index_col=0)
    if number in [2, 5, 7]:
        er = f.loc["ER"].dropna()
        return f"Estimated ER ranges from {er.min():.3f} to {er.max():.3f}; shares are model-dependent and are not clipped to zero or one."
    if number == 4:
        return f"Mean payout ranges from {f.loc['Payout (%)'].min():.1f}% to {f.loc['Payout (%)'].max():.1f}% across historical samples. Postwar smoothing is calculated from nominal growth; historical smoothing remains supplied or unavailable."
    if number == 1:
        returns = f.loc["Return mean (%)"]
        return f"Mean annual market return is {returns.iloc[0]:.2f}% versus {returns.iloc[1]:.2f}% for dividend strips; their different cash-flow horizons motivate the predictability comparison."
    payout = f.loc["Payout (%)"]
    return f"Mean portfolio payout ranges from {payout.min():.1f}% to {payout.max():.1f}%; the portfolio sorts therefore create variation in the paper's duration proxy. Missing earnings constrain payout and smoothing summaries."


def report():
    """Write one self-contained generated TeX document and compile its PDF to convergence."""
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
The project reproduces Golez and Koudijs (2025). The consultation-agreed extension, Sector ER Tracker, asks whether payout-related valuation decompositions persist within industries. It helps equity researchers distinguish payout associations from industry composition and estimation instability. Supplementary Sector PayoutForecast reuses these portfolios to evaluate next-year return forecasts. ER is a model-dependent contribution to log dividend-price variation, not an expected return or trading signal.
"""
    ]
    parts.append(
        tex_escape(
            f"The paper-sample translation reproduces {count} independently calculated numeric cells within the committed rounding tolerance. Two historical Table 4 smoothing entries remain unrecomputed because early earnings and the upstream estimation file are absent. The postwar entry is recomputed using nominal growth; the real-growth convention is reported separately."
        )
    )
    source_comparison = json.loads(
        (OUT.parent / "snapshot_verification.json").read_text()
    )
    parts.append(
        "\n\\subsection{Input data and reviewed baseline}\n"
        + tex_escape(source_comparison_statement(source_comparison))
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
        "\n\\subsection{Strip measurement and sample horizon}\n"
        + tex_escape(strip_method_caption(pd.read_csv(STRIP_METHOD / "estimates.csv")))
    )
    parts.append(
        "\n\\subsection{Supplementary forecast evaluation}\n"
        + tex_escape(sector_forecast_summary())
        + "\n\n"
        + tex_escape(
            "Robustness. Four standard follow-ups test whether the null result is an artifact of the scoring choice. "
            + forecast_robustness_caption()
            + " No transaction costs are charged; the bounded weight is an evaluation device, not a trading recommendation."
        )
        + "\n\n"
        + tex_escape("Timing. " + cumulative_caption())
        + "\n\n"
        + tex_escape("Combination. " + combination_caption())
        + "\n\n\\subsection{Agreed extension: Sector ER Tracker}\nThe tracker compares payout groups within industries, equal industry weights across sides, and market-wide sorts on common years. Annual stock formation uses established dividend payers and lagged accounting. The exercise uses revised accounts and is retrospective, not point-in-time.\n"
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
        "\n\\section{Generated results}\nAll numerical results, captions containing estimates, tables and figures below are generated from pipeline artifacts. Sector ER Tracker is the agreed extension. Sector and aggregate-market forecasts are supplementary analyses.\n"
    )
    smooth = json.loads((OUT / "diagnostics/history.json").read_text())["smoothing"]
    parts.append(
        tex_escape(
            f"Postwar smoothing equals {smooth['nominal']:.3f} using nominal growth and {smooth['real']:.3f} using real growth, over {smooth['matched_growth_years']} matched growth observations. The nominal convention matches the printed entry; this convention distinction remains explicit."
        )
    )
    manifest = []
    for path, caption in tables():
        f = pd.read_csv(path)
        if path.parent == TIMING:
            if path.name == "forecast_metrics.csv":
                if {"scope_id", "benchmark"}.issubset(f.columns):
                    f = f[
                        (f["sample"] == "Common training and evaluation keys")
                        & (f.scope_id == -99)
                        & (f.benchmark == "Historical mean")
                    ]
                    f = f.reindex(
                        columns=[
                            "mode",
                            "model",
                            "n_years",
                            "r2_oos",
                            "rmse_pp",
                            "lower",
                            "upper",
                        ]
                    )
                else:
                    f = f.reindex(columns=["mode", "sample", "status"])
                f["mode"] = f["mode"].replace(
                    {
                        "prior_calendar_year": "Prior year",
                        "reporting_availability": "Available",
                    }
                )
            else:
                key = (
                    "industry_id"
                    if path.name == "er_timing_change.csv"
                    else "specification"
                )
                f = f.reindex(
                    columns=[key, "n_years", "change", "lower", "upper", "status"]
                )
                if key == "industry_id":
                    f[key] = f[key].map({-1: "Market-wide", 0: "Industry-neutral"})
        if path.parent == ROBUST and path.name in {
            "clark_west.csv",
            "restricted.csv",
            "economic_value.csv",
        }:
            for label, panel in detailed_robustness_panels(f):
                panel = panel.copy()
                for column in panel.select_dtypes(include="object"):
                    panel[column] = panel[column].map(
                        lambda x: ascii_text(x) if pd.notna(x) else "--"
                    )
                # Wrapped fixed widths prevent long field names from overflowing.
                panel.columns = [c.replace("_", " ") for c in panel.columns]
                parts.append("\n\\begin{landscape}\\scriptsize\n")
                parts.append(
                    panel.to_latex(
                        index=False,
                        escape=True,
                        longtable=True,
                        column_format="p{4cm}p{2cm}"
                        + "p{3cm}" * (len(panel.columns) - 2),
                        float_format=lambda x: f"{x:.5g}",
                        na_rep="--",
                        caption=tex_escape(caption + " " + label),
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
            continue
        if path.name == "display_comparisons.csv":
            f = f[
                [
                    "window",
                    "industry_name",
                    "portfolio",
                    "ER",
                    "reference_mean",
                    "ER_minus_mean",
                ]
            ]
            f = f.rename(
                columns={
                    "industry_name": "industry",
                    "reference_mean": "ref mean",
                    "ER_minus_mean": "ER minus mean",
                }
            )
        if path.name == "published_comparison.csv":
            f = f.drop(columns=["status"])
            f["tolerance"] = f["tolerance"].map(lambda x: f"{x:.4g}")
            f["difference"] = f["difference"].map(
                lambda x: f"{x:.3g}" if pd.notna(x) else "—"
            )
        if path.name == "annual_coverage.csv":
            f = (
                f.groupby(["portfolio", "reason"])
                .size()
                .rename("portfolio_years")
                .reset_index()
            )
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
        if path == RESULTS / "estimates.csv":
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
        if path == ER_DIRECTORY / "diagnostics.csv":
            f = f[
                [
                    "comparison",
                    "portfolio",
                    "n_pairs",
                    "denominator",
                    "lower",
                    "upper",
                    "near_zero_fraction",
                    "terminal_failure_fraction",
                ]
            ]
            f.columns = [
                "comparison",
                "side",
                "pairs",
                "denom.",
                "lower",
                "upper",
                "near zero",
                "terminal fail",
            ]
        if path == ER_DIRECTORY / "simulation_metrics.csv":
            f = f[
                [
                    "persistence",
                    "true_difference",
                    "sample_design",
                    "rejection_rate",
                    "rejection_mc_se",
                    "coverage",
                    "coverage_mc_se",
                    "undefined_interval_fraction",
                ]
            ]
            f.columns = [
                "phi",
                "true diff.",
                "sample",
                "reject",
                "MCSE",
                "coverage",
                "MCSE cover",
                "undefined",
            ]
        if path == RESULTS / "payout_slope.csv":
            # Short headers keep the table on one landscape page; years are in the caption.
            f = pd.DataFrame(
                {
                    "specification": f.specification,
                    "sample": f["sample"],
                    "groups": f.n_groups.map(str),
                    "slope per 10pp": f.slope_per_10pp,
                    "lower": f.lower,
                    "upper": f.upper,
                    "R2": f.r_squared,
                }
            )
        if path == FORECAST / "metrics.csv":
            f = f[f.model == "Payout interaction"][
                [
                    "scope",
                    "portfolio",
                    "benchmark",
                    "first_target",
                    "last_target",
                    "n_years",
                    "r2_oos",
                    "lower",
                    "upper",
                ]
            ]
        if path == ROBUST / "summary.csv":
            f = f[
                [
                    "analysis",
                    "model",
                    "benchmark",
                    "classifications",
                    "favourable",
                    "strict",
                    "median",
                    "pooled",
                    "pooled_detail",
                ]
            ]
        if path == COMBINATION / "metrics.csv":
            f = f[
                (f.scope_id == -99)
                | ((f.scope == "Paper-aligned market") & (f.portfolio == "All"))
                | (f.scope == "Market-wide")
            ][
                [
                    "scope",
                    "portfolio",
                    "model",
                    "first_target",
                    "last_target",
                    "r2_oos",
                    "lower",
                    "upper",
                ]
            ]
        if path == CUMULATIVE / "episodes.csv":
            f = cumulative_featured(f)
            # Short headers keep all eleven fields on one landscape page.
            f["positive"] = [f"{p} of {n}" for p, n in zip(f.positive_years, f.n_years)]
            f = f[
                [
                    "panel",
                    "model",
                    "benchmark",
                    "positive",
                    "best_year",
                    "worst_year",
                    "largest_year_share",
                    "peak_year",
                    "final_cumulative",
                    "final_r2",
                ]
            ].rename(
                columns={
                    "best_year": "best",
                    "worst_year": "worst",
                    "largest_year_share": "top share",
                    "peak_year": "peak",
                    "final_cumulative": "final gain",
                    "final_r2": "final R2",
                }
            )
        if path == ROBUST / "start_years.csv":
            f = f[
                [
                    "evaluation_start",
                    "model",
                    "positive_r2",
                    "interval_above_zero",
                    "median_r2",
                    "pooled_r2",
                    "pooled_lower",
                    "pooled_upper",
                ]
            ]
        if path.name == "checks.csv":
            for column in ["observed", "tolerance"]:
                f[column] = f[column].map(lambda value: f"{value:.3g}")
        if path.name == "validation.csv":
            f = f.drop(columns=["detail"], errors="ignore")
        if path.parent == STRIP_METHOD:
            columns = {
                "estimates.csv": [
                    "variant",
                    "sample",
                    "n_obs",
                    "ER",
                    "EDG",
                    "return_t",
                    "growth_t",
                ],
                "contrasts.csv": [
                    "contrast",
                    "statistic",
                    "left_value",
                    "right_value",
                    "difference",
                    "left_n",
                    "right_n",
                ],
                "coverage.csv": [
                    "variant",
                    "first_month",
                    "last_month",
                    "potential_windows",
                    "valid_windows",
                    "common_windows",
                    "omitted_windows",
                ],
                "agreement.csv": [
                    "period",
                    "variable",
                    "n_months",
                    "correlation",
                    "rmse",
                    "median_absolute_difference",
                ],
            }
            f = f[columns[path.name]].rename(
                columns={
                    "median_absolute_difference": "median abs gap",
                    "potential_windows": "potential",
                    "valid_windows": "valid",
                    "common_windows": "common",
                    "omitted_windows": "omitted",
                }
            )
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
    # All generated publication figures, including the aggregate-market forecast plots.
    figure_paths = sorted(
        set(
            [
                *OUT.glob("figures/*.png"),
                *(OUT / "update/figures").glob("*.png"),
                *(OUT / "extension").glob("*.png"),
                *(QUALITY / "figures").glob("*.png"),
                *(RESULTS / "figures").glob("*.png"),
                *(ER_DIRECTORY / "figures").glob("*.png"),
                *(FORECAST / "figures").glob("*.png"),
                *(CUMULATIVE / "figures").glob("*.png"),
                STRIP_METHOD / "figures/strip_method_comparison.png",
            ]
        )
    )
    figure_dir = REPORT / "figures"
    figure_dir.mkdir(exist_ok=True)
    for i, path in enumerate(figure_paths):
        target = figure_dir / f"figure_{i}.png"
        shutil.copy2(path, target)
        if path.stem == "strip_method_comparison":
            caption = strip_method_caption(pd.read_csv(STRIP_METHOD / "estimates.csv"))
        elif path.stem == "data_validation":
            caption = quality["caption"]
        elif path.stem == "forecast_r2":
            caption = sector_forecast_caption()
        elif path.stem == "cumulative_sse":
            caption = cumulative_caption()
        elif path.stem == "payout_slope":
            caption = payout_slope_caption()
        elif path.stem == "er_uncertainty":
            caption = er_caption(
                pd.read_csv(ER_DIRECTORY / "diagnostics.csv"),
                pd.read_csv(ER_DIRECTORY / "comparisons.csv"),
            )
        elif path.stem == "er_power":
            caption = power_caption(
                pd.read_csv(ER_DIRECTORY / "simulation_metrics.csv")
            )
        elif "sector" in path.parts:
            row = comparison[comparison.industry_id == 0].iloc[0]
            caption = f"Industry-neutral low-minus-high ER is {row.low_minus_high_ER:.3f}, with interval [{row.lower:.3f}, {row.upper:.3f}]. {interval_interpretation(row.lower, row.upper)}"
        elif path.stem in ["figure_3", "figure_3_author_summary"]:
            folder = path.parent.parent
            points = pd.read_csv(folder / "figure_data" / f"{path.stem}.csv")
            caption = f"ER ranges from {points.ER.min():.3f} to {points.ER.max():.3f} across the plotted samples. Payout and ER are compared descriptively; mixed time-series and portfolio points do not identify causation."
            if path.stem == "figure_3_author_summary":
                caption += " This is the supplied author-summary sensitivity, not independent numerical replication."
        elif path.stem == "figure_1":
            points = pd.read_csv(path.parent.parent / "figure_data/figure_1.csv")
            first, last = points.iloc[0], points.iloc[-1]
            caption = f"Trailing payout changes from {first.payout:.1%} in {int(first.year)} to {last.payout:.1%} in {int(last.year)}; trailing D/P changes from {first.dividend_price:.1%} to {last.dividend_price:.1%}. These endpoint comparisons describe the shift in payouts and valuation."
        elif "extension" in path.parts:
            metrics = pd.read_csv(OUT / "extension/metrics.csv")
            if path.stem == "validation":
                checks = pd.read_csv(OUT / "extension/validation.csv")
                caption = f"{int(checks.passed.sum())} of {len(checks)} aggregate-market forecast input/timing checks pass. This supports alignment of inputs, not the forecasting value of payout."
            else:
                caption = forecast_caption(metrics)
        else:
            counts = pd.read_csv(OUT / "validation/summary.csv")
            caption = f"{int(counts.within_tolerance.sum())} independently computed numeric cells meet the published-value tolerance; {int(counts.source_constants.sum())} supplied historical constants remain excluded. Passing the computed cells is not a complete-replication claim."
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
    validate_report_coverage(manifest)
    (REPORT / "report.tex").write_text("\n".join(parts))
    write_json(REPORT / "artifact_manifest.json", manifest)
    from .latex import compile_report

    compile_report(REPORT)


def notebook():
    """Execute a short tour of cleaned data, source checks and the agreed extension."""
    import nbformat
    from nbclient import NotebookClient

    PUBLIC.mkdir(parents=True, exist_ok=True)
    cells = [
        nbformat.v4.new_markdown_cell(
            "# Equity duration: a reproducible data tour\n\nThis notebook reads cleaned pipeline artifacts, explains their units and checks, and traces the agreed Sector ER Tracker analysis; supplementary forecasting results are in the report and tracker dashboard. It does not display individual licensed stock records."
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
    from tempfile import TemporaryDirectory

    from jupyter_client.kernelspec import KernelSpecManager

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
    for name, source in EXTRA_PUBLICATION.items():
        shutil.copy2(source, PUBLIC / name)

    write_json(
        PUBLIC / "manifest.json",
        {
            p.name: sha256(p)
            for p in sorted(PUBLIC.iterdir())
            if p.is_file() and p.name != "manifest.json"
        },
    )
