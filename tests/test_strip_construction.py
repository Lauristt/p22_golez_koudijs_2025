"""Dividend strips from put-call parity, the maturity restriction and the roll."""

import numpy as np
import pandas as pd
import pytest

from p22.strip_construction import (
    constant_maturity,
    monotone_in_maturity,
    strategy_returns,
    strip_prices,
)

S = 4000.0


def synthetic_options(date, expiries):
    """Quotes that satisfy C - P = S - PVD - B*K exactly, with a 2% spread."""
    rows = []
    for exdate, pvd, b in expiries:
        for k in np.arange(0.86, 1.15, 0.02) * S:
            put = max(b * k - (S - pvd), 0) + 50.0
            call = put + (S - pvd) - b * k
            for flag, mid in [("C", call), ("P", put)]:
                rows.append(
                    {
                        "date": pd.Timestamp(date),
                        "exdate": pd.Timestamp(exdate),
                        "cp_flag": flag,
                        "strike": k,
                        "best_bid": mid * 0.99,
                        "best_offer": mid * 1.01,
                        "am_settlement": 1,
                    }
                )
    return pd.DataFrame(rows)


def index_for(*dates):
    return pd.DataFrame({"date": pd.to_datetime(dates), "spindx": S})


def test_parity_regression_recovers_strip_price_and_discount():
    options = synthetic_options("2020-01-31", [("2021-07-16", 90.0, 0.97)])
    out = strip_prices(options, index_for("2020-01-31"))
    assert out.strip.iloc[0] == pytest.approx(90.0, rel=1e-8)
    assert out.discount.iloc[0] == pytest.approx(0.97, rel=1e-8)


def test_wide_spreads_and_too_few_pairs_are_dropped():
    options = synthetic_options("2020-01-31", [("2021-07-16", 90.0, 0.97)])
    options["best_offer"] = options.best_bid * 1.5
    assert strip_prices(options, index_for("2020-01-31")).empty


def test_later_expiry_never_cheaper_than_earlier():
    strips = pd.DataFrame(
        {
            "date": pd.Timestamp("2020-01-31"),
            "tau": [0.5, 1.0, 1.5, 2.0],
            "strip": [30.0, 70.0, 20.0, 120.0],  # 1.5-year estimate is a bad quote
            "pairs": [10, 10, 1, 10],
        }
    )
    fit = monotone_in_maturity(strips).strip.to_numpy()
    assert np.all(np.diff(fit) >= 0)
    assert fit[0] == 30.0 and fit[-1] == 120.0


def test_constant_maturity_interpolates_linearly():
    strips = pd.DataFrame(
        {"date": pd.Timestamp("2020-01-31"), "tau": [1.0, 2.0], "strip": [60.0, 120.0]}
    )
    assert constant_maturity(strips, 1.5).strip.iloc[0] == pytest.approx(90.0)


def test_roll_happens_in_january_and_july_and_adds_dividends():
    dates = pd.to_datetime(["2020-01-31", "2020-02-28", "2020-07-31", "2020-08-31"])
    near, far = pd.Timestamp("2021-12-17"), pd.Timestamp("2022-06-17")
    strips = pd.DataFrame(
        [
            (d, e, (e - d).days / 365, p)
            for d, prices in zip(dates, [(100, 130), (98, 128), (96, 126), (94, 125)])
            for e, p in zip([near, far], prices)
        ],
        columns=["date", "exdate", "tau", "strip"],
    )
    dividends = pd.DataFrame({"date": dates, "div_m": [1.0, 2.0, 3.0, 4.0]})
    out = strategy_returns(strips, dividends).set_index("date")
    # Bought at the end of January: the expiry nearest 1.9 years is December 2021.
    assert out.loc["2020-02-28", "held_exdate"] == near
    assert out.loc["2020-02-28", "strip_ret"] == pytest.approx((98 + 2) / 100 - 1)
    # Rolled at the end of July into June 2022.
    assert out.loc["2020-08-31", "held_exdate"] == far
    assert out.loc["2020-08-31", "strip_ret"] == pytest.approx((125 + 4) / 126 - 1)
