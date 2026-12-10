"""Independent checks for accounting timing, portfolio units and joint inference."""

import numpy as np
import pandas as pd
import pytest
import statsmodels.api as sm

from p22.sector.construct import (
    accounting_features,
    annualize,
    attach_accounting,
    industry_map,
    portfolio_month,
)
from p22.sector.data import config
from p22.sector.estimate import block_indices, coefficients, fit, pairs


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


def test_cash_event_adjustment_uses_the_split_factor_before_payment():
    from p22.sector.features import cash_yields

    events = pd.DataFrame(
        dict(
            permno=[1, 1],
            disexdt=["2020-08-07", "2020-08-31"],
            disseqnbr=[1, 2],
            disdivamt=[0.8, 0.2],
            dlycumfacshr=[4.0, 1.0],
            previous_share_factor=[4.0, 4.0],
            previous_price=[100.0, 100.0],
        )
    )
    result, _ = cash_yields(events)
    # Cash before a four-for-one split is .8 per original share; cash after is 4*.2.
    assert result.cash_yield.iloc[0] == pytest.approx(0.016)
    events.loc[1, "dlycumfacshr"] = np.nan
    assert pd.isna(cash_yields(events)[0].cash_yield.iloc[0])


def test_annual_holdings_drift_and_delisting_proceeds_are_reinvested():
    from p22.sector.annual_portfolios import hold_year

    initial = pd.DataFrame({"permno": [1, 2], "mthprevcap": [1.0, 1.0]})
    monthly = pd.DataFrame(
        [
            [1, 1, "2020-01-31", 1.0, 0.0, "N"],
            [2, 2, "2020-01-31", 0.0, 0.0, "N"],
            [1, 1, "2020-02-29", -0.5, 0.0, "A"],
            [2, 2, "2020-02-29", 0.0, 0.0, "N"],
            [2, 2, "2020-03-31", 0.1, 0.0, "N"],
        ],
        columns=["permno", "permco", "date", "mthretx", "cash_yield", "mthdelflg"],
    )
    monthly["date"] = pd.to_datetime(monthly.date)
    monthly["mthret"] = monthly.mthretx
    got = hold_year(initial, monthly, 0.95)
    assert got[0]["price_return"] == pytest.approx(0.5)
    assert got[1]["price_return"] == pytest.approx(-1 / 3)
    assert got[2]["price_return"] == pytest.approx(0.1)
    assert got[2]["market_cap_coverage"] == 1.0


def test_paper_membership_excludes_nonpayers_and_keeps_threshold_ties_together():
    from p22.sector.annual_portfolios import memberships

    january = pd.DataFrame(
        {
            "permno": range(1, 7),
            "permco": range(1, 7),
            "gvkey": list("abcdef"),
            "mthprevcap": 10.0,
            "payout": [0.0, 0.1, 0.2, 0.3, 0.5, 0.8],
            "industry_id": 1,
            "industry_name": "NoDur",
            "paper_eligible": [False, True, True, True, True, True],
        }
    )
    groups = memberships(january, 1)
    assert all(1 not in group.permno.values for _, _, _, group in groups)
    threshold = {label: set(g.permno) for i, _, label, g in groups if i == -2}
    assert 5 in threshold["Above 0.5"] and 5 not in threshold["Below 0.5"]


def test_stationary_bootstrap_includes_short_calendar_runs():
    from p22.sector.estimate import stationary_indices

    years = np.r_[np.arange(1970, 1980), 2000, np.arange(2010, 2020)]
    index = stationary_indices(years, 1000, 5, np.random.default_rng(12))
    assert index.shape == (1000, len(years))
    assert set(np.unique(index)) == set(range(len(years)))
    # An isolated year is represented; after it, sampling must restart rather
    # than always continuing into the next calendar run.
    position = np.where(years == 2000)[0][0]
    after = index[:, 1:][index[:, :-1] == position]
    assert len(set(after)) > 5


def test_prior_calendar_year_selection_uses_latest_close_not_release_date():
    """Annual diagnostic selection ignores release lag but never uses current closes."""
    stocks = pd.DataFrame(
        {
            "permno": [1, 1, 1],
            "date": pd.to_datetime(["2020-01-31", "2020-08-31", "2022-01-31"]),
        }
    )
    accounts = pd.DataFrame(
        {
            "gvkey": ["a"] * 3,
            "datadate": pd.to_datetime(["2019-03-31", "2019-09-30", "2020-06-30"]),
            "available_date": pd.to_datetime(
                ["2020-03-31", "2020-05-31", "2021-01-31"]
            ),
            "ni_sum": [10.0, 10.0, 10.0],
            "dvc_sum": [1.0, 2.0, 3.0],
            "payout": [0.1, 0.2, 0.3],
        }
    )
    links = pd.DataFrame(
        {"gvkey": ["a"], "lpermno": [1], "linkdt": ["2000-01-01"], "linkenddt": [None]}
    )
    got, _ = attach_accounting(stocks, accounts, links, timing="prior_calendar_year")
    assert got.payout.iloc[:2].tolist() == [0.2, 0.2]
    assert got.datadate.iloc[0] == pd.Timestamp("2019-09-30")
    assert got.available_date.iloc[0] > got.formation_date.iloc[0]
    assert pd.isna(got.payout.iloc[2])  # no carry-forward from 2020 into 2022
    accounts.loc[1, "payout"] = np.nan
    got, _ = attach_accounting(stocks, accounts, links, timing="prior_calendar_year")
    assert got.payout.iloc[:2].isna().all()  # don't fall back to an older valid score
