"""Exploratory fixed-coefficient OLS comparison: train 1946–2020, test 2021–2022.

Run from the repository root with uv run python Pitch/experiments/two_year_regression.py.
This is a separate exploratory exercise; it does not change the proposed full evaluation.
"""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "_data/authors/original/Data_US_1871_2022.xls"
OUT = ROOT / "_output/payoutforecast_initial"
MODELS = {
    "Historical mean": ["const"],
    "Dividend yield": ["const", "log_dividend_yield"],
    "Yield plus payout": ["const", "log_dividend_yield", "payout"],
    "Yield plus payout interaction": [
        "const",
        "log_dividend_yield",
        "payout",
        "interaction",
    ],
}


def features(raw):
    """Align target returns with prior-year yield and an additionally lagged payout."""
    if not np.all(np.diff(raw.Year) == 1):
        raise ValueError("Source years must be unique and consecutive")
    if (raw[["P_real", "D_real"]] <= 0).any().any():
        raise ValueError("Log inputs must be positive")
    payout = raw.D_nom_WG.rolling(10).sum() / raw.E_nom_WG.rolling(10).sum()
    frame = pd.DataFrame(
        {
            "origin_year": raw.Year,
            "target_year": raw.Year + 1,
            "return": np.log(
                (raw.P_real.shift(-1) + raw.D_real.shift(-1)) / raw.P_real
            ),
            "log_dividend_yield": np.log(raw.D_real / raw.P_real),
            "payout": payout.shift(1),
            "payout_start_year": raw.Year - 10,
            "payout_end_year": raw.Year - 1,
        }
    )
    return frame.set_index("target_year")


def estimate(raw):
    """Center on training predictors only; keep all fitted parameters fixed in testing."""
    frame = features(raw)
    train = frame.loc[1946:2020].copy()
    test = frame.loc[2021:2022].copy()
    fields = ["return", "log_dividend_yield", "payout"]
    if len(train) != 75 or len(test) != 2 or not np.isfinite(train[fields]).all().all():
        raise ValueError("Incomplete training or test sample")
    centers = train[["log_dividend_yield", "payout"]].mean()
    designs = []
    for f in [train, test]:
        x = f[["log_dividend_yield", "payout"]] - centers
        x["interaction"] = x.log_dividend_yield * x.payout
        x.insert(0, "const", 1.0)
        designs.append(x)
    fitted = {}
    for name, columns in MODELS.items():
        x = designs[0][columns]
        fit = sm.OLS(train["return"], x).fit(
            cov_type="HAC", cov_kwds={"maxlags": 1, "use_correction": False}
        )
        predictions = fit.predict(designs[1][columns])
        fitted[name] = (fit, predictions)
    return frame, centers, fitted


def main():
    """Export metrics, forecasts, coefficients, input hashes and an auditable report."""
    OUT.mkdir(parents=True, exist_ok=True)
    raw = pd.read_excel(SOURCE)
    frame, centers, fitted = estimate(raw)
    actual = frame.loc[2021:2022, "return"]
    mean_mse = float(np.mean((actual - fitted["Historical mean"][1]) ** 2))
    yield_mse = float(np.mean((actual - fitted["Dividend yield"][1]) ** 2))
    metrics, forecasts, coefficients = [], [], []
    for name, (fit, pred) in fitted.items():
        mse = float(np.mean((actual - pred) ** 2))
        metrics.append(
            {
                "model": name,
                "train_n": 75,
                "test_n": 2,
                "train_r2": fit.rsquared,
                "train_adjusted_r2": fit.rsquared_adj,
                "train_rmse_log_pp": float(np.sqrt(np.mean(fit.resid**2)) * 100),
                "test_rmse_log_pp": np.sqrt(mse) * 100,
                "test_mae_log_pp": float(np.mean(abs(actual - pred)) * 100),
                "test_r2_vs_mean": 1 - mse / mean_mse,
                "test_r2_vs_yield": 1 - mse / yield_mse,
            }
        )
        for year in actual.index:
            forecasts.append(
                {
                    "model": name,
                    "origin_year": int(year - 1),
                    "target_year": int(year),
                    "training_end_year": 2020,
                    "actual_log_return_pct": actual.loc[year] * 100,
                    "forecast_log_return_pct": pred.loc[year] * 100,
                    "error_actual_minus_forecast_log_pp": (
                        actual.loc[year] - pred.loc[year]
                    )
                    * 100,
                }
            )
        for term in fit.params.index:
            ci = fit.conf_int().loc[term]
            coefficients.append(
                {
                    "model": name,
                    "term": term,
                    "coefficient": fit.params[term],
                    "hac1_se": fit.bse[term],
                    "hac1_z": fit.tvalues[term],
                    "asymptotic_pvalue": fit.pvalues[term],
                    "ci95_lower": ci.iloc[0],
                    "ci95_upper": ci.iloc[1],
                }
            )
    # Check an independent least-squares implementation on exactly the training design.
    for name, (fit, _) in fitted.items():
        independent = np.linalg.lstsq(fit.model.exog, fit.model.endog, rcond=None)[0]
        np.testing.assert_allclose(
            fit.params.to_numpy(), independent, atol=1e-11, rtol=1e-10
        )
    # Later data must not change fitted parameters or the earlier forecast.
    changed = raw.copy()
    changed.loc[changed.Year >= 2021, ["P_real", "D_real", "D_nom_WG", "E_nom_WG"]] *= (
        1.37
    )
    _, _, changed_fits = estimate(changed)
    for name in MODELS:
        np.testing.assert_array_equal(
            fitted[name][0].params, changed_fits[name][0].params
        )
        np.testing.assert_array_equal(
            fitted[name][1].loc[2021], changed_fits[name][1].loc[2021]
        )
    first = frame.loc[2021]
    window = raw[raw.Year.between(2010, 2019)]
    np.testing.assert_allclose(
        first.payout, window.D_nom_WG.sum() / window.E_nom_WG.sum()
    )
    score = pd.DataFrame(metrics)
    forecast = pd.DataFrame(forecasts)
    coef = pd.DataFrame(coefficients)
    for name, data in [
        ("metrics", score),
        ("forecasts", forecast),
        ("coefficients", coef),
        ("features", frame.loc[1946:2022].reset_index()),
    ]:
        data.to_csv(OUT / (name + ".csv"), index=False)
    manifest = {
        "source": str(SOURCE.relative_to(ROOT)),
        "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "train_target_years": [1946, 2020],
        "test_target_years": [2021, 2022],
        "protocol": "Fixed training coefficients, two sequential one-year forecasts with updated predictors; not a two-year cumulative return forecast.",
        "centers": centers.to_dict(),
        "checks": [
            "NumPy least-squares agreement",
            "future-data perturbation",
            "2010–2019 payout window at origin 2020",
        ],
        "status": "Exploratory; this outcome must not be used to claim the original longer evaluation remains unseen.",
    }
    (OUT / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")
    display = score[
        [
            "model",
            "train_r2",
            "train_adjusted_r2",
            "train_rmse_log_pp",
            "test_rmse_log_pp",
            "test_r2_vs_yield",
        ]
    ].copy()
    display.columns = [
        "Model",
        "Training R²",
        "Adjusted R²",
        "Training RMSE",
        "Test RMSE",
        "Test R² vs yield",
    ]
    per_year = forecast.pivot(
        index="target_year", columns="model", values="forecast_log_return_pct"
    ).reindex(columns=list(MODELS))
    per_year.insert(0, "Actual", actual * 100)
    text = """<!doctype html><meta charset="utf-8"><title>Initial payout forecasting test</title>
<style>body{font:16px/1.5 Arial;color:#111;max-width:1150px;margin:40px auto;padding:0 24px}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}td,th{padding:9px;text-align:right}th:first-child,td:first-child{text-align:left}thead{border-top:1px solid #777;border-bottom:1px solid #777}tbody{border-bottom:1px solid #777}h2{margin-top:32px}p{max-width:1000px}</style>
<h1>Initial payout forecasting test</h1>
<p>Train: 1946–2020 (75 annual returns). Test: 2021–2022 (2 annual returns). Coefficients are fixed after training; each test forecast uses the preceding year’s predictors. This is a pseudo-out-of-sample experiment using the authors’ revised historical data.</p>
<h2>In-sample fit and held-out errors</h2><p>RMSE is in percentage points of real log return; lower is better. Test R² versus yield measures the reduction in squared error relative to the yield-only model, not ordinary test-sample R².</p>"""
    text += display.to_html(index=False, float_format=lambda v: f"{v:.4f}", border=0)
    text += (
        "<h2>Every test forecast</h2><p>All values are 100 × real log return, not simple percentage returns.</p>"
        + per_year.to_html(float_format=lambda v: f"{v:.2f}", border=0)
    )
    text += "<h2>Model specification</h2><p>Yield means log(D_real/P_real) at origin t. Payout is the ratio of nominal dividend sums to earnings sums over t−10 through t−1. Both predictors are centered using training means. The interaction model includes both main effects and their product. The mean model is intercept-only OLS.</p>"
    text += (
        "<h2>Training coefficients</h2><p>Coefficients use decimal log-return units. Intercepts are returns at the training-mean predictors. Standard errors use one-lag Newey–West without finite-sample correction. Asymptotic intervals do not correct persistent-predictor bias or model selection.</p>"
        + coef.to_html(index=False, float_format=lambda v: f"{v:.5f}", border=0)
    )
    text += "<h2>Interpretation limits</h2><p>Two test observations cannot establish stable forecasting superiority or support useful significance tests for forecast-error differences. Training R² can rise mechanically when predictors are added. This run is exploratory; do not tune specifications to these years and present them as untouched test data. The existing pitch and replication pipeline are unchanged.</p><p>Source: Golez and Koudijs, Mendeley v1, DOI 10.17632/fp6fryn7h3.1. CSV exports and run.json are stored alongside this report.</p>"
    (OUT / "index.html").write_text(text)
    print(score.to_string(index=False))
    print("\nAnnual forecasts (100 × real log return):\n" + per_year.to_string())
    print("\nCoefficients:\n" + coef.to_string(index=False))
    print("\nAll three validation checks passed.")


if __name__ == "__main__":
    main()
