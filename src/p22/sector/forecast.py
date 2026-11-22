"""Sector PayoutForecast: out-of-sample return forecasts by stock classification.

This supplementary analysis asks whether the dividend-price ratio and the
payout ratio forecast next-year real returns, and whether that differs across
stock classifications (industries, payout groups within industries and
market-wide payout sorts). For every classification in the annual sector
portfolios, and at every target year, three nested models are refitted by OLS on
outcomes observed before that year (expanding window):

* Historical mean:     r[t+1] = a
* Dividend yield:      r[t+1] = a + b dp[t]
* Payout interaction:  r[t+1] = a + b dp[t] + c payout[t] + d dp[t] payout[t]

A pooled version fits the same models jointly on all within-industry payout
sleeves with one intercept per sleeve, so the cross-sectional payout variation
the paper relies on enters the slope estimates. Forecast accuracy is scored on
identical target years for all models of a classification. Intervals come from a
paired calendar-aware stationary bootstrap of annual losses; they condition on the
fitted forecasts and are descriptive, not a nested-model significance test.

An in-sample pooled regression reports the interaction coefficient d with
year-clustered standard errors. A negative interaction is a motivated hypothesis,
not a direct replication of the paper's decomposition. Settings live in
config/sector_forecast.json; the calendar-gap correction follows review.
"""

import json

import numpy as np
import pandas as pd

from ..common import ROOT, sha256, write_json
from .data import RESULTS, config as sector_config
from .estimate import stationary_indices

CONFIG = ROOT / "config/sector_forecast.json"
DIRECTORY = RESULTS / "forecast"
MODELS = {
    "Historical mean": ["const"],
    "Dividend yield": ["const", "dp"],
    "Payout interaction": ["const", "dp", "payout", "interaction"],
}
POOLED = "Pooled industry payout sleeves"
KEYS = ["industry_id", "industry_name", "portfolio"]
ARTIFACTS = [
    "features.csv",
    "forecasts.csv",
    "metrics.csv",
    "mechanism.csv",
    "validation.csv",
    "manifest.json",
    "figures/forecast_r2.png",
    "figures/forecast_r2.svg",
]


def load_config():
    cfg = json.loads(CONFIG.read_text())
    if cfg["bootstrap_method"] != "stationary_calendar":
        raise ValueError("Unsupported forecast bootstrap method")
    cfg["evaluation_end"] = sector_config()["annual_end_year"]
    return cfg


def features(annual):
    """One row per classification and origin year t, with the outcome in t+1.

    The payout ratio of year t is fixed at January formation from earlier
    accounting years, and dp is measured at the end of year t, so their nominal dates precede the target. Revised accounting and portfolio
    reconstruction prevent claiming real-time availability. Pairs never bridge missing years or broken segments.
    """
    rows = []
    for key, g in annual.groupby(KEYS, sort=True):
        g = g.sort_values("year")
        nxt = g.shift(-1)
        good = (nxt.year == g.year + 1) & (nxt.segment == g.segment)
        f = pd.DataFrame(
            {
                "industry_id": key[0],
                "industry_name": key[1],
                "portfolio": key[2],
                "origin_year": g.year,
                "target_year": nxt.year,
                "dp": g.dp,
                "payout": g.payout_ratio,
                "r_next": nxt.r,
            }
        )[good]
        rows.append(f)
    out = pd.concat(rows, ignore_index=True)
    out = out.replace([np.inf, -np.inf], np.nan).dropna()
    out[["origin_year", "target_year", "industry_id"]] = out[
        ["origin_year", "target_year", "industry_id"]
    ].astype(int)
    return out.reset_index(drop=True)


def design(frame, centers, columns, sleeves=None):
    """Regressors centered on training means; sleeve intercepts replace const."""
    x = pd.DataFrame(
        {
            "const": 1.0,
            "dp": frame.dp - centers.dp,
            "payout": frame.payout - centers.payout,
        },
        index=frame.index,
    )
    x["interaction"] = x.dp * x.payout
    x = x[columns]
    if sleeves is not None:
        labels = frame.industry_id.astype(str) + "|" + frame.portfolio
        dummies = pd.DataFrame(
            {s: (labels == s).astype(float) for s in sleeves}, index=frame.index
        )
        x = pd.concat([dummies, x.drop(columns="const")], axis=1)
    return x.to_numpy(float)


def fit_predict(train, test, columns, pooled):
    centers = train[["dp", "payout"]].mean()
    sleeves = None
    if pooled:
        sleeves = sorted(
            (train.industry_id.astype(str) + "|" + train.portfolio).unique()
        )
    x = design(train, centers, columns, sleeves)
    if np.linalg.matrix_rank(x) < x.shape[1]:
        raise ValueError("Rank-deficient training design")
    beta = np.linalg.lstsq(x, train.r_next.to_numpy(float), rcond=None)[0]
    return design(test, centers, columns, sleeves) @ beta


def forecast(data, cfg):
    """Expanding-window forecasts for each classification and the pooled sleeves."""
    first, last = cfg["evaluation_start"], cfg["evaluation_end"]
    minimum = cfg["minimum_training_pairs"]
    groups = [(key, g, False) for key, g in data.groupby(KEYS, sort=True)]
    pooled = data[(data.industry_id >= 1) & data.portfolio.isin(["Low", "High"])]
    groups.append(((-99, POOLED, "Pooled"), pooled, True))
    rows = []
    for key, g, is_pooled in groups:
        for year in range(first, last + 1):
            train = g[g.target_year < year]
            test = g[g.target_year == year]
            if is_pooled:
                # A sleeve needs its own training history to have an intercept.
                known = set(train.industry_id.astype(str) + "|" + train.portfolio)
                test = test[
                    (test.industry_id.astype(str) + "|" + test.portfolio).isin(known)
                ]
            if test.empty or train.target_year.nunique() < minimum:
                continue
            for model, columns in MODELS.items():
                prediction = fit_predict(train, test, columns, is_pooled)
                for (_, row), value in zip(test.iterrows(), prediction):
                    rows.append(
                        {
                            "scope_id": key[0],
                            "scope": key[1],
                            "scope_portfolio": key[2],
                            "industry_id": int(row.industry_id),
                            "portfolio": row.portfolio,
                            "model": model,
                            "origin_year": int(row.origin_year),
                            "target_year": year,
                            "train_end": int(train.target_year.max()),
                            "train_years": int(train.target_year.nunique()),
                            "actual": float(row.r_next),
                            "forecast": float(value),
                            "error": float(row.r_next - value),
                        }
                    )
    return pd.DataFrame(rows)


def bootstrap_indices(years, cfg):
    """Resample paired losses; observed gaps and the sample boundary restart blocks."""
    years = np.asarray(years, dtype=int)
    if not len(years) or np.any(np.diff(years) <= 0):
        raise ValueError("Bootstrap years must be nonempty, unique and increasing")
    if cfg["bootstrap_block_years"] < 1 or cfg["bootstrap_draws"] < 1:
        raise ValueError("Bootstrap block length and draw count must be positive")
    return stationary_indices(
        years,
        cfg["bootstrap_draws"],
        cfg["bootstrap_block_years"],
        np.random.default_rng(cfg["bootstrap_seed"]),
    )


def score(ledger, cfg):
    """R2_OOS on common target years; pooled losses are summed within each year."""
    level = cfg["interval_level"]
    rows = []
    for (sid, scope, sp), g in ledger.groupby(
        ["scope_id", "scope", "scope_portfolio"], sort=True
    ):
        loss = (
            g.assign(loss=g.error**2)
            .groupby(["target_year", "model"])
            .loss.sum()
            .unstack()
            .dropna()
        )
        if loss.empty:
            continue
        idx = bootstrap_indices(loss.index.to_numpy(), cfg)
        for model, benchmark in [
            ("Dividend yield", "Historical mean"),
            ("Payout interaction", "Historical mean"),
            ("Payout interaction", "Dividend yield"),
        ]:
            m, b = loss[model].to_numpy(), loss[benchmark].to_numpy()
            if b.sum() <= 0:
                raise ValueError("Benchmark has zero loss; R2_OOS undefined")
            draws = 1 - m[idx].sum(axis=1) / b[idx].sum(axis=1)
            lo, hi = np.quantile(draws, [(1 - level) / 2, (1 + level) / 2])
            rows.append(
                {
                    "scope_id": sid,
                    "scope": scope,
                    "portfolio": sp,
                    "model": model,
                    "benchmark": benchmark,
                    "first_target": int(loss.index.min()),
                    "last_target": int(loss.index.max()),
                    "n_years": len(loss),
                    "missing_target_years": ", ".join(
                        map(
                            str,
                            sorted(
                                set(
                                    range(
                                        int(loss.index.min()), int(loss.index.max()) + 1
                                    )
                                )
                                - set(loss.index)
                            ),
                        )
                    ),
                    "n_forecasts": int((g.model == model).sum()),
                    "rmse_pp": float(np.sqrt(m.sum() / (g.model == model).sum()) * 100),
                    "r2_oos": float(1 - m.sum() / b.sum()),
                    "lower": float(lo),
                    "upper": float(hi),
                }
            )
    return pd.DataFrame(rows)


def mechanism(data):
    """Full-sample pooled test of the hypothesized negative payout interaction."""
    import statsmodels.formula.api as smf

    pooled = data[(data.industry_id >= 1) & data.portfolio.isin(["Low", "High"])]
    pooled = pooled.assign(
        sleeve=pooled.industry_id.astype(str) + "|" + pooled.portfolio,
        dpc=pooled.dp - pooled.dp.mean(),
        payc=pooled.payout - pooled.payout.mean(),
    )
    fit = smf.ols("r_next ~ C(sleeve) + dpc * payc", pooled).fit(
        cov_type="cluster", cov_kwds={"groups": pooled.target_year}
    )
    rows = []
    for term, label in [
        ("dpc", "dp"),
        ("payc", "payout"),
        ("dpc:payc", "dp x payout"),
    ]:
        lo, hi = fit.conf_int().loc[term]
        rows.append(
            {
                "term": label,
                "coefficient": fit.params[term],
                "std_error": fit.bse[term],
                "lower": lo,
                "upper": hi,
                "p_value": fit.pvalues[term],
                "n_obs": int(fit.nobs),
                "n_years": int(pooled.target_year.nunique()),
                "first_target": int(pooled.target_year.min()),
                "last_target": int(pooled.target_year.max()),
                "hypothesized_sign": "negative" if label == "dp x payout" else "",
            }
        )
    return pd.DataFrame(rows)


def audit(data, ledger, cfg):
    """Blocking timing checks; future-data perturbation must not move past forecasts."""
    cutoff = cfg["perturbation_year"]
    shocked = data.copy()
    later = shocked.target_year >= cutoff
    shocked.loc[later, "r_next"] = shocked.loc[later, "r_next"] * 3 + 0.5
    shocked.loc[shocked.origin_year >= cutoff, ["dp", "payout"]] *= 1.37
    alternate = forecast(shocked, cfg)
    keys = ["scope", "industry_id", "portfolio", "model", "target_year"]
    before = ledger[ledger.target_year < cutoff].set_index(keys).forecast.sort_index()
    after = alternate[alternate.target_year < cutoff].set_index(keys).forecast
    gap = float((before - after.reindex(before.index)).abs().max())
    counts = ledger.groupby(["scope", "industry_id", "portfolio", "target_year"]).size()
    checks = [
        {
            "check": "Later data leave earlier forecasts unchanged",
            "passed": bool(gap < 1e-10),
            "detail": f"Shocked outcomes and predictors from {cutoff}; max change {gap:.1e}",
        },
        {
            "check": "Every training sample ends before its target year",
            "passed": bool((ledger.train_end < ledger.target_year).all()),
            "detail": f"{len(ledger):,} forecasts",
        },
        {
            "check": "Predictors are dated at the forecast origin",
            "passed": bool((ledger.origin_year == ledger.target_year - 1).all()),
            "detail": "dp at origin year-end; payout fixed at origin-year formation",
        },
        {
            "check": "All three models forecast the same portfolio-years",
            "passed": bool((counts == len(MODELS)).all()),
            "detail": f"{len(counts):,} portfolio-years",
        },
        {
            "check": "Feature rows are unique by classification and origin",
            "passed": not data.duplicated(KEYS + ["origin_year"]).any(),
            "detail": f"{len(data):,} rows",
        },
    ]
    frame = pd.DataFrame(checks)
    if not frame.passed.all():
        raise ValueError("Sector forecast audit failed:\n" + frame.to_string())
    return frame


def figure(metrics, directory):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from ..extension_report import save

    m = metrics[
        (metrics.model == "Payout interaction")
        & (metrics.benchmark == "Historical mean")
    ].copy()
    m["label"] = m.scope + ": " + m.portfolio
    m = m.sort_values(["scope_id", "scope", "portfolio"], ascending=[False, True, True])
    fig, ax = plt.subplots(figsize=(8, 0.28 * len(m) + 1.2))
    y = np.arange(len(m))
    ax.axvline(0, color="#404040", lw=0.8)
    ax.hlines(y, m.lower, m.upper, color="#929995", lw=2)
    ax.plot(m.r2_oos, y, "o", color="#1F6F5F")
    ax.set_yticks(y, m.label, fontsize=7)
    ax.set_xlabel("Out-of-sample R² of payout interaction vs historical mean")
    ax.invert_yaxis()
    ax.spines[["top", "right"]].set_visible(False)
    save(fig, directory, "forecast_r2")


def build():
    cfg = load_config()
    source = RESULTS / "annual.csv"
    data = features(pd.read_csv(source))
    ledger = forecast(data, cfg)
    metrics = score(ledger, cfg)
    checks = audit(data, ledger, cfg)
    test = mechanism(data)
    (DIRECTORY / "figures").mkdir(parents=True, exist_ok=True)
    for name, frame in [
        ("features", data),
        ("forecasts", ledger),
        ("metrics", metrics),
        ("mechanism", test),
        ("validation", checks),
    ]:
        frame.to_csv(DIRECTORY / f"{name}.csv", index=False)
    figure(metrics, DIRECTORY / "figures")
    write_json(
        DIRECTORY / "manifest.json",
        {
            "protocol": cfg,
            "models": MODELS,
            "source": {"name": source.name, "sha256": sha256(source)},
            "code_sha256": {
                str(p.relative_to(ROOT)): sha256(p)
                for p in [CONFIG, ROOT / "src/p22/sector/forecast.py"]
            },
            "limitations": [
                "Revised CRSP/Compustat data; pseudo-out-of-sample, not real-time vintages",
                "Conditional block-bootstrap intervals; models are not refitted per draw",
                "Overlapping classifications are not independent tests",
                "No trading strategy, transaction costs or alpha claim",
            ],
        },
    )
    headline = metrics[
        (metrics.model == "Payout interaction")
        & (metrics.benchmark == "Historical mean")
    ]
    print(headline[["scope", "portfolio", "n_years", "r2_oos", "lower", "upper"]])
    print(test.to_string(index=False))
