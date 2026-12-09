"""Cumulative loss differences: hand computation, metric reconciliation, episodes."""

import numpy as np
import pandas as pd
import pytest

from p22.sector.forecast import POOLED, features, forecast, score
from p22.sector.forecast_cumulative import (
    PAIRS,
    cumulative,
    episodes,
    featured,
    reconcile,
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
}
MODELS = ["Historical mean", "Dividend yield", "Payout interaction"]


def ledger(rows):
    """Ledger rows: (scope_id, scope, scope_portfolio, portfolio, model, year, error)."""
    frame = pd.DataFrame(
        rows,
        columns=[
            "scope_id",
            "scope",
            "scope_portfolio",
            "portfolio",
            "model",
            "target_year",
            "error",
        ],
    )
    return frame.assign(industry_id=1)


def test_pooled_gains_sum_sleeves_within_year_and_drop_incomplete_years():
    errors = {  # year -> sleeve -> (historical mean, dividend yield, payout)
        2000: {"Low": (0.3, 0.1, 0.2), "High": (0.2, 0.2, 0.1)},
        2001: {"Low": (0.1, 0.3, 0.1), "High": (0.4, 0.1, 0.2)},
        2002: {"Low": (0.5, 0.4, 0.3)},  # one sleeve observed
    }
    rows = [
        (-99, POOLED, "Pooled", sleeve, model, year, e)
        for year, sleeves in errors.items()
        for sleeve, values in sleeves.items()
        for model, e in zip(MODELS, values)
    ]
    # A year where the payout model is missing must leave the common sample.
    rows.append((-99, POOLED, "Pooled", "Low", "Historical mean", 2003, 0.9))
    rows.append((-99, POOLED, "Pooled", "Low", "Dividend yield", 2003, 0.9))
    out = cumulative(ledger(rows))
    line = out[
        (out.model == "Payout interaction") & (out.benchmark == "Historical mean")
    ].set_index("target_year")
    assert list(line.index) == [2000, 2001, 2002]
    hand = {
        2000: (0.3**2 + 0.2**2) - (0.2**2 + 0.1**2),
        2001: (0.1**2 + 0.4**2) - (0.1**2 + 0.2**2),
        2002: 0.5**2 - 0.3**2,
    }
    assert line.gain.to_dict() == pytest.approx(hand)
    assert line.cumulative_gain.iloc[-1] == pytest.approx(sum(hand.values()))
    assert line.n_forecasts.tolist() == [2, 2, 1]
    bench = 0.3**2 + 0.2**2 + 0.1**2 + 0.4**2 + 0.5**2
    assert line.running_r2.iloc[-1] == pytest.approx(sum(hand.values()) / bench)
    assert len(out) == 3 * len(PAIRS)


def synthetic_annual(seed=3):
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


def test_final_running_r2_reproduces_baseline_metrics():
    base = forecast(features(synthetic_annual()), CFG)
    metrics = score(base, CFG)
    curves = cumulative(base)
    assert reconcile(curves, metrics) < 1e-12
    assert POOLED in set(curves.scope)


def test_reconcile_rejects_a_missing_classification():
    base = forecast(features(synthetic_annual()), CFG)
    metrics = score(base, CFG)
    curves = cumulative(base)
    with pytest.raises(ValueError, match="disagree on scope"):
        reconcile(curves[curves.scope != POOLED], metrics)


def test_episodes_locate_turning_points_and_concentration():
    gains = {2000: -1.0, 2001: 3.0, 2002: -0.5, 2003: 0.5}
    rows = []
    for year, gain in gains.items():
        rows += [
            (1, "S", "All", "All", "Historical mean", year, np.sqrt(4 + gain)),
            (1, "S", "All", "All", "Dividend yield", year, np.sqrt(4.0)),
            (1, "S", "All", "All", "Payout interaction", year, np.sqrt(4.0)),
        ]
    out = episodes(cumulative(ledger(rows))).set_index(["model", "benchmark"])
    row = out.loc[("Dividend yield", "Historical mean")]
    assert (row.best_year, row.worst_year) == (2001, 2000)
    assert (row.peak_year, row.trough_year) == (2001, 2000)  # -1, 2, 1.5, 2
    assert row.peak_cumulative == pytest.approx(2.0)
    assert row.final_cumulative == pytest.approx(2.0)
    assert row.positive_years == 2
    assert row.largest_year_share == pytest.approx(3.0 / 5.0)
    flat = out.loc[("Payout interaction", "Dividend yield")]
    assert np.isnan(flat.largest_year_share)


def test_report_caption_reads_generated_episodes(tmp_path, monkeypatch):
    from p22 import submission

    rng = np.random.default_rng(5)
    rows = []
    for sid, scope, sp in [
        (-99, POOLED, "Pooled"),
        (-2, "Paper-aligned market", "All"),
    ]:
        for year in range(2000, 2010):
            for model in MODELS:
                rows.append((sid, scope, sp, "All", model, year, rng.normal(0, 0.2)))
    table = episodes(cumulative(ledger(rows)))
    table.to_csv(tmp_path / "episodes.csv", index=False)
    monkeypatch.setattr(submission, "CUMULATIVE", tmp_path)
    text = submission.cumulative_caption()
    pooled = table[
        (table.scope == POOLED)
        & (table.model == "Payout interaction")
        & (table.benchmark == "Historical mean")
    ].iloc[0]
    assert f"positive in {pooled.positive_years} of 10 years" in text
    assert f"worst year is {pooled.worst_year}" in text
    assert f"reported R2 {pooled.final_r2:.3f}" in text


def test_featured_classification_must_exist():
    rows = [(1, "S", "All", "All", m, 2000, 0.1) for m in MODELS]
    with pytest.raises(ValueError, match="Featured classification"):
        featured(cumulative(ledger(rows)))
