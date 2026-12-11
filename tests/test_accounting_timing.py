"""Accounting timing boundaries and genuinely matched forecast histories."""

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from p22.sector.features import accounting_features, attach_accounting
from p22.sector.forecast import MODELS

TIMING_KEYS = ["industry_id", "portfolio", "origin_year", "target_year"]
FORECAST_KEYS = ["scope_id", "scope_portfolio", *TIMING_KEYS, "model"]
FORECAST_CFG = {
    "evaluation_start": 1998,
    "evaluation_end": 2008,
    "minimum_training_pairs": 6,
    "bootstrap_block_years": 3,
    "bootstrap_draws": 20,
    "bootstrap_seed": 17,
    "interval_level": 0.95,
}


def links():
    return pd.DataFrame(
        {
            "gvkey": ["A"],
            "lpermno": [101],
            "linkdt": ["1980-01-01"],
            "linkenddt": [None],
        }
    )


def stocks(dates):
    return pd.DataFrame({"permno": 101, "date": pd.to_datetime(dates)})


def account_records(records):
    """Direct signal fixtures isolate the attachment rule from rolling inputs."""
    frame = pd.DataFrame(records, columns=["datadate", "available_date", "payout"])
    frame["gvkey"] = "A"
    frame["datadate"] = pd.to_datetime(frame.datadate)
    frame["available_date"] = pd.to_datetime(frame.available_date)
    frame["ni_sum"] = 100.0
    frame["dvc_sum"] = frame.payout * frame.ni_sum
    return frame


@pytest.mark.parametrize(
    "pdate,fdate,cutoff",
    [
        ("2001-05-31", "2001-04-30", "2001-06-30"),
        ("2001-07-31", "2001-06-30", "2001-07-31"),
        ("2001-07-31", "2001-08-31", "2001-08-31"),
    ],
)
def test_release_maximum_is_available_exactly_at_formation_cutoff(pdate, fdate, cutoff):
    raw = pd.DataFrame(
        {
            "gvkey": ["A"],
            "fyear": [2000],
            "datadate": ["2000-12-31"],
            "pdate": [pdate],
            "fdate": [fdate],
            "ni": [10.0],
            "dvc": [2.0],
        }
    )
    cfg = {
        "retrieval_cutoff": "2005-12-31",
        "payout_window_years": 1,
        "accounting_lag_months": 6,
    }
    accounts, _ = accounting_features(raw, cfg)
    cutoff = pd.Timestamp(cutoff)
    assert accounts.available_date.iloc[0] == cutoff
    # Stock-month labels are one month after the actual formation boundary.
    result, ambiguous = attach_accounting(
        stocks([cutoff, cutoff + pd.offsets.MonthEnd(1)]), accounts, links()
    )
    result = result.sort_values("date")
    assert ambiguous == 0
    assert pd.isna(result.payout.iloc[0])
    assert result.formation_date.iloc[1] == cutoff
    assert result.payout.iloc[1] == pytest.approx(0.2)


def test_delayed_old_release_cannot_replace_newer_available_fiscal_period():
    accounts = account_records(
        [
            ("2000-12-31", "2002-04-30", 0.1),
            ("2001-12-31", "2002-03-31", 0.7),
        ]
    )
    result, _ = attach_accounting(
        stocks(["2002-03-31", "2002-04-30", "2002-05-31"]), accounts, links()
    )
    result = result.sort_values("date")
    assert pd.isna(result.payout.iloc[0])
    assert result.payout.iloc[1:].tolist() == [0.7, 0.7]
    assert result.datadate.iloc[1:].eq(pd.Timestamp("2001-12-31")).all()


def test_trailing_signal_waits_for_every_constituent_release_without_cross_issuer_leakage():
    raw = pd.DataFrame(
        {
            "gvkey": ["A", "A", "B", "B"],
            "fyear": [1999, 2000, 1999, 2000],
            "datadate": ["1999-12-31", "2000-12-31"] * 2,
            "pdate": ["2002-03-31", "2001-03-31", "2000-03-31", "2001-03-31"],
            "fdate": [None] * 4,
            "ni": [10.0, 20.0, 30.0, 40.0],
            "dvc": [1.0, 5.0, 2.0, 5.0],
        }
    )
    original = raw.copy(deep=True)
    cfg = {
        "retrieval_cutoff": "2005-12-31",
        "payout_window_years": 2,
        "accounting_lag_months": 6,
    }
    result, _ = accounting_features(raw, cfg)
    terminal = result[result.fyear == 2000].set_index("gvkey")
    assert terminal.loc["A", "available_date"] == pd.Timestamp("2002-03-31")
    assert terminal.loc["B", "available_date"] == pd.Timestamp("2001-06-30")
    assert terminal.loc["A", "payout"] == pytest.approx(6 / 30)
    attached, _ = attach_accounting(
        stocks(["2002-03-31", "2002-04-30"]), result, links()
    )
    attached = attached.sort_values("date")
    assert pd.isna(attached.payout.iloc[0])
    assert attached.payout.iloc[1] == pytest.approx(6 / 30)
    assert_frame_equal(raw, original)


def test_prior_calendar_baseline_still_chooses_latest_prior_year_close_ignoring_release():
    accounts = account_records(
        [
            ("2000-12-31", "2001-06-30", 0.1),
            ("2001-06-30", "2025-01-31", 0.4),
            ("2001-12-31", "2025-01-31", 0.9),
        ]
    )
    source_stocks = stocks(["2002-01-31", "2002-07-31", "2003-01-31"])
    originals = [frame.copy(deep=True) for frame in [accounts, source_stocks]]
    result, ambiguous = attach_accounting(
        source_stocks, accounts, links(), timing="prior_calendar_year"
    )
    result = result.sort_values("date")
    assert ambiguous == 0
    assert result.payout.iloc[:2].tolist() == [0.9, 0.9]
    assert result.datadate.iloc[:2].eq(pd.Timestamp("2001-12-31")).all()
    assert pd.isna(result.payout.iloc[2])
    for frame, original in zip([accounts, source_stocks], originals):
        assert_frame_equal(frame, original)


def forecast_features():
    """Independent feature variation keeps every ordinary design full rank."""
    rng = np.random.default_rng(127)
    rows = []
    for industry in [1, 2]:
        for portfolio in ["Low", "High"]:
            for year in range(1990, 2009):
                dp = rng.normal(-3.5, 0.25)
                payout = rng.uniform(0.1, 0.9)
                rows.append(
                    {
                        "industry_id": industry,
                        "industry_name": f"Industry {industry}",
                        "portfolio": portfolio,
                        "origin_year": year - 1,
                        "target_year": year,
                        "dp": dp,
                        "payout": payout,
                        "r_next": 0.1 * dp + 0.3 * payout + rng.normal(0, 0.1),
                    }
                )
    return pd.DataFrame(rows)


def test_alignment_intersects_individual_training_pairs_and_preserves_mode_values():
    from p22.sector.accounting_timing import align_features

    data = forecast_features()
    prior = data.drop(index=0).reset_index(drop=True)
    available = (
        data.drop(index=40).sample(frac=1, random_state=31).reset_index(drop=True)
    )
    available["industry_name"] = available.industry_name + " revised label"
    available["dp"] += 0.25
    available["r_next"] += 0.04
    modes = {"prior_calendar_year": prior, "reporting_availability": available}
    originals = {name: frame.copy(deep=True) for name, frame in modes.items()}
    aligned = align_features(modes)
    expected_keys = set(map(tuple, prior[TIMING_KEYS].to_numpy())) & set(
        map(tuple, available[TIMING_KEYS].to_numpy())
    )
    assert len(expected_keys) == len(data) - 2
    for name, frame in aligned.items():
        assert set(map(tuple, frame[TIMING_KEYS].to_numpy())) == expected_keys
        expected = modes[name].set_index(TIMING_KEYS).sort_index()
        got = frame.set_index(TIMING_KEYS).sort_index()
        assert_frame_equal(got, expected.loc[got.index], check_like=True)
        assert_frame_equal(modes[name], originals[name])


def test_future_outcome_perturbations_do_not_change_earlier_fitted_forecasts():
    from p22.sector.accounting_timing import run_forecasts

    data = forecast_features()
    ledger, _ = run_forecasts(data, FORECAST_CFG)
    changed = data.copy(deep=True)
    changed.loc[changed.target_year >= 2004, "r_next"] += 10.0
    altered, _ = run_forecasts(changed, FORECAST_CFG)
    original_predictions = ledger.set_index(FORECAST_KEYS).forecast.sort_index()
    altered_predictions = altered.set_index(FORECAST_KEYS).forecast.sort_index()
    early = original_predictions.index.get_level_values("target_year") <= 2004
    pd.testing.assert_series_equal(
        original_predictions[early], altered_predictions[early]
    )
    late_mean = ledger[
        (ledger.target_year == 2005) & (ledger.model == "Historical mean")
    ]
    changed_mean = altered[
        (altered.target_year == 2005) & (altered.model == "Historical mean")
    ]
    assert not np.allclose(late_mean.forecast, changed_mean.forecast)
    assert (ledger.train_end < ledger.target_year).all()


def test_rank_deficient_scope_years_are_audited_and_never_publish_partial_model_sets():
    from p22.sector.accounting_timing import run_forecasts

    data = forecast_features()
    data.loc[(data.industry_id == 1) & (data.portfolio == "Low"), "payout"] = 0.5
    ledger, audit = run_forecasts(data, FORECAST_CFG)
    rejected = ledger[(ledger.scope_id == 1) & (ledger.scope_portfolio == "Low")]
    assert rejected.empty
    skipped = audit[(audit.scope_id == 1) & (audit.scope_portfolio == "Low")]
    assert set(skipped.target_year) == set(range(1998, 2009))
    assert skipped.status.str.contains("rank", case=False).all()
    assert not ledger.empty
    observed_models = ledger.groupby(
        ["scope_id", "scope_portfolio", *TIMING_KEYS]
    ).model.agg(set)
    assert observed_models.map(lambda found: found == set(MODELS)).all()


def test_common_ledgers_match_pooled_sleeves_and_drop_entire_incomplete_model_family():
    from p22.sector.accounting_timing import common_ledgers, run_forecasts

    original, _ = run_forecasts(forecast_features(), FORECAST_CFG)
    changed = original.copy(deep=True)
    missing_model = (
        (changed.scope_id == -99)
        & (changed.industry_id == 1)
        & (changed.portfolio == "Low")
        & (changed.target_year == 2000)
        & (changed.model == "Payout interaction")
    )
    missing_scope = (
        (changed.scope_id == 2)
        & (changed.scope_portfolio == "High")
        & (changed.target_year == 2001)
    )
    changed = changed[~(missing_model | missing_scope)].copy()
    changed["actual"] += 0.03
    changed["error"] += 0.03
    frames = {"prior_calendar_year": original, "reporting_availability": changed}
    aligned = common_ledgers(frames)
    a = aligned["prior_calendar_year"].set_index(FORECAST_KEYS).sort_index()
    b = aligned["reporting_availability"].set_index(FORECAST_KEYS).sort_index()
    assert a.index.equals(b.index)
    assert len(a) == len(original) - 2 * len(MODELS)
    assert np.allclose(b.actual - a.actual, 0.03)
    pooled_target = aligned["prior_calendar_year"]
    pooled_target = pooled_target[
        (pooled_target.scope_id == -99) & (pooled_target.target_year == 2000)
    ]
    assert len(pooled_target) == 3 * len(MODELS)
    assert not (
        (pooled_target.industry_id == 1) & (pooled_target.portfolio == "Low")
    ).any()
    groups = pooled_target.groupby(["industry_id", "portfolio"]).model.agg(set)
    assert groups.map(lambda found: found == set(MODELS)).all()


def test_alignment_rejects_duplicate_feature_or_evaluation_keys():
    from p22.sector.accounting_timing import (
        align_features,
        common_ledgers,
        run_forecasts,
    )

    data = forecast_features()
    duplicated = pd.concat([data, data.iloc[:1]], ignore_index=True)
    with pytest.raises(ValueError, match="Duplicate"):
        align_features(
            {"prior_calendar_year": data, "reporting_availability": duplicated}
        )
    ledger, _ = run_forecasts(data, FORECAST_CFG)
    duplicated = pd.concat([ledger, ledger.iloc[:1]], ignore_index=True)
    with pytest.raises(ValueError, match="Duplicate"):
        common_ledgers(
            {"prior_calendar_year": ledger, "reporting_availability": duplicated}
        )
