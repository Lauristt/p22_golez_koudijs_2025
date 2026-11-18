"""Check scientific mappings against analytical identities and independent calculations."""

import numpy as np
import pandas as pd
import pytest

from p22.coverage import annual_coverage
from p22.sector.robustness import var_decomposition
from p22.smoothing import growth_volatility_ratio


def test_smoothing_uses_common_consecutive_positive_years():
    years = np.arange(2000, 2007)
    earnings = np.exp([0, 0.1, 0.4, 0.2, 0.5, 0.6, 0.9])
    dividends = earnings**0.3
    ratio, n = growth_volatility_ratio(dividends, earnings, years)
    assert ratio == pytest.approx(0.3)
    earnings[3] = -1
    ratio, n = growth_volatility_ratio(dividends, earnings, years)
    assert ratio == pytest.approx(0.3)
    assert n == 4


def test_var_matches_discounted_finite_horizon_sum():
    rng = np.random.default_rng(19)
    transition = np.array([[0.6, 0.15], [0.05, 0.4]])
    state = np.zeros((500, 2))
    for t in range(1, len(state)):
        state[t] = transition @ state[t - 1] + rng.normal(0, 0.05, 2)
    state[:, 0] -= 3
    growth = state[:, 1]
    group = pd.DataFrame(
        dict(
            year=np.arange(1500, 2000),
            dp=state[:, 0],
            real_distribution_unit=np.exp(np.cumsum(growth)),
            r=np.r_[0, 0.2 * state[:-1, 0] - 0.1 * state[:-1, 1]],
            segment=0,
        )
    )
    result = var_decomposition(group)
    # Independent fit and an explicit 500-period sum, not the production matrix inverse.
    x = state[1:-1]
    design = np.column_stack([np.ones(len(x)), x])
    b = np.linalg.lstsq(design, state[2:], rcond=None)[0][1:].T
    rho = 1 / (1 + np.exp(x[:, 0].mean()))
    cov = np.cov(x.T)[:, 0] / np.var(x[:, 0], ddof=1)
    discounted = sum(np.linalg.matrix_power(rho * b, h) for h in range(500))
    expected = np.array([0.2, -0.1]) @ discounted @ cov
    assert result["ER"] == pytest.approx(expected, abs=1e-10)


def test_coverage_distinguishes_explained_missing_from_silent_drop():
    dates = pd.date_range("2000-01-31", periods=12, freq="ME")
    monthly = pd.DataFrame(
        dict(
            date=dates,
            industry_id=1,
            industry_name="NoDur",
            portfolio="All",
            total_return=0.01,
            distribution_yield=0.002,
        )
    )
    annual = pd.DataFrame(columns=["industry_id", "portfolio", "year"])
    assert (
        annual_coverage(monthly, annual, 2000).reason.iloc[0] == "unexplained omission"
    )
    monthly.loc[4, "total_return"] = np.nan
    assert (
        annual_coverage(monthly, annual, 2000).reason.iloc[0]
        == "invalid monthly returns/cash coverage"
    )
    assert (
        annual_coverage(monthly.iloc[:-1], annual, 2000).reason.iloc[0]
        == "incomplete calendar months or missing industry sleeve"
    )


def test_sector_end_date_changes_actual_annual_cap(monkeypatch):
    from datetime import datetime

    import settings
    from p22.sector.data import config

    monkeypatch.setitem(settings.FIXED_SETTINGS, "END_DATE", datetime(2024, 12, 31))
    assert config()["annual_end_year"] == 2024
    monkeypatch.setitem(settings.FIXED_SETTINGS, "END_DATE", datetime(2025, 6, 30))
    assert config()["annual_end_year"] == 2024


def test_paired_industry_comparisons_cancel_identical_portfolios(tmp_path, monkeypatch):
    from p22.sector import estimate

    cfg = estimate.config()
    cfg.update(rolling_windows=[], bootstrap_draws=100)
    monkeypatch.setattr(estimate, "config", lambda: cfg)
    monkeypatch.setattr(estimate, "RESULTS", tmp_path)
    rng = np.random.default_rng(71)
    n = 45
    base = pd.DataFrame(
        dict(
            year=np.arange(1980, 1980 + n),
            segment=0,
            dp=-3 + rng.normal(0, 0.1, n),
            r=rng.normal(0.05, 0.1, n),
            real_distribution_unit=np.exp(np.cumsum(rng.normal(0.02, 0.04, n))),
            firm_count=50,
            market_cap_coverage=1,
            payout_ratio=0.5,
            dividend_yield=0.03,
        )
    )
    frames = []
    for industry in [0, -1]:
        for portfolio in ["Low", "High"]:
            frames.append(
                base.assign(
                    industry_id=industry,
                    industry_name=str(industry),
                    portfolio=portfolio,
                )
            )
    # Same interior gap in every sleeve: no false bridging and identical paired draws.
    data = pd.concat(frames, ignore_index=True)
    data = data[data.year != 1990]
    data.to_csv(tmp_path / "annual.csv", index=False)
    estimate.build()
    result = pd.read_csv(tmp_path / "comparison.csv")
    assert len(result) == 2
    assert result.n_obs.tolist() == [42, 42]
    assert (result[["low_minus_high_ER", "lower", "upper"]].to_numpy() == 0).all()


def test_missing_strip_month_invalidates_twelve_overlapping_outcomes(tmp_path):
    """A missing monthly return must not become zero or a shortened annual horizon."""
    import json

    from p22.strips import calculate

    rng = np.random.default_rng(841)
    n = 360
    frame = pd.DataFrame(
        {
            "Date": pd.date_range("1990-01-31", periods=n, freq="ME"),
            "Inflation": np.full(n, 0.002),
            "Div_a": np.exp(2 + np.cumsum(rng.normal(0.002, 0.01, n))),
            "SP_ret": rng.normal(0.006, 0.04, n),
            "Div_strip_ret": rng.normal(0.005, 0.035, n),
            "SP_500": np.exp(5 + np.cumsum(rng.normal(0.004, 0.04, n))),
            "Div_strip_18m": np.exp(3 + np.cumsum(rng.normal(0.002, 0.03, n))),
        }
    )
    frame.loc[180, "Div_strip_ret"] = np.nan
    calculate(frame, tmp_path)
    diagnostic = json.loads((tmp_path / "diagnostics/strips.json").read_text())
    assert diagnostic["complete_market_return_windows"] == n - 12
    assert diagnostic["complete_strip_return_windows"] == n - 24
    assert diagnostic["missing_strip_returns"] == 1
