"""Expanding-window PayoutForecast audit; all dates refer to target years."""

import json

import numpy as np
import pandas as pd

from .common import CLEAN, OUT, RAW, ROOT, sha256, write_json
from .extension_inputs import assert_valid, build_features

MODELS = {
    "Historical mean": ["intercept"],
    "Dividend yield": ["intercept", "dp_log"],
    "Payout interaction": ["intercept", "dp_log", "payout", "interaction"],
}
CONFIG = ROOT / "config/extension.json"
DIRECTORY = OUT / "extension"
ARTIFACTS = [
    "features.csv",
    "forecasts.csv",
    "coefficients.csv",
    "metrics.csv",
    "loss_comparisons.csv",
    "validation.csv",
    "manifest.json",
    "forecasts.png",
    "forecasts.svg",
    "loss.png",
    "loss.svg",
    "validation.png",
    "validation.svg",
    "index.html",
]


def load_config():
    return json.loads(CONFIG.read_text())


def design(frame, centers, columns):
    x = frame[["dp_log", "payout"]] - centers
    x["interaction"] = x.dp_log * x.payout
    x.insert(0, "intercept", 1.0)
    return x[columns].to_numpy(float)


def forecast(features, cfg):
    """Refit OLS using outcomes available at each origin; no forecast clipping."""
    start, first, last = (
        cfg[k] for k in ["train_start", "evaluation_start", "evaluation_end"]
    )
    if not start < first <= last:
        raise ValueError("Require train_start < evaluation_start <= evaluation_end")
    sample = features[features.target_year.between(start, last)].copy()
    if (
        sample.target_year.tolist() != list(range(start, last + 1))
        or not np.isfinite(sample[["dp_log", "payout", "ret_next"]]).all().all()
    ):
        raise ValueError("Forecast sample has missing years or nonfinite inputs")
    forecasts, coefficients = [], []
    for year in range(first, last + 1):
        train = sample[sample.target_year < year]
        test = sample[sample.target_year == year]
        centers = train[["dp_log", "payout"]].mean()
        row = test.iloc[0]
        for model, columns in MODELS.items():
            x = design(train, centers, columns)
            if len(train) <= len(columns) or np.linalg.matrix_rank(x) < len(columns):
                raise ValueError(
                    f"Insufficient or rank-deficient training design: {model}, {year}"
                )
            beta = np.linalg.lstsq(x, train.ret_next.to_numpy(), rcond=None)[0]
            prediction = float((design(test, centers, columns) @ beta)[0])
            forecasts.append(
                {
                    "model": model,
                    "origin_year": int(row.origin_year),
                    "target_year": year,
                    "train_start": start,
                    "train_end": year - 1,
                    "train_n": len(train),
                    "actual": float(row.ret_next),
                    "forecast": prediction,
                    "error": float(row.ret_next - prediction),
                    "payout_first_year": int(row.payout_first_year),
                    "payout_last_year": int(row.payout_last_year),
                }
            )
            for term, value in zip(columns, beta):
                coefficients.append(
                    {
                        "model": model,
                        "target_year": year,
                        "term": term,
                        "coefficient": float(value),
                        "dp_center": float(centers.dp_log),
                        "payout_center": float(centers.payout),
                    }
                )
    return pd.DataFrame(forecasts), pd.DataFrame(coefficients)


def evaluate(ledger, cfg):
    """Paired circular moving-block percentile intervals on realized losses.

    Resample the same year indices for every model. Intervals condition on the
    fitted forecast sequence: models are not re-estimated in bootstrap samples.
    These are descriptive intervals, not a nested-model significance test.
    """
    errors = ledger.pivot(index="target_year", columns="model", values="error")
    losses = errors**2
    n = len(losses)
    block, draws = cfg["bootstrap_block_years"], cfg["bootstrap_draws"]
    level = cfg["interval_level"]
    if not 1 <= block <= n or draws < 1 or not 0 < level < 1:
        raise ValueError("Invalid bootstrap settings")
    rng = np.random.default_rng(cfg["bootstrap_seed"])
    starts = rng.integers(0, n, size=(draws, int(np.ceil(n / block))))
    indices = ((starts[:, :, None] + np.arange(block)) % n).reshape(draws, -1)[:, :n]
    metrics, comparisons = [], []
    for model in MODELS:
        mse = float(losses[model].mean())
        record = {
            "model": model,
            "n": n,
            "rmse_log_pp": np.sqrt(mse) * 100,
            "mae_log_pp": float(errors[model].abs().mean()) * 100,
        }
        for benchmark, key in [
            ("Historical mean", "mean"),
            ("Dividend yield", "yield"),
        ]:
            denominator = float(losses[benchmark].mean())
            if denominator <= 0:
                raise ValueError(
                    "Benchmark has zero forecast error; relative R2 is undefined"
                )
            record[f"r2_vs_{key}"] = 1 - mse / denominator
            if model != benchmark:
                # Positive differences mean model improves on benchmark.
                delta = (losses[benchmark] - losses[model]).to_numpy() * 10000
                boot = delta[indices].mean(axis=1)
                lo, hi = np.quantile(boot, [(1 - level) / 2, (1 + level) / 2])
                comparisons.append(
                    {
                        "model": model,
                        "benchmark": benchmark,
                        "mse_gain_log_pp_squared": float(delta.mean()),
                        "lower": float(lo),
                        "upper": float(hi),
                    }
                )
        metrics.append(record)
    return pd.DataFrame(metrics), pd.DataFrame(comparisons)


def audit(raw, features, ledger, cfg):
    checks = assert_valid(raw)
    cutoff = cfg["evaluation_start"] - 1
    shocked = raw.copy()
    future = shocked.Year > cutoff
    for col in ["P_nom", "P_real", "D_nom", "D_real", "D_nom_WG", "E_nom_WG"]:
        shocked.loc[future, col] *= 1.37
    changed = build_features(shocked, cfg["payout_window"], cfg["payout_lag"])
    alternate, _ = forecast(changed, cfg)
    original = ledger[ledger.origin_year <= cutoff].forecast.to_numpy()
    new = alternate[alternate.origin_year <= cutoff].forecast.to_numpy()
    gap = float(np.max(abs(original - new)))
    checks += [
        {
            "check": "Future data leave earlier forecasts unchanged",
            "passed": gap < 1e-12,
            "blocking": True,
            "detail": f"After {cutoff}; maximum forecast change {gap:.2e}",
        },
        {
            "check": "All training cutoffs precede target years",
            "passed": bool((ledger.train_end < ledger.target_year).all()),
            "blocking": True,
            "detail": "Every model at every evaluation origin",
        },
        {
            "check": "Payout windows end before forecast origin",
            "passed": bool((ledger.payout_last_year < ledger.origin_year).all()),
            "blocking": True,
            "detail": f"Lag {cfg['payout_lag']} year(s)",
        },
    ]
    if not all(c["passed"] for c in checks if c["blocking"]):
        raise ValueError("Extension audit failed")
    return pd.DataFrame(checks)


def build():
    cfg = load_config()
    source = CLEAN / "Data_US_1871_2022.parquet"
    raw = pd.read_parquet(source)
    features = build_features(raw, cfg["payout_window"], cfg["payout_lag"])
    ledger, coefficients = forecast(features, cfg)
    metrics, comparisons = evaluate(ledger, cfg)
    checks = audit(raw, features, ledger, cfg)
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    for name, frame in [
        ("features", features),
        ("forecasts", ledger),
        ("coefficients", coefficients),
        ("metrics", metrics),
        ("loss_comparisons", comparisons),
        ("validation", checks),
    ]:
        frame.to_csv(DIRECTORY / f"{name}.csv", index=False)
    from .extension_report import render

    render(DIRECTORY, raw, ledger, metrics, comparisons, checks, cfg)
    code = [
        CONFIG,
        ROOT / "dodo.py",
        ROOT / "src/settings.py",
        *[
            ROOT / "src/p22" / f
            for f in [
                "extension.py",
                "extension_inputs.py",
                "extension_report.py",
                "common.py",
            ]
        ],
    ]
    write_json(
        DIRECTORY / "manifest.json",
        {
            "protocol": cfg,
            "models": MODELS,
            "source": {
                "name": source.name,
                "sha256": sha256(source),
                "doi": "10.17632/fp6fryn7h3.1",
                "raw_name": "Data_US_1871_2022.xls",
                "raw_sha256": sha256(RAW / "Data_US_1871_2022.xls"),
            },
            "code_sha256": {str(p.relative_to(ROOT)): sha256(p) for p in code},
            "output_sha256": {
                p.name: sha256(p)
                for p in sorted(DIRECTORY.iterdir())
                if p.name in ARTIFACTS and p.name != "manifest.json"
            },
            "limitations": [
                "Revised data; pseudo-out-of-sample, not historical vintages",
                "2021–2022 were previously explored in a separate experiment",
                "Conditional circular block intervals; no bootstrap refitting or nested-model test",
                "No trading strategy, transaction costs, or alpha claim",
            ],
        },
    )
    print(metrics.to_string(index=False))
