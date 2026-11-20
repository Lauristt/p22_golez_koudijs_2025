"""Sector PayoutForecast: timing, independent OLS, pooled intercepts and scoring."""

import numpy as np
import pandas as pd
import pytest
import statsmodels.api as sm

from p22.sector.forecast import (
    MODELS,
    POOLED,
    audit,
    features,
    forecast,
    mechanism,
    score,
)

CFG = {
    "evaluation_start": 1996,
    "evaluation_end": 2025,
    "minimum_training_pairs": 20,
    "bootstrap_block_years": 5,
    "bootstrap_draws": 200,
    "bootstrap_seed": 2026,
    "interval_level": 0.95,
    "perturbation_year": 2006,
}


def annual(seed=0, industries=(1, 2, 3), interaction=0.0):
    """Synthetic sector annual rows; returns load on dp more when payout is low."""
    rng = np.random.default_rng(seed)
    rows = []
    for industry in industries:
        for portfolio, base in [("Low", 0.3), ("High", 0.7), ("All", 0.5)]:
            dp = -3.5 + np.cumsum(rng.normal(0, 0.1, 56))
            payout = base + rng.normal(0, 0.05, 56)
            r = rng.normal(0.05, 0.15, 56)
            for t in range(1, 56):
                r[t] += (0.1 + interaction * (payout[t - 1] - 0.5)) * (dp[t - 1] + 3.5)
            for i, year in enumerate(range(1970, 2026)):
                rows.append(
                    {
                        "industry_id": industry,
                        "industry_name": f"Industry {industry}",
                        "portfolio": portfolio,
                        "year": year,
                        "segment": 0,
                        "r": r[i],
                        "dp": dp[i],
                        "payout_ratio": payout[i],
                    }
                )
    return pd.DataFrame(rows)


def test_pairs_use_origin_predictors_and_never_bridge_breaks():
    a = annual(industries=(1,))
    a = a[~((a.portfolio == "Low") & (a.year == 1990))]  # missing year
    a.loc[(a.portfolio == "High") & (a.year >= 2000), "segment"] = 1  # broken unit
    f = features(a)
    low = f[f.portfolio == "Low"]
    assert not low.origin_year.isin([1989, 1990]).any()
    high = f[f.portfolio == "High"]
    assert 1999 not in high.origin_year.to_numpy()
    row = f[(f.portfolio == "All") & (f.origin_year == 1980)].iloc[0]
    src = a[(a.portfolio == "All")].set_index("year")
    assert row.dp == src.loc[1980, "dp"] and row.payout == src.loc[1980, "payout_ratio"]
    assert row.r_next == src.loc[1981, "r"]


def test_classification_forecasts_match_independent_uncentered_ols():
    f = features(annual())
    ledger = forecast(f, CFG)
    g = f[(f.industry_id == 2) & (f.portfolio == "Low")]
    for year in [1996, 2010, 2025]:
        train, test = g[g.target_year < year], g[g.target_year == year]
        x = lambda d: np.column_stack(  # noqa: E731
            [np.ones(len(d)), d.dp, d.payout, d.dp * d.payout]
        )
        expected = sm.OLS(train.r_next, x(train)).fit().predict(x(test))[0]
        got = ledger[
            (ledger.scope == "Industry 2")
            & (ledger.scope_portfolio == "Low")
            & (ledger.model == "Payout interaction")
            & (ledger.target_year == year)
        ]
        assert got.forecast.iloc[0] == pytest.approx(expected, abs=1e-12)
        mean = ledger[
            (ledger.scope == "Industry 2")
            & (ledger.scope_portfolio == "Low")
            & (ledger.model == "Historical mean")
            & (ledger.target_year == year)
        ]
        assert mean.forecast.iloc[0] == pytest.approx(train.r_next.mean())


def test_pooled_model_uses_one_intercept_per_sleeve_and_excludes_all_portfolios():
    f = features(annual())
    ledger = forecast(f, CFG)
    pooled = ledger[ledger.scope == POOLED]
    assert set(pooled.portfolio) == {"Low", "High"}
    year = 2005
    sleeves = f[f.portfolio.isin(["Low", "High"]) & (f.industry_id >= 1)]
    train, test = sleeves[sleeves.target_year < year], sleeves[sleeves.target_year == year]
    label = lambda d: d.industry_id.astype(str) + "|" + d.portfolio  # noqa: E731
    names = sorted(label(train).unique())

    def x(d):
        dummies = np.column_stack([(label(d) == s).to_numpy(float) for s in names])
        return np.column_stack([dummies, d.dp, d.payout, d.dp * d.payout])

    expected = sm.OLS(train.r_next, x(train)).fit().predict(x(test))
    got = (
        pooled[(pooled.model == "Payout interaction") & (pooled.target_year == year)]
        .set_index(["industry_id", "portfolio"])
        .forecast
    )
    want = pd.Series(
        np.asarray(expected), index=pd.MultiIndex.from_frame(test[["industry_id", "portfolio"]])
    )
    assert got.sort_index().to_numpy() == pytest.approx(want.sort_index().to_numpy(), abs=1e-10)


def test_too_little_history_produces_no_forecast():
    f = features(annual(industries=(1,)))
    short = f[f.origin_year >= 1990]  # only six training years before 1996
    ledger = forecast(short, CFG)
    assert ledger.target_year.min() >= 1990 + 1 + CFG["minimum_training_pairs"]


def test_audit_passes_and_every_model_covers_the_same_rows():
    f = features(annual())
    ledger = forecast(f, CFG)
    checks = audit(f, ledger, CFG)
    assert checks.passed.all()
    assert set(ledger.model) == set(MODELS)


def test_r2_is_one_minus_loss_ratio_with_pooled_losses_summed_by_year():
    ledger = pd.DataFrame(
        [
            (-99, POOLED, "Pooled", m, y, e)
            for y in range(2000, 2010)
            for m, e in [
                ("Historical mean", 0.2),
                ("Dividend yield", 0.1),
                ("Payout interaction", 0.3),
            ]
            for _ in range(2)  # two sleeves per year
        ],
        columns=["scope_id", "scope", "scope_portfolio", "model", "target_year", "error"],
    )
    m = score(ledger, CFG).set_index(["model", "benchmark"])
    assert m.loc[("Dividend yield", "Historical mean"), "r2_oos"] == pytest.approx(0.75)
    assert m.loc[("Payout interaction", "Historical mean"), "r2_oos"] == pytest.approx(
        1 - 0.09 / 0.04
    )
    assert m.loc[("Payout interaction", "Dividend yield"), "n_years"] == 10


def test_mechanism_recovers_a_negative_interaction():
    f = features(annual(seed=3, industries=range(1, 13), interaction=-2.0))
    row = mechanism(f).set_index("term").loc["dp x payout"]
    assert row.coefficient < 0 and row.upper < 0
