"""When did payout information help? Cumulative loss differences by year.

Out-of-sample R2 summarizes a whole evaluation window in one number. Following
Goyal and Welch (2008), this module tracks the same comparison year by year:

    gain_t = SSE_benchmark,t - SSE_model,t
    cumulative_gain_T = sum of gain_t over target years t <= T

where SSE sums squared next-year real log-return forecast errors across the
portfolios of one classification in target year t (one portfolio for a single
classification; every observed sleeve for the pooled model). A rising curve
means the model forecast better than its benchmark in those years; a falling
curve means it forecast worse. Dividing the cumulative gain by the cumulative
benchmark SSE gives the running OOS R2, whose final value is exactly the R2 in
the baseline metrics. The build fails if it is not, so the figure can never
drift from the reported scores.

Inputs are the existing forecast ledger and metrics; no data are re-fitted.
"""

import numpy as np
import pandas as pd

from ..common import ROOT, sha256, write_json
from .data import RESULTS
from .forecast import DIRECTORY as FORECAST
from .forecast import POOLED

DIRECTORY = RESULTS / "forecast_cumulative"
PAIRS = [
    ("Dividend yield", "Historical mean"),
    ("Payout interaction", "Historical mean"),
    ("Payout interaction", "Dividend yield"),
]
# Classifications drawn in the figure and summarized in the report; every
# classification is still written to the CSV outputs.
FEATURED = [
    (POOLED, "Pooled", "Pooled within-industry sleeves"),
    ("Paper-aligned market", "All", "Paper-aligned market, all payers"),
]
SCOPE = ["scope_id", "scope", "scope_portfolio"]
ARTIFACTS = [
    "cumulative.csv",
    "episodes.csv",
    "figures/cumulative_sse.png",
    "figures/cumulative_sse.svg",
    "manifest.json",
]
TOLERANCE = 1e-10


def yearly_losses(group):
    """Summed squared errors by target year and model on years every model scores.

    Mirrors forecast.score: losses are summed within each year and only years
    with a loss for every model are kept, so the common sample is identical.
    """
    loss = (
        group.assign(loss=group.error**2)
        .groupby(["target_year", "model"])
        .loss.sum()
        .unstack()
        .dropna()
    )
    counts = group.groupby(["target_year", "model"]).size().unstack()
    return loss, counts.reindex(loss.index)


def cumulative(ledger):
    """One row per classification, comparison and target year with running totals."""
    rows = []
    for (sid, scope, sp), group in ledger.groupby(SCOPE, sort=True):
        loss, counts = yearly_losses(group)
        if loss.empty:
            continue
        for model, benchmark in PAIRS:
            frame = pd.DataFrame(
                {
                    "scope_id": sid,
                    "scope": scope,
                    "scope_portfolio": sp,
                    "model": model,
                    "benchmark": benchmark,
                    "target_year": loss.index.astype(int),
                    "n_forecasts": counts[model].astype(int).to_numpy(),
                    "sse_benchmark": loss[benchmark].to_numpy(),
                    "sse_model": loss[model].to_numpy(),
                }
            )
            frame["gain"] = frame.sse_benchmark - frame.sse_model
            frame["cumulative_gain"] = frame.gain.cumsum()
            frame["cumulative_benchmark"] = frame.sse_benchmark.cumsum()
            frame["running_r2"] = frame.cumulative_gain / frame.cumulative_benchmark
            rows.append(frame)
    return pd.concat(rows, ignore_index=True)


def reconcile(curves, metrics):
    """Largest gap between the final running R2 and the baseline OOS R2."""
    final = curves.groupby(SCOPE + ["model", "benchmark"]).last().reset_index()
    joined = final.merge(
        metrics.rename(columns={"portfolio": "scope_portfolio"}),
        on=SCOPE + ["model", "benchmark"],
        how="outer",
        indicator=True,
    )
    if (joined._merge != "both").any():
        missing = joined[joined._merge != "both"][SCOPE + ["model", "benchmark"]]
        raise ValueError(f"Cumulative curves and metrics disagree on scope:\n{missing}")
    return float((joined.running_r2 - joined.r2_oos).abs().max())


def episodes(curves):
    """Where each curve peaks, bottoms out, and which single years matter most."""
    rows = []
    for keys, g in curves.groupby(SCOPE + ["model", "benchmark"], sort=True):
        g = g.reset_index(drop=True)
        best, worst = g.gain.idxmax(), g.gain.idxmin()
        peak, trough = g.cumulative_gain.idxmax(), g.cumulative_gain.idxmin()
        total = g.gain.abs().sum()
        rows.append(
            dict(
                zip(SCOPE + ["model", "benchmark"], keys),
                first_target=int(g.target_year.iloc[0]),
                last_target=int(g.target_year.iloc[-1]),
                n_years=len(g),
                positive_years=int((g.gain > 0).sum()),
                best_year=int(g.target_year[best]),
                best_gain=float(g.gain[best]),
                worst_year=int(g.target_year[worst]),
                worst_gain=float(g.gain[worst]),
                # Share of all absolute yearly differences from the single most
                # influential year: high values mean one episode drives the score.
                largest_year_share=float(
                    max(abs(g.gain[best]), abs(g.gain[worst])) / total
                )
                if total > 0
                else np.nan,
                peak_year=int(g.target_year[peak]),
                peak_cumulative=float(g.cumulative_gain[peak]),
                trough_year=int(g.target_year[trough]),
                trough_cumulative=float(g.cumulative_gain[trough]),
                final_cumulative=float(g.cumulative_gain.iloc[-1]),
                final_r2=float(g.running_r2.iloc[-1]),
            )
        )
    return pd.DataFrame(rows)


def featured(frame):
    """Rows for the classifications drawn in the figure, in display order."""
    parts = []
    for scope, sp, label in FEATURED:
        part = frame[(frame.scope == scope) & (frame.scope_portfolio == sp)]
        if part.empty:
            raise ValueError(f"Featured classification {scope}: {sp} has no rows")
        parts.append(part.assign(panel=label))
    return pd.concat(parts, ignore_index=True)


def figure(curves, directory):
    """Two panels of cumulative gains, one line per nested comparison."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from ..extension_report import save

    styles = {
        PAIRS[0]: dict(color="#929995", ls="--"),
        PAIRS[1]: dict(color="#1F6F5F", ls="-"),
        PAIRS[2]: dict(color="#B5562B", ls=":"),
    }
    data = featured(curves)
    fig, axes = plt.subplots(1, len(FEATURED), figsize=(10, 3.8), sharex=True)
    for ax, (_, _, label) in zip(np.atleast_1d(axes), FEATURED):
        panel = data[data.panel == label]
        for (model, benchmark), style in styles.items():
            line = panel[(panel.model == model) & (panel.benchmark == benchmark)]
            ax.plot(
                line.target_year,
                line.cumulative_gain,
                lw=1.6,
                label=f"{model} vs {benchmark.lower()}",
                **style,
            )
        ax.axhline(0, color="#404040", lw=0.8)
        ax.set_title(label, fontsize=10)
        ax.set_xlabel("Target year")
        ax.spines[["top", "right"]].set_visible(False)
    first = np.atleast_1d(axes)[0]
    first.set_ylabel("Cumulative SSE gain over benchmark")
    handles, labels = first.get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=3, fontsize=8, frameon=False)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    save(fig, directory, "cumulative_sse")


def build():
    """Write curves, episode summaries, the figure and a manifest."""
    ledger = pd.read_csv(FORECAST / "forecasts.csv")
    metrics = pd.read_csv(FORECAST / "metrics.csv")
    curves = cumulative(ledger)
    gap = reconcile(curves, metrics)
    if gap > TOLERANCE:
        raise ValueError(
            f"Final running R2 differs from baseline metrics by {gap:.3g}; "
            "cumulative curves must reproduce the reported scores"
        )
    table = episodes(curves)
    (DIRECTORY / "figures").mkdir(parents=True, exist_ok=True)
    curves.to_csv(DIRECTORY / "cumulative.csv", index=False)
    table.to_csv(DIRECTORY / "episodes.csv", index=False)
    figure(curves, DIRECTORY / "figures")
    write_json(
        DIRECTORY / "manifest.json",
        {
            "definition": "gain_t = SSE_benchmark,t - SSE_model,t on common target years; running R2 = cumulative gain / cumulative benchmark SSE",
            "reference": "Goyal and Welch (2008), Review of Financial Studies 21(4)",
            "featured": [list(f) for f in FEATURED],
            "metrics_reproduced_max_gap": gap,
            "sources": {
                p.name: sha256(p)
                for p in [FORECAST / "forecasts.csv", FORECAST / "metrics.csv"]
            },
            "code_sha256": {
                "src/p22/sector/forecast_cumulative.py": sha256(
                    ROOT / "src/p22/sector/forecast_cumulative.py"
                )
            },
            "limitations": [
                "Pooled yearly losses sum across observed sleeves, so years with more sleeves weigh more",
                "Curves are descriptive; they carry no confidence band",
                "Revised data; pseudo-out-of-sample, not real-time vintages",
            ],
        },
    )
    print(featured(table).to_string(index=False))
