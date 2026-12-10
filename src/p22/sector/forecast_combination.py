"""Combination forecasts for Sector PayoutForecast: does pooling the models help?

Individual predictive regressions are unstable: a slope that helps in one
decade hurts in the next, which is what the cumulative-loss curves show.
Rapach, Strauss and Zhou (2010) find that combining forecasts reduces this
instability and often beats the historical mean when single predictors do not.
This module applies their two standard combinations to the existing ledger:

1. Mean combination: the equal-weighted average of the component forecasts.
2. DMSPE combination (Stock and Watson 2004): weight_i,t is proportional to
   1 / sum over past target years s < t of discount**(t - 1 - s) * SSE_i,s,
   so models that forecast well recently receive more weight. Weights are
   equal until `minimum_history` past target years have been scored. Only
   target years before t enter, so the outcome for s is known at the forecast
   origin t - 1.

Weights are computed per classification from losses summed across its
portfolios in each year (one portfolio, or every observed sleeve in the pooled
model), matching how the baseline scores are pooled. Each combination is
scored against the historical mean on common target years with the same
calendar-aware stationary bootstrap as the baseline.
"""

import json

import numpy as np
import pandas as pd

from ..common import ROOT, sha256, write_json
from .data import RESULTS
from .forecast import DIRECTORY as FORECAST
from .forecast import bootstrap_indices
from .forecast import load_config as forecast_config

CONFIG = ROOT / "config/sector_forecast_combination.json"
DIRECTORY = RESULTS / "forecast_combination"
BENCHMARK = "Historical mean"
COMBINATIONS = ["Mean combination", "DMSPE combination"]
SCOPE = ["scope_id", "scope", "scope_portfolio"]
SERIES = ["industry_id", "portfolio"]
ARTIFACTS = ["forecasts.csv", "weights.csv", "metrics.csv", "manifest.json"]


def load_config():
    """Combination settings; the discount must lie in (0, 1]."""
    cfg = json.loads(CONFIG.read_text())
    if not 0 < cfg["discount"] <= 1:
        raise ValueError("DMSPE discount must lie in (0, 1]")
    if cfg["minimum_history"] < 1 or len(cfg["components"]) < 2:
        raise ValueError("Need at least two components and one year of history")
    return cfg


def dmspe_weights(losses, discount, minimum_history):
    """Weights by target year from yearly component losses (rows: years).

    The row for year t uses only rows for earlier years, so a later loss can
    never change an earlier weight.
    """
    years = losses.index.to_numpy()
    out = []
    for i, year in enumerate(years):
        past = losses.iloc[:i]
        if len(past) < minimum_history:
            weights = np.full(losses.shape[1], 1 / losses.shape[1])
        else:
            power = year - 1 - past.index.to_numpy()
            discounted = (discount ** power[:, None] * past.to_numpy()).sum(axis=0)
            inverse = 1 / discounted
            weights = inverse / inverse.sum()
        out.append(weights)
    return pd.DataFrame(out, index=losses.index, columns=losses.columns)


def combine(ledger, cfg):
    """Combination forecast rows and the DMSPE weights used for each classification."""
    components = cfg["components"]
    rows, weights = [], []
    for (sid, scope, sp), group in ledger.groupby(SCOPE, sort=True):
        wide = group.pivot_table(
            index=["target_year", *SERIES], columns="model", values="forecast"
        )
        actual = group.groupby(["target_year", *SERIES]).actual.first()
        wide = wide.dropna(subset=components)
        if wide.empty:
            continue
        losses = (
            group[group.model.isin(components)]
            .assign(loss=lambda g: g.error**2)
            .groupby(["target_year", "model"])
            .loss.sum()
            .unstack()[components]
            .dropna()
        )
        w = dmspe_weights(losses, cfg["discount"], cfg["minimum_history"])
        weights.append(
            w.reset_index().assign(scope_id=sid, scope=scope, scope_portfolio=sp)
        )
        per_row = w.reindex(wide.index.get_level_values("target_year")).to_numpy()
        values = {
            "Mean combination": wide[components].mean(axis=1).to_numpy(),
            "DMSPE combination": (wide[components].to_numpy() * per_row).sum(axis=1),
        }
        for model, forecast in values.items():
            frame = wide.index.to_frame(index=False).assign(
                scope_id=sid,
                scope=scope,
                scope_portfolio=sp,
                model=model,
                forecast=forecast,
                actual=actual.reindex(wide.index).to_numpy(),
            )
            rows.append(frame)
    combined = pd.concat(rows, ignore_index=True)
    combined["error"] = combined.actual - combined.forecast
    return combined, pd.concat(weights, ignore_index=True)


def score_against_mean(ledger, combined, cfg):
    """OOS R2 of each combination and each component against the historical mean."""
    level = cfg["interval_level"]
    everything = pd.concat(
        [ledger[ledger.model.isin([BENCHMARK, *cfg["components"]])], combined],
        ignore_index=True,
    )
    models = [*cfg["components"], *COMBINATIONS]
    rows = []
    for (sid, scope, sp), g in everything.groupby(SCOPE, sort=True):
        loss = (
            g.assign(loss=g.error**2)
            .groupby(["target_year", "model"])
            .loss.sum()
            .unstack()
            .reindex(columns=[BENCHMARK, *models])
            .dropna()
        )
        if loss.empty:
            continue
        idx = bootstrap_indices(loss.index.to_numpy(), cfg)
        b = loss[BENCHMARK].to_numpy()
        for model in models:
            m = loss[model].to_numpy()
            draws = 1 - m[idx].sum(axis=1) / b[idx].sum(axis=1)
            lo, hi = np.quantile(draws, [(1 - level) / 2, (1 + level) / 2])
            rows.append(
                dict(
                    scope_id=sid,
                    scope=scope,
                    portfolio=sp,
                    model=model,
                    benchmark=BENCHMARK,
                    combination=model in COMBINATIONS,
                    first_target=int(loss.index.min()),
                    last_target=int(loss.index.max()),
                    n_years=len(loss),
                    r2_oos=float(1 - m.sum() / b.sum()),
                    lower=float(lo),
                    upper=float(hi),
                )
            )
    return pd.DataFrame(rows)


def build():
    """Combine, score and write outputs; components must reproduce baseline R2."""
    fcfg, cfg = forecast_config(), load_config()
    ledger = pd.read_csv(FORECAST / "forecasts.csv")
    baseline = pd.read_csv(FORECAST / "metrics.csv")
    combined, weights = combine(ledger, cfg)
    metrics = score_against_mean(ledger, combined, {**fcfg, **cfg})
    check = metrics[~metrics.combination].merge(
        baseline[baseline.benchmark == BENCHMARK],
        on=["scope_id", "scope", "portfolio", "model", "benchmark"],
        suffixes=("", "_baseline"),
    )
    gap = float((check.r2_oos - check.r2_oos_baseline).abs().max())
    if len(check) != (~metrics.combination).sum() or gap > 1e-10:
        raise ValueError(
            "Component R2 must reproduce the baseline metrics on common years"
        )
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    combined.to_csv(DIRECTORY / "forecasts.csv", index=False)
    weights.to_csv(DIRECTORY / "weights.csv", index=False)
    metrics.to_csv(DIRECTORY / "metrics.csv", index=False)
    write_json(
        DIRECTORY / "manifest.json",
        {
            "protocol": cfg,
            "interval_protocol": {
                k: fcfg[k]
                for k in [
                    "bootstrap_block_years",
                    "bootstrap_draws",
                    "bootstrap_seed",
                    "interval_level",
                ]
            },
            "components_reproduce_baseline_max_gap": gap,
            "references": [
                "Stock and Watson (2004), Journal of Forecasting 23(6)",
                "Rapach, Strauss and Zhou (2010), Review of Financial Studies 23(2)",
            ],
            "sources": {
                p.name: sha256(p)
                for p in [FORECAST / "forecasts.csv", FORECAST / "metrics.csv"]
            },
            "code_sha256": {
                str(p.relative_to(ROOT)): sha256(p)
                for p in [CONFIG, ROOT / "src/p22/sector/forecast_combination.py"]
            },
            "limitations": [
                "Only two nested components, so diversification is limited",
                "Combinations are scored on years where both components forecast",
                "Revised data; pseudo-out-of-sample, not real-time vintages",
            ],
        },
    )
    print(metrics[metrics.scope_id < 0].to_string(index=False))
