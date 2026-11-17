"""Independent checks for accounting timing, portfolio units and joint inference."""

import numpy as np
import pandas as pd
import pytest
import statsmodels.api as sm
from p22.sector.data import config
from p22.sector.construct import (
    accounting_features,
    attach_accounting,
    annualize,
    portfolio_month,
    industry_map,
)
from p22.sector.estimate import pairs, coefficients, block_indices, fit


def test_ten_year_accounting_is_ratio_of_sums_and_requires_consecutive_years():
    f = pd.DataFrame(
        {
            "gvkey": "a",
            "fyear": range(2000, 2011),
            "datadate": pd.date_range("2000-12-31", periods=11, freq="YE"),
            "pdate": pd.NaT,
            "fdate": pd.NaT,
            "ni": np.arange(1, 12),
            "dvc": 2.0,
        }
    )
    got, _ = accounting_features(f, config())
    assert got.payout.iloc[:9].isna().all()
    assert got.payout.iloc[9] == pytest.approx(20 / 55)
    assert got.available_date.iloc[9] == pd.Timestamp("2010-06-30")
    gap, _ = accounting_features(f.drop(index=3), config())
    assert gap.payout.isna().all()
    f.loc[5, "ni"] = np.nan
    assert accounting_features(f, config())[0].payout.isna().all()


def test_link_and_accounting_dates_cannot_look_forward():
    stocks = pd.DataFrame(
        {"permno": [1, 1], "date": pd.to_datetime(["2020-06-30", "2020-07-31"])}
    )
    accounts = pd.DataFrame(
        {
            "gvkey": ["a"],
            "available_date": pd.to_datetime(["2020-06-30"]),
            "datadate": pd.to_datetime(["2019-12-31"]),
            "ni_sum": [10.0],
            "dvc_sum": [2.0],
            "payout": [0.2],
        }
    )
    links = pd.DataFrame(
        {"gvkey": ["a"], "lpermno": [1], "linkdt": ["2000-01-01"], "linkenddt": [None]}
    )
    got, n = attach_accounting(stocks, accounts, links)
    assert n == 0 and pd.isna(got.payout.iloc[0]) and got.payout.iloc[1] == 0.2
    duplicate = pd.concat([links, links.assign(gvkey="b")])
    got, n = attach_accounting(stocks, accounts, duplicate)
    assert n == 2 and got.gvkey.isna().all()


def test_lagged_cap_weights_and_missing_return_coverage():
    f = pd.DataFrame(
        {
            "mthprevcap": [3.0, 1.0],
            "mthret": [0.1, 0.2],
            "mthretx": [0.08, 0.15],
            "permco": [1, 2],
            "permno": [1, 2],
        }
    )
    got = portfolio_month(f, 0.95)
    assert got["total_return"] == pytest.approx(0.125)
    assert got["distribution_yield"] == pytest.approx(0.0275)
    f.loc[1, "mthret"] = np.nan
    got = portfolio_month(f, 0.95)
    assert got["market_cap_coverage"] == 0.75 and np.isnan(got["total_return"])


def test_annual_units_identity_and_gap_prevents_bridging():
    dates = pd.date_range("2000-01-31", "2002-12-31", freq="ME")
    m = pd.DataFrame(
        {
            "date": dates,
            "industry_id": 1,
            "industry_name": "Test",
            "portfolio": "All",
            "price_return": 0.01,
            "distribution_yield": 0.002,
            "firm_count": 20,
            "market_cap_coverage": 1.0,
            "accounting_cap_coverage": 1.0,
            "payout_ratio": 0.3,
        }
    )
    cpi = pd.Series(100.0, index=pd.date_range("1999-12-31", "2002-12-31", freq="ME"))
    a = annualize(m, cpi, config())
    first = a.iloc[0]
    assert first.price_unit == pytest.approx(1.01**12)
    assert first.effective_distribution_unit == pytest.approx(
        0.002 * sum(1.01 ** np.arange(12))
    )
    assert np.exp(first.r) == pytest.approx(
        first.price_unit + first.effective_distribution_unit
    )
    assert len(pairs(a)) == 2
    m.loc[m.date == pd.Timestamp("2001-06-30"), "price_return"] = np.nan
    broken = annualize(m, cpi, config())
    assert list(broken.year) == [2000, 2002] and pairs(broken).empty


def test_joint_slopes_match_independent_ols_and_bootstrap_preserves_blocks():
    rng = np.random.default_rng(9)
    v = rng.normal(size=(50, 4))
    v[:, 0] -= 3
    b, rho, denom, er, edg = coefficients(v)
    expected = [
        sm.OLS(v[:, j], sm.add_constant(v[:, 0])).fit().params[1] for j in [1, 2, 3]
    ]
    np.testing.assert_allclose(b, expected)
    assert er == pytest.approx(b[0] / denom) and edg == pytest.approx(-b[1] / denom)
    years = np.r_[np.arange(1960, 1985), np.arange(1990, 2015)]
    idx = block_indices(years, 100, 5, rng)
    assert np.all(np.diff(years[idx.reshape(100, 10, 5)], axis=-1) == 1)
    f = pd.DataFrame(v, columns=["x", "r", "g", "next_dp"])
    f["year"] = years
    assert fit(f, config()) == fit(f, config())


def test_sic_mapping_uses_ranges_not_current_labels():
    lookup, labels = industry_map(
        " 1 NoDur Consumer\n 0100-0999 Agriculture\n12 Other Other\n"
    )
    assert lookup[200] == 1 and lookup[5000] == 12 and labels[1] == "NoDur"


def test_zero_payout_median_keeps_nonpayers_in_low_group():
    from p22.sector.construct import construct

    cfg = dict(config(), payout_window_years=1, minimum_firms_per_side=1)
    stocks = pd.DataFrame(
        [
            dict(
                permno=i,
                permco=i,
                mthcaldt=date,
                mthret=0.02,
                mthretx=0.01,
                mthprevcap=10.0,
                mthcap=10.0,
                mthprc=10.0,
                mthprevprc=10.0,
                siccd=200,
                mthdelflg="N",
            )
            for i in range(1, 6)
            for date in ["2020-01-31", "2020-02-29"]
        ]
    )
    accounts = pd.DataFrame(
        dict(
            gvkey=list("abcde"),
            datadate="2018-12-31",
            fyear=2018,
            pdate=pd.NaT,
            fdate=pd.NaT,
            ni=10.0,
            dvc=[0.0, 0.0, 0.0, 1.0, 2.0],
        )
    )
    links = pd.DataFrame(
        dict(
            gvkey=list("abcde"),
            lpermno=range(1, 6),
            linkdt="2000-01-01",
            linkenddt=None,
        )
    )
    monthly, _ = construct(
        stocks,
        accounts,
        links,
        " 1 NoDur Consumer\n 0100-0999 Agriculture\n12 Other Other\n",
        cfg,
    )
    groups = monthly[monthly.industry_id == 1].set_index("portfolio")
    assert groups.loc["Low", "firm_count"] == 3
    assert groups.loc["Low", "payout_ratio"] == 0
    assert groups.loc["High", "firm_count"] == 2
