"""Forecast robustness for Sector PayoutForecast: tests, restrictions, economic value.

The baseline module scores out-of-sample R2 against the historical mean with
conditional bootstrap intervals. This module asks four standard follow-up
questions from the return-predictability literature, reusing the same features,
expanding windows and forecast ledger:

1. Clark-West (2007) MSPE-adjusted test. A nested model with a true predictor
   can have higher squared error than its benchmark because it estimates extra
   parameters. The adjusted loss differential corrects for that noise and is
   the usual one-sided test that the larger model forecasts better.
2. Campbell-Thompson (2008) restrictions. A dividend-yield slope with the wrong
   sign (an effective dp slope <= 0 at the forecast origin) falls back to the
   historical mean, and every forecast is floored at an ex-ante real bill
   rate, so the expected equity premium is never negative.
3. Economic value. A mean-variance investor with fixed risk aversion holds the
   portfolio and real bills, with the weight bounded as configured. The
   certainty-equivalent return gain over the historical-mean investor is in
   annual percentage points.
4. Evaluation start. Expanding-window forecasts do not depend on the first
   scored year, so one ledger is scored from each configured start year.

Real bills use Goyal annual data (baseline hash in config/update_sources.json;
a difference is reported, not fatal):
the ex-ante floor uses the year-end bill yield and inflation at the origin; the
realized bill return uses Rfree and inflation of the target year. Settings are
in config/sector_forecast_robustness.json.
"""

import json
import math

import numpy as np
import pandas as pd

from ..common import ROOT, sha256, write_json
from ..update_data import RAW_GOYAL, SOURCE
from .data import RESULTS
from .forecast import (
    DIRECTORY as FORECAST,
)
from .forecast import (
    KEYS,
    MODELS,
    POOLED,
    design,
    fit_predict,
    forecast,
    score,
)
from .forecast import (
    load_config as forecast_config,
)

CONFIG = ROOT / "config/sector_forecast_robustness.json"
DIRECTORY = RESULTS / "forecast_robustness"
PAIRS = [
    ("Dividend yield", "Historical mean"),
    ("Payout interaction", "Historical mean"),
    ("Payout interaction", "Dividend yield"),
]
ARTIFACTS = [
    "clark_west.csv",
    "restricted.csv",
    "economic_value.csv",
    "start_years.csv",
    "summary.csv",
    "manifest.json",
]


def load_config():
    cfg = json.loads(CONFIG.read_text())
    low, high = cfg["weight_bounds"]
    if not (cfg["risk_aversion"] > 0 and low <= high and 0 < cfg["test_level"] < 1):
        raise ValueError("Invalid forecast robustness settings")
    return cfg


def bills():
    """Annual real bill rates from the Goyal file, keyed by calendar year.

    A hash difference from the reviewed baseline is reported, not fatal, matching
    the pipeline's source policy; the manifest records the hash actually used.
    """
    digest = sha256(RAW_GOYAL)
    if digest != SOURCE["sha256"]:
        print(
            f"Source difference: {RAW_GOYAL.name} SHA-256 {digest} differs from "
            f"baseline {SOURCE['sha256']}; continuing with downloaded data."
        )
    raw = pd.read_excel(RAW_GOYAL, sheet_name=SOURCE["sheet"])
    out = pd.DataFrame(
        {
            "year": raw.yyyy.astype(int),
            # Known at year-end: bill yield and that year's inflation.
            "exante_log_real": np.log1p(raw.tbl) - np.log1p(raw.infl),
            # Realized over the year: bill return deflated by that year's inflation.
            "realized_real": (1 + raw.Rfree) / (1 + raw.infl) - 1,
        }
    )
    return out.dropna().set_index("year")


def normal_sf(z):
    return 0.5 * math.erfc(z / math.sqrt(2))


def benjamini_hochberg(p):
    """Step-up q-values for a family of p-values (NaN entries are skipped)."""
    p = np.asarray(p, float)
    q = np.full(len(p), np.nan)
    ok = np.flatnonzero(np.isfinite(p))
    if not len(ok):
        return q
    order = ok[np.argsort(p[ok])]
    ranked = p[order] * len(ok) / np.arange(1, len(ok) + 1)
    q[order] = np.minimum.accumulate(ranked[::-1])[::-1].clip(max=1)
    return q


def scopes(ledger):
    return ledger.groupby(["scope_id", "scope", "scope_portfolio"], sort=True)


def wide(g):
    """One row per forecast portfolio-year with each model's forecast."""
    w = g.pivot_table(
        index=["industry_id", "portfolio", "target_year"],
        columns="model",
        values="forecast",
    )
    actual = g.groupby(["industry_id", "portfolio", "target_year"]).actual.first()
    return w.join(actual).dropna().reset_index()


def clark_west(ledger, cfg):
    """One-sided MSPE-adjusted test; pooled differentials are summed by year."""
    rows = []
    for (sid, scope, sp), g in scopes(ledger):
        w = wide(g)
        for model, benchmark in PAIRS:
            eb = w.actual - w[benchmark]
            em = w.actual - w[model]
            f = eb**2 - (em**2 - (w[benchmark] - w[model]) ** 2)
            by_year = f.groupby(w.target_year).sum()
            n = len(by_year)
            sd = by_year.std(ddof=1) if n > 1 else np.nan
            stat = by_year.mean() / (sd / math.sqrt(n)) if sd and sd > 0 else np.nan
            rows.append(
                {
                    "scope_id": sid,
                    "scope": scope,
                    "portfolio": sp,
                    "model": model,
                    "benchmark": benchmark,
                    "n_years": n,
                    "mean_adjusted_differential": float(by_year.mean()),
                    "cw_statistic": float(stat),
                    "p_value": normal_sf(stat) if np.isfinite(stat) else np.nan,
                }
            )
    out = pd.DataFrame(rows)
    single = out.scope_id != -99
    out["q_value"] = np.nan
    for pair, idx in out[single].groupby(["model", "benchmark"]).groups.items():
        out.loc[idx, "q_value"] = benjamini_hochberg(out.loc[idx, "p_value"])
    out["rejects_at_level"] = out.p_value < cfg["test_level"]
    return out


def effective_slope(beta, columns, test, centers, pooled):
    """d forecast / d dp at the test point; sleeve dummies precede slopes when pooled."""
    names = [c for c in columns if c != "const"] if pooled else columns
    offset = beta.shape[0] - len(names)
    coef = dict(zip(names, beta[offset:]))
    slope = np.full(len(test), coef.get("dp", 0.0))
    if "interaction" in coef:
        slope = slope + coef["interaction"] * (test.payout - centers.payout).to_numpy()
    return slope


def restricted(data, cfg, rates):
    """Campbell-Thompson forecasts on the baseline windows and rows."""
    first, last = cfg["evaluation_start"], cfg["evaluation_end"]
    minimum = cfg["minimum_training_pairs"]
    groups = [(key, g, False) for key, g in data.groupby(KEYS, sort=True)]
    pooled = data[(data.industry_id >= 1) & data.portfolio.isin(["Low", "High"])]
    groups.append(((-99, POOLED, "Pooled"), pooled, True))
    rows = []
    for key, g, is_pooled in groups:
        for year in range(first, last + 1):
            train, test = g[g.target_year < year], g[g.target_year == year]
            sleeves = None
            if is_pooled:
                labels = train.industry_id.astype(str) + "|" + train.portfolio
                known = set(labels)
                test = test[
                    (test.industry_id.astype(str) + "|" + test.portfolio).isin(known)
                ]
                sleeves = sorted(known)
            if test.empty or train.target_year.nunique() < minimum:
                continue
            floor = rates.exante_log_real.reindex(test.origin_year).to_numpy()
            if np.isnan(floor).any():
                raise ValueError(f"Missing bill rate for origin year {year - 1}")
            mean = fit_predict(train, test, MODELS["Historical mean"], is_pooled)
            centers = train[["dp", "payout"]].mean()
            for model, columns in MODELS.items():
                if model == "Historical mean":
                    value = mean.copy()
                else:
                    x = design(train, centers, columns, sleeves)
                    beta = np.linalg.lstsq(x, train.r_next.to_numpy(float), rcond=None)[
                        0
                    ]
                    value = design(test, centers, columns, sleeves) @ beta
                    slope = effective_slope(beta, columns, test, centers, is_pooled)
                    value = np.where(slope > 0, value, mean)
                value = np.maximum(value, floor)
                for (_, row), v in zip(test.iterrows(), value):
                    rows.append(
                        {
                            "scope_id": key[0],
                            "scope": key[1],
                            "scope_portfolio": key[2],
                            "industry_id": int(row.industry_id),
                            "portfolio": row.portfolio,
                            "model": model,
                            "target_year": year,
                            "actual": float(row.r_next),
                            "forecast": float(v),
                            "error": float(row.r_next - v),
                        }
                    )
    return pd.DataFrame(rows)


def restricted_scores(ledger, constrained, cfg):
    """R2_OOS of restricted models against the unrestricted historical mean."""
    base = ledger[ledger.model == "Historical mean"][constrained.columns]
    mixed = pd.concat(
        [base, constrained[constrained.model != "Historical mean"]], ignore_index=True
    )
    out = score(mixed, cfg)
    return out[out.benchmark == "Historical mean"].assign(
        restriction="slope sign and ex-ante real-bill floor"
    )


def training_variances(data, ledger):
    """Per-portfolio variance of log and simple returns observed before each target."""
    out = []
    for (iid, port), g in data.groupby(["industry_id", "portfolio"]):
        g = g.sort_values("target_year")
        years = ledger[
            (ledger.industry_id == iid) & (ledger.portfolio == port)
        ].target_year.unique()
        for year in years:
            past = g[g.target_year < year].r_next
            out.append(
                {
                    "industry_id": iid,
                    "portfolio": port,
                    "target_year": int(year),
                    "var_log": past.var(ddof=1),
                    "var_simple": np.expm1(past).var(ddof=1),
                }
            )
    return pd.DataFrame(out)


def allocations(ledger, data, rates, cfg):
    """Mean-variance weights and realized portfolio returns for every forecast."""
    gamma = cfg["risk_aversion"]
    low, high = cfg["weight_bounds"]
    v = training_variances(data, ledger)
    a = ledger.merge(v, on=["industry_id", "portfolio", "target_year"], how="left")
    exante = np.expm1(rates.exante_log_real.reindex(a.origin_year).to_numpy())
    realized = rates.realized_real.reindex(a.target_year).to_numpy()
    if np.isnan(exante).any() or np.isnan(realized).any() or a.var_simple.isna().any():
        raise ValueError("Missing bill rate or training variance for an allocation")
    expected = np.expm1(a.forecast + a.var_log / 2)
    a["weight"] = np.clip((expected - exante) / (gamma * a.var_simple), low, high)
    a["portfolio_return"] = realized + a.weight * (np.expm1(a.actual) - realized)
    return a


def economic_value(ledger, data, rates, cfg):
    """Annualized certainty-equivalent gain (percentage points) over the mean investor."""
    gamma = cfg["risk_aversion"]
    a = allocations(ledger, data, rates, cfg)

    def cer(x):
        return float(x.mean() - gamma / 2 * x.var(ddof=1))

    rows = []
    for (sid, scope, sp), g in scopes(a):
        for (iid, port), h in g.groupby(["industry_id", "portfolio"]):
            r = h.pivot(index="target_year", columns="model", values="portfolio_return")
            r = r.dropna()
            for model in ["Dividend yield", "Payout interaction"]:
                rows.append(
                    {
                        "scope_id": sid,
                        "scope": scope,
                        "scope_portfolio": sp,
                        "industry_id": iid,
                        "portfolio": port,
                        "model": model,
                        "n_years": len(r),
                        "cer_mean_pp": 100 * cer(r["Historical mean"]),
                        "cer_model_pp": 100 * cer(r[model]),
                        "cer_gain_pp": 100
                        * (cer(r[model]) - cer(r["Historical mean"])),
                        "average_weight": float(h[h.model == model].weight.mean()),
                    }
                )
    return pd.DataFrame(rows)


def start_years(data, cfg, rcfg):
    """Score one expanding-window ledger from every configured first target year."""
    earliest = min(rcfg["start_years"])
    ledger = forecast(data, {**cfg, "evaluation_start": earliest})
    rows = []
    for start in rcfg["start_years"]:
        m = score(ledger[ledger.target_year >= start], cfg)
        m = m[m.benchmark == "Historical mean"]
        for model, g in m.groupby("model"):
            single = g[g.scope_id != -99]
            pooled = g[g.scope_id == -99].iloc[0]
            rows.append(
                {
                    "evaluation_start": start,
                    "model": model,
                    "benchmark": "Historical mean",
                    "classifications": len(single),
                    "positive_r2": int((single.r2_oos > 0).sum()),
                    "interval_above_zero": int((single.lower > 0).sum()),
                    "median_r2": float(single.r2_oos.median()),
                    "pooled_r2": float(pooled.r2_oos),
                    "pooled_lower": float(pooled.lower),
                    "pooled_upper": float(pooled.upper),
                    "pooled_first_target": int(pooled.first_target),
                    "pooled_last_target": int(pooled.last_target),
                }
            )
    return pd.DataFrame(rows), ledger


def summary(cw, rest, value, cfg):
    """Headline rows for the report: counts across classifications and pooled values."""
    rows = []
    for model, benchmark in PAIRS:
        c = cw[(cw.model == model) & (cw.benchmark == benchmark)]
        single, pooled = c[c.scope_id != -99], c[c.scope_id == -99].iloc[0]
        rows.append(
            {
                "analysis": "Clark-West test",
                "model": model,
                "benchmark": benchmark,
                "classifications": len(single),
                "favourable": int(single.rejects_at_level.sum()),
                "favourable_rule": "one-sided p below level",
                "strict": int((single.q_value < cfg["test_level"]).sum()),
                "strict_rule": "Benjamini-Hochberg q below level",
                "median": float(single.cw_statistic.median()),
                "pooled": float(pooled.cw_statistic),
                "pooled_detail": f"p = {pooled.p_value:.3f}",
            }
        )
    for model in ["Dividend yield", "Payout interaction"]:
        r = rest[rest.model == model]
        single, pooled = r[r.scope_id != -99], r[r.scope_id == -99].iloc[0]
        rows.append(
            {
                "analysis": "Restricted R2 (CT)",
                "model": model,
                "benchmark": "Historical mean",
                "classifications": len(single),
                "favourable": int((single.r2_oos > 0).sum()),
                "favourable_rule": "R2 above zero",
                "strict": int((single.lower > 0).sum()),
                "strict_rule": "bootstrap interval above zero",
                "median": float(single.r2_oos.median()),
                "pooled": float(pooled.r2_oos),
                "pooled_detail": f"[{pooled.lower:.3f}, {pooled.upper:.3f}]",
            }
        )
        v = value[value.model == model]
        single, pooled = v[v.scope_id != -99], v[v.scope_id == -99]
        rows.append(
            {
                "analysis": "CER gain (pp per year)",
                "model": model,
                "benchmark": "Historical mean",
                "classifications": len(single),
                "favourable": int((single.cer_gain_pp > 0).sum()),
                "favourable_rule": "gain above zero",
                "strict": np.nan,
                "strict_rule": "",
                "median": float(single.cer_gain_pp.median()),
                "pooled": float(pooled.cer_gain_pp.median()),
                "pooled_detail": f"{int((pooled.cer_gain_pp > 0).sum())}/{len(pooled)} sleeves > 0",
            }
        )
    return pd.DataFrame(rows)


def build():
    cfg, rcfg = forecast_config(), load_config()
    data = pd.read_csv(FORECAST / "features.csv")
    baseline = pd.read_csv(FORECAST / "forecasts.csv")
    rates = bills()
    starts, extended = start_years(data, cfg, rcfg)
    # The extended ledger must reproduce every baseline forecast exactly.
    keys = ["scope", "industry_id", "portfolio", "model", "target_year"]
    joined = baseline.merge(extended, on=keys, suffixes=("", "_ext"), how="left")
    gap = float((joined.forecast - joined.forecast_ext).abs().max())
    if not gap < 1e-10:
        raise ValueError(f"Extended ledger departs from the baseline ({gap:.1e})")
    cw = clark_west(baseline, rcfg)
    rest = restricted_scores(baseline, restricted(data, cfg, rates), cfg)
    value = economic_value(baseline, data, rates, rcfg)
    table = summary(cw, rest, value, rcfg)
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    for name, frame in [
        ("clark_west", cw),
        ("restricted", rest),
        ("economic_value", value),
        ("start_years", starts),
        ("summary", table),
    ]:
        frame.to_csv(DIRECTORY / f"{name}.csv", index=False)
    write_json(
        DIRECTORY / "manifest.json",
        {
            "protocol": rcfg,
            "baseline_protocol": cfg,
            "baseline_reproduced_max_gap": gap,
            "goyal_matches_baseline": sha256(RAW_GOYAL) == SOURCE["sha256"],
            "sources": {
                p.name: sha256(p)
                for p in [
                    FORECAST / "features.csv",
                    FORECAST / "forecasts.csv",
                    RAW_GOYAL,
                ]
            },
            "code_sha256": {
                str(p.relative_to(ROOT)): sha256(p)
                for p in [CONFIG, ROOT / "src/p22/sector/forecast_robustness.py"]
            },
            "limitations": [
                "Clark-West uses a normal approximation over annual target years; classifications overlap",
                "Benjamini-Hochberg q-values treat single classifications as one family per comparison",
                "CRSP returns use FRED CPI while bills use Goyal inflation",
                "The floor uses origin-year inflation; its December CPI is published in mid-January",
                "No transaction costs; the bounded weight is not a trading recommendation",
                "Revised data; pseudo-out-of-sample, not real-time vintages",
            ],
        },
    )
    print(table.to_string(index=False))
    print(starts.to_string(index=False))
