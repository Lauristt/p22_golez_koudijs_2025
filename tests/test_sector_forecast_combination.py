"""Combination forecasts: DMSPE timing and weights, averages, scoring, captions."""

import numpy as np
import pandas as pd
import pytest

from p22.sector.forecast import POOLED, features, forecast, score
from p22.sector.forecast_combination import (
    COMBINATIONS,
    combine,
    dmspe_weights,
    score_against_mean,
)

CFG = {
    "evaluation_start": 1996,
    "evaluation_end": 2025,
    "minimum_training_pairs": 20,
    "bootstrap_block_years": 5,
    "bootstrap_draws": 50,
    "bootstrap_seed": 2026,
    "interval_level": 0.95,
    "perturbation_year": 2006,
    "components": ["Dividend yield", "Payout interaction"],
    "discount": 0.9,
    "minimum_history": 2,
}


def synthetic_annual(seed=7):
    rng = np.random.default_rng(seed)
    years = range(1970, 2026)
    rows = []
    for industry in (1, 2):
        for portfolio, base in [("Low", 0.3), ("High", 0.7), ("All", 0.5)]:
            dp = -3.5 + np.cumsum(rng.normal(0, 0.1, len(years)))
            payout = base + rng.normal(0, 0.05, len(years))
            r = rng.normal(0.05, 0.15, len(years))
            r[1:] += 0.1 * (dp[:-1] + 3.5)
            for i, year in enumerate(years):
                rows.append(
                    dict(
                        industry_id=industry,
                        industry_name=f"Industry {industry}",
                        portfolio=portfolio,
                        year=year,
                        segment=0,
                        r=r[i],
                        dp=dp[i],
                        payout_ratio=payout[i],
                    )
                )
    return pd.DataFrame(rows)


def test_dmspe_weights_match_hand_computation_and_wait_for_history():
    losses = pd.DataFrame(
        {"A": [1.0, 2.0, 1.0, 4.0], "B": [2.0, 2.0, 3.0, 1.0]},
        index=pd.Index([2000, 2001, 2002, 2003], name="target_year"),
    )
    w = dmspe_weights(losses, discount=0.5, minimum_history=2)
    assert w.loc[2000].tolist() == [0.5, 0.5]
    assert w.loc[2001].tolist() == [0.5, 0.5]  # one past year < minimum
    # 2002: past years 2000 (power 1) and 2001 (power 0).
    a, b = 0.5 * 1 + 2.0, 0.5 * 2 + 2.0
    assert w.loc[2002, "A"] == pytest.approx((1 / a) / (1 / a + 1 / b))
    # 2003 adds 2002 at power 0 and discounts the rest once more.
    a, b = 0.25 * 1 + 0.5 * 2 + 1.0, 0.25 * 2 + 0.5 * 2 + 3.0
    assert w.loc[2003, "A"] == pytest.approx((1 / a) / (1 / a + 1 / b))
    assert np.allclose(w.sum(axis=1), 1)


def test_later_losses_never_change_earlier_weights():
    losses = pd.DataFrame(
        {"A": [1.0, 2.0, 1.0, 4.0, 1.0], "B": [2.0, 2.0, 3.0, 1.0, 1.0]},
        index=pd.Index(range(2000, 2005), name="target_year"),
    )
    shocked = losses.copy()
    shocked.loc[2003:, "A"] = 100.0
    before = dmspe_weights(losses, 0.9, 2)
    after = dmspe_weights(shocked, 0.9, 2)
    pd.testing.assert_frame_equal(before.loc[:2003], after.loc[:2003])
    assert not np.allclose(before.loc[2004], after.loc[2004])


def test_combinations_average_components_and_carry_actuals():
    base = forecast(features(synthetic_annual()), CFG)
    combined, weights = combine(base, CFG)
    keys = ["scope", "scope_portfolio", "industry_id", "portfolio", "target_year"]
    wide = base.pivot_table(index=keys, columns="model", values="forecast")
    mean = combined[combined.model == "Mean combination"].set_index(keys)
    expected = wide[CFG["components"]].mean(axis=1).reindex(mean.index)
    assert np.allclose(mean.forecast, expected)
    dm = combined[combined.model == "DMSPE combination"].set_index(keys)
    low = wide[CFG["components"]].min(axis=1).reindex(dm.index)
    high = wide[CFG["components"]].max(axis=1).reindex(dm.index)
    assert ((dm.forecast >= low - 1e-12) & (dm.forecast <= high + 1e-12)).all()
    assert np.allclose(combined.error, combined.actual - combined.forecast)
    assert np.allclose(weights[CFG["components"]].sum(axis=1), 1)
    assert POOLED in set(combined.scope)


def test_component_scores_reproduce_the_baseline():
    base = forecast(features(synthetic_annual()), CFG)
    combined, _ = combine(base, CFG)
    ours = score_against_mean(base, combined, CFG)
    theirs = score(base, CFG)
    theirs = theirs[theirs.benchmark == "Historical mean"]
    joined = ours[~ours.combination].merge(
        theirs, on=["scope_id", "scope", "portfolio", "model", "benchmark"]
    )
    assert len(joined) == (~ours.combination).sum()
    assert np.allclose(joined.r2_oos_x, joined.r2_oos_y, atol=1e-12)
    assert np.allclose(joined.lower_x, joined.lower_y)
    assert set(ours[ours.combination].model) == set(COMBINATIONS)


def test_report_caption_reads_generated_metrics(tmp_path, monkeypatch):
    from p22 import submission

    base = forecast(features(synthetic_annual()), CFG)
    combined, weights = combine(base, CFG)
    metrics = score_against_mean(base, combined, CFG)
    metrics.to_csv(tmp_path / "metrics.csv", index=False)
    weights.to_csv(tmp_path / "weights.csv", index=False)
    monkeypatch.setattr(submission, "COMBINATION", tmp_path)
    text = submission.combination_caption()
    single = metrics[(metrics.scope_id != -99) & (metrics.model == "Mean combination")]
    assert f"{int((single.r2_oos > 0).sum())} of {len(single)}" in text
    pooled = metrics[(metrics.scope_id == -99) & (metrics.model == "DMSPE combination")]
    assert f"{pooled.r2_oos.iloc[0]:.3f}" in text
    pooled_w = weights[weights.scope_id == -99]["Payout interaction"]
    assert f"between {pooled_w.min():.2f} and {pooled_w.max():.2f}" in text
