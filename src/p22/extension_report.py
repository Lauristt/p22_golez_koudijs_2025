"""Generate a portable, self-contained research review page and vector figures."""

from html import escape

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

COLORS = ["#929995", "#404040", "#1F6F5F"]
STYLES = [":", "--", "-"]
CSS = """
:root{color-scheme:light}*{box-sizing:border-box}body{margin:0;background:#fff;color:#171717;font:16px/1.65 Arial,Helvetica,sans-serif}header,main,footer{max-width:1120px;margin:auto;padding:28px 32px}header{border-bottom:1px solid #d8d8d4}nav{display:flex;gap:24px;flex-wrap:wrap}a{color:#1f6f5f;text-underline-offset:4px}h1{font-size:clamp(32px,5vw,56px);line-height:1.12;letter-spacing:-1.5px;margin:30px 0 18px}h2{font-size:27px;letter-spacing:-.5px;margin-top:56px}h3{font-size:19px}.eyebrow{font-size:12px;letter-spacing:2px;text-transform:uppercase;color:#5e6462}.lead{font-size:20px;max-width:850px}.note,figcaption{font-size:14px;color:#5e6462}figure{margin:28px 0;overflow-x:auto}img{width:100%;min-width:680px;height:auto}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:14px}th,td{padding:12px 14px;text-align:right;border-bottom:1px solid #e4e7e5}th{border-top:1px solid #929995;border-bottom:1px solid #929995}td:first-child,th:first-child{text-align:left}code{background:#f5f5f2;padding:3px 6px}pre{overflow:auto;background:#f5f5f2;padding:18px}details{border-bottom:1px solid #d8d8d4;padding:16px 0}summary{cursor:pointer;font-weight:bold}input{font:inherit;padding:10px;border:1px solid #929995;max-width:100%}footer{border-top:1px solid #d8d8d4;margin-top:56px}@media(max-width:600px){header,main,footer{padding:22px 18px}th,td{padding:9px}h2{margin-top:36px}}
"""


def page(title, body, nav):
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{escape(title)}</title>
<style>{CSS}</style></head><body><header><nav>{nav}</nav></header><main>{body}</main>
<footer>Golez &amp; Koudijs (2025) · P22 replication and PayoutForecast · Local research review</footer></body></html>"""


def table(frame):
    return (
        '<div class="scroll">'
        + frame.to_html(
            index=False, border=0, float_format=lambda x: f"{x:,.3f}", na_rep="—"
        )
        + "</div>"
    )


def save(fig, directory, name):
    for suffix in ["png", "svg"]:
        fig.savefig(
            directory / f"{name}.{suffix}",
            dpi=180,
            bbox_inches="tight",
            facecolor="white",
            metadata={"Date": None} if suffix == "svg" else None,
        )
    plt.close(fig)


def render(directory, raw, ledger, metrics, comparisons, checks, cfg):
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 11,
            "svg.hashsalt": "p22-extension",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.edgecolor": "#929995",
            "axes.labelcolor": "#404040",
        }
    )
    actual = ledger.drop_duplicates("target_year").set_index("target_year").actual
    fig, ax = plt.subplots(figsize=(10, 4.5), layout="constrained")
    ax.plot(
        actual.index,
        actual * 100,
        color="#b6b6b0",
        linewidth=1.2,
        label="Realized return",
    )
    for (model, group), color, style in zip(
        ledger.groupby("model", sort=False), COLORS, STYLES
    ):
        ax.plot(
            group.target_year,
            group.forecast * 100,
            color=color,
            linestyle=style,
            linewidth=1.6,
            label=model,
        )
    ax.axhline(0, color="#e4e7e5", linewidth=0.8)
    ax.set(xlabel="Target year", ylabel="Real log return (%)")
    ax.legend(frameon=False, ncol=2, loc="upper left", fontsize=10)
    save(fig, directory, "forecasts")

    fig, ax = plt.subplots(figsize=(10, 4.2), layout="constrained")
    focal = comparisons[comparisons.model == "Payout interaction"]
    ys = np.arange(len(focal))
    ax.hlines(ys, focal.lower, focal.upper, color="#1f6f5f", linewidth=2)
    ax.scatter(focal.mse_gain_log_pp_squared, ys, color="#1f6f5f", s=40, zorder=3)
    ax.axvline(0, color="#929995", linestyle="--", linewidth=1)
    ax.set_yticks(ys, [f"Against {b.lower()}" for b in focal.benchmark])
    ax.set(
        xlabel="Mean squared-error reduction (log percentage points squared)",
        ylim=(-0.7, len(focal) - 0.3),
    )
    save(fig, directory, "loss")

    fig, ax = plt.subplots(figsize=(10, 4.2), layout="constrained")
    ratio = (
        raw.D_nom_WG.rolling(cfg["payout_window"]).sum()
        / raw.E_nom_WG.rolling(cfg["payout_window"]).sum()
    )
    ax.plot(
        raw.Year,
        ratio * 100,
        color="#929995",
        linestyle="--",
        label="Window ending this year",
    )
    ax.plot(
        raw.Year,
        ratio.shift(cfg["payout_lag"]) * 100,
        color="#1f6f5f",
        label="Lagged forecast input",
    )
    ax.set(
        xlabel="Forecast origin year",
        ylabel="Trailing payout (%)",
        xlim=(cfg["train_start"] - 1, cfg["evaluation_end"] - 1),
    )
    ax.legend(frameon=False, fontsize=10)
    save(fig, directory, "validation")

    first, last = cfg["evaluation_start"], cfg["evaluation_end"]
    row = metrics.set_index("model").loc["Payout interaction"]
    direction = "improves" if row.r2_vs_yield > 0 else "does not improve"
    display = metrics.rename(
        columns={
            "model": "Model",
            "n": "Years",
            "rmse_log_pp": "RMSE (log pp)",
            "mae_log_pp": "MAE (log pp)",
            "r2_vs_mean": "OOS R² vs mean",
            "r2_vs_yield": "OOS R² vs yield",
        }
    )
    losses = comparisons.rename(
        columns={
            "model": "Model",
            "benchmark": "Benchmark",
            "mse_gain_log_pp_squared": "MSE reduction (log pp²)",
            "lower": f"{cfg['interval_level']:.0%} lower",
            "upper": f"{cfg['interval_level']:.0%} upper",
        }
    )
    forecasts = ledger.copy()
    for col in ["actual", "forecast", "error"]:
        forecasts[col] *= 100
    forecasts = forecasts.rename(
        columns={
            "actual": "Actual (log %)",
            "forecast": "Forecast (log %)",
            "error": "Error (log pp)",
        }
    )
    downloads = " · ".join(
        f'<a href="{name}.csv">{name.replace("_", " ")}</a>'
        for name in [
            "forecasts",
            "coefficients",
            "features",
            "metrics",
            "loss_comparisons",
            "validation",
        ]
    )
    body = f"""<p class="eyebrow">Extension / Annual forecasting audit</p><h1>Does payout information improve forecasts?</h1>
<p class="lead">The payout-interaction model {direction} on dividend yield over {first}–{last}: its out-of-sample R² against yield is {row.r2_vs_yield:.3f}.</p>
<p>This is a historical forecasting comparison, not an investment recommendation. The paper motivates the hypothesis; it does not guarantee forecasting gains.</p>
<nav><a href="#results">Results</a><a href="#method">Method</a><a href="#validation">Validation</a><a href="#ledger">Forecast ledger</a><a href="#downloads">Downloads</a></nav>
<h2 id="results">Forecast accuracy</h2><p class="note">Charts and tables scroll horizontally on narrow screens.</p><p>Lower RMSE and MAE are better. Positive out-of-sample R² means lower squared error than the named benchmark. R² is reported as a proportion.</p>{table(display)}
<figure><img src="forecasts.svg" alt="Realized annual returns and the three expanding-window forecasts"><figcaption>Each forecast uses a new fit at its own origin. Returns are real log returns, not simple percentage returns.</figcaption></figure>
<h3>How uncertain is the difference?</h3>{table(losses)}
<figure><img src="loss.svg" alt="Payout model mean squared-error gains and bootstrap intervals against both benchmarks"><figcaption>Dots are average loss reductions; bars are {cfg["interval_level"]:.0%} percentile intervals from {cfg["bootstrap_draws"]:,} paired circular moving-block resamples of {cfg["bootstrap_block_years"]} consecutive years (seed {cfg["bootstrap_seed"]}). Intervals crossing zero do not establish a clear gain. Models are not refitted inside resamples; intervals condition on the fitted forecast sequence and are not a formal nested-model test.</figcaption></figure>
<h2 id="method">A forecast made with earlier outcomes</h2>
<p>Initial training uses {cfg["train_start"]}–{first - 1} returns. At each year-end t we estimate OLS on outcomes through t, predict t+1, then expand the training window. All three models share the same {last - first + 1} evaluation years.</p>
<ul><li><strong>Historical mean:</strong> average return in the current training sample.</li><li><strong>Dividend yield:</strong> intercept plus log(D/P) at the forecast origin.</li><li><strong>Payout interaction:</strong> yield, lagged payout and their product, plus an intercept. Predictors are centered using that origin’s training sample only.</li></ul>
<p>Payout divides summed dividends by summed earnings across {cfg["payout_window"]} years ending {cfg["payout_lag"]} year before the origin. The target is log((next-year real price + next-year real dividends) / current real price). Forecasts are not clipped.</p>
<details><summary>Interpretation and limitations</summary><p>The authors’ series contains revised historical data, not historical vintages. This is pseudo-out-of-sample evaluation. The 2021–2022 years were previously explored in a separate fixed-coefficient experiment. This implementation retains the agreed design, but the evaluation must not be described as entirely unseen. With a small annual sample, uncertainty is substantial. No portfolio allocation, transaction costs or trading profitability are tested.</p><p>The three supplied Table 4 smoothing constants are excluded from this extension. Instructor approval is not established by this implementation.</p></details>
<h2 id="validation">Inputs and timing checks</h2>{table(checks)}
<figure><img src="validation.svg" alt="Comparison of unlagged trailing payout and lagged forecasting payout"><figcaption>The forecast input shifts the trailing payout series by {cfg["payout_lag"]} year. The automated perturbation check changes future observations and confirms earlier forecasts remain unchanged; the table above records the result.</figcaption></figure>
<h2 id="ledger">Inspect every forecast</h2><label for="filter">Filter by year or model</label><p><input id="filter" type="search" placeholder="For example: 2008 or Payout" aria-controls="ledger-table"></p>
<div id="ledger-table">{table(forecasts)}</div><p id="count" aria-live="polite"></p>
<h2 id="downloads">Reproduce and inspect</h2><p>{downloads} · <a href="manifest.json">Source and code hashes</a></p>
<pre>uv sync --frozen\nuv run doit site\nuv run python src/serve_review.py</pre>
<p>Source: authors’ U.S. annual dataset, <a href="https://doi.org/10.17632/fp6fryn7h3.1">Mendeley version 1</a>. Dates and bootstrap settings live in <code>config/extension.json</code>. No credentials are needed for this build.</p>
<script>const box=document.querySelector('#filter');const rows=[...document.querySelectorAll('#ledger-table tbody tr')];function filter(){{let n=0;rows.forEach(r=>{{r.hidden=!r.textContent.toLowerCase().includes(box.value.toLowerCase());if(!r.hidden)n++;}});document.querySelector('#count').textContent=n+' forecast rows shown';}}box.addEventListener('input',filter);filter();</script>"""
    (directory / "index.html").write_text(
        page(
            "PayoutForecast audit",
            body,
            '<a href="../../index.html">Project review</a><a href="../index.html">Replication exhibits</a>',
        ),
        encoding="utf-8",
    )
