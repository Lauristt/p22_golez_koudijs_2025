"""Input validation and date alignment for the proposed PayoutForecast extension."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from p22.extension_inputs import (
    InputValidationError,
    assert_valid,
    build_features,
    check_us_annual,
)

ROOT = Path(__file__).resolve().parents[1]
CLEAN_US = ROOT / "_data/clean/Data_US_1871_2022.parquet"


def fixture(n=20, start=1900):
    """Small deterministic annual series with known values in every column."""
    year = np.arange(start, start + n)
    cpi = 10.0 + np.arange(n)
    p_nom = 100.0 + 5 * np.arange(n)
    d_nom = 2.0 + 0.1 * np.arange(n)
    scale = 3.0
    return pd.DataFrame(
        {
            "Year": year,
            "P_nom": p_nom,
            "D_nom": d_nom,
            "P_real": scale * p_nom / cpi,
            "D_real": scale * d_nom / cpi,
            "CPI": cpi,
            "D_nom_WG": d_nom,
            "E_nom_WG": 4.0 + 0.2 * np.arange(n),
        }
    )


def failed(frame):
    return {
        c["check"] for c in check_us_annual(frame) if c["blocking"] and not c["passed"]
    }


def test_clean_fixture_passes():
    assert failed(fixture()) == set()


@pytest.mark.parametrize(
    "mutate, expected",
    [
        (lambda f: f.drop(columns="E_nom_WG"), "Required columns present"),
        (lambda f: f.drop(index=5), "Years unique, ascending and contiguous"),
        (
            lambda f: f.assign(Year=f.Year.where(f.index != 3, f.Year[2])),
            "Years unique, ascending and contiguous",
        ),
        (
            lambda f: f.assign(D_real=f.D_real.where(f.index != 4, np.nan)),
            "All required values finite (no silent gaps)",
        ),
        (
            lambda f: f.assign(P_nom=f.P_nom.where(f.index != 4, -1.0)),
            "Prices, dividends and CPI strictly positive",
        ),
        (
            lambda f: f.assign(D_real=f.D_real * np.where(f.index == 7, 1.01, 1.0)),
            "Real series = nominal / CPI with one fixed scale",
        ),
    ],
)
def test_each_defect_is_reported(mutate, expected):
    frame = mutate(fixture())
    assert expected in failed(frame)
    with pytest.raises(InputValidationError):
        assert_valid(frame)


def test_payout_window_and_lag_alignment():
    frame = fixture()
    out = build_features(frame, window=10, lag=1).set_index("origin_year")
    # First complete window needs years start .. start+9, available at origin start+10.
    assert out.payout.first_valid_index() == 1910
    row = out.loc[1915]
    assert (row.payout_first_year, row.payout_last_year) == (1905, 1914)
    used = frame[frame.Year.between(1905, 1914)]
    assert row.payout == pytest.approx(used.D_nom_WG.sum() / used.E_nom_WG.sum())


def test_target_is_next_year_real_log_return():
    frame = fixture()
    out = build_features(frame).set_index("origin_year")
    t, t1 = frame.iloc[5], frame.iloc[6]
    expected = np.log((t1.P_real + t1.D_real) / t.P_real)
    assert out.loc[int(t.Year), "ret_next"] == pytest.approx(expected)
    assert out.loc[int(t.Year), "target_year"] == int(t.Year) + 1
    assert out.loc[int(t.Year), "dp_log"] == pytest.approx(np.log(t.D_real / t.P_real))
    assert np.isnan(out.ret_next.iloc[-1])


def test_future_rows_do_not_change_earlier_predictors():
    """Perturbing years after T leaves every predictor at origins <= T unchanged."""
    frame = fixture(30)
    cutoff = 1915
    later = frame.Year > cutoff
    shocked = frame.copy()
    shocked.loc[later, "E_nom_WG"] *= 3.0
    shocked.loc[later, "D_nom_WG"] *= 0.5
    shocked.loc[later, "D_nom"] *= 0.5
    shocked.loc[later, "D_real"] *= 0.5
    base = build_features(frame).set_index("origin_year")
    new = build_features(shocked).set_index("origin_year")
    cols = ["dp_log", "payout"]
    pd.testing.assert_frame_equal(base.loc[:cutoff, cols], new.loc[:cutoff, cols])
    # Targets realised by the cutoff are also unchanged; the origin-T target is not.
    pd.testing.assert_series_equal(
        base.loc[: cutoff - 1, "ret_next"], new.loc[: cutoff - 1, "ret_next"]
    )


def test_payout_ignores_current_year_earnings():
    frame = fixture()
    shocked = frame.copy()
    shocked.loc[shocked.Year == 1915, "E_nom_WG"] *= 10
    base = build_features(frame).set_index("origin_year")
    new = build_features(shocked).set_index("origin_year")
    assert new.loc[1915, "payout"] == base.loc[1915, "payout"]
    assert new.loc[1916, "payout"] != base.loc[1916, "payout"]


def test_nonpositive_rolling_earnings_rejected():
    frame = fixture()
    frame["E_nom_WG"] = -1.0
    with pytest.raises(InputValidationError, match="Nonpositive rolling earnings"):
        build_features(frame)


@pytest.mark.skipif(not CLEAN_US.exists(), reason="Run `uv run doit` to build inputs")
def test_packaged_us_series():
    frame = pd.read_parquet(CLEAN_US)
    assert_valid(frame)
    out = build_features(frame).set_index("origin_year")
    assert out.payout.first_valid_index() == 1881
    # Same definition as the Figure 1 trailing payout, shifted by the one-year lag.
    figure = frame.D_nom_WG.rolling(10).sum() / frame.E_nom_WG.rolling(10).sum()
    figure.index = frame.Year
    assert out.loc[1981, "payout"] == pytest.approx(figure.loc[1980])
    # Pitch calendar: origins 1980-2021 give 42 evaluation forecasts of 1981-2022.
    evaluation = out.loc[1980:2021].dropna(subset=["payout", "ret_next"])
    assert len(evaluation) == 42
    assert evaluation.target_year.max() == 2022
