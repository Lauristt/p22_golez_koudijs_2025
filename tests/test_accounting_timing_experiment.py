"""Synthetic experiment checks; fixtures are never published as empirical results."""

import copy
import json

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from p22.sector import accounting_timing as timing


@pytest.fixture
def cfg():
    return dict(
        minimum_regression_pairs=10,
        bootstrap_draws=80,
        bootstrap_block_years=4,
        bootstrap_seed=11,
        denominator_warning=0.05,
        minimum_firms_per_side=1,
        accounting_timing="prior_calendar_year",
    )


@pytest.fixture
def annual():
    rng = np.random.default_rng(4321)
    rows = []
    for industry in [-1, 0, 1, 2]:
        for side, label in enumerate(["Low", "High"]):
            n = 40
            dp = -3.4 + rng.normal(0, 0.25, n)
            payout = 0.2 + 0.3 * side + rng.uniform(0, 0.1, n)
            returns = (
                0.03 + (0.2 + 0.1 * side) * np.roll(dp + 3.4, 1) + rng.normal(0, 0.1, n)
            )
            distribution = np.exp(np.cumsum(rng.normal(0.025, 0.08, n)))
            for j, year in enumerate(range(1970, 2010)):
                rows.append(
                    dict(
                        industry_id=industry,
                        industry_name=f"Industry {industry}",
                        portfolio=label,
                        year=year,
                        segment=1,
                        dp=dp[j],
                        r=returns[j],
                        real_distribution_unit=distribution[j],
                        payout_ratio=payout[j],
                    )
                )
    return pd.DataFrame(rows)


def test_identical_modes_have_exact_zero_paired_changes(annual, cfg):
    modes = {mode: annual.copy() for mode in timing.MODES}
    _, er = timing.er_comparisons(modes, cfg)
    _, slopes = timing.slope_comparisons(modes, cfg)
    for result in [er, slopes]:
        assert result.status.eq("ok").all()
        assert np.allclose(result[["change", "lower", "upper"]], 0)


def test_swapping_modes_negates_paired_contrast_and_interval(annual, cfg):
    changed = annual.copy()
    changed.loc[changed.portfolio == "Low", "r"] *= 1.3
    for function in [timing.er_comparisons, timing.slope_comparisons]:
        _, forward = function(dict(zip(timing.MODES, [annual, changed])), cfg)
        _, reverse = function(dict(zip(timing.MODES, [changed, annual])), cfg)
        np.testing.assert_allclose(forward.change, -reverse.change)
        np.testing.assert_allclose(forward.lower, -reverse.upper)
        np.testing.assert_allclose(forward.upper, -reverse.lower)


def test_shared_missing_years_are_reported_and_pairs_do_not_bridge_gap(annual, cfg):
    gapped = annual[annual.year != 1988].copy()
    altered = gapped[
        ~(
            (gapped.industry_id == -1)
            & (gapped.portfolio == "Low")
            & (gapped.year == 1995)
        )
    ]
    er, change = timing.er_comparisons(dict(zip(timing.MODES, [gapped, altered])), cfg)
    common = er[er["sample"] == "Common across timing modes"]
    assert common.years.nunique() == 1
    for row in common.itertuples():
        assert {"1988", "1989", "1995", "1996"}.issubset(row.missing_years.split(";"))
        assert not {"1988", "1989", "1995", "1996"} & set(row.years.split(";"))
    assert change.n_years.nunique() == 1
    slopes, _ = timing.slope_comparisons(
        dict(zip(timing.MODES, [gapped, altered])), cfg
    )
    common_slope = slopes[slopes["sample"] == "Common across timing modes"]
    assert common_slope.missing_years.str.contains("1988;1989").all()


def test_insufficient_shared_samples_are_explicit(annual, cfg):
    shortened = annual[annual.year >= 2005]
    modes = dict(zip(timing.MODES, [annual, shortened]))
    er, changes = timing.er_comparisons(modes, cfg)
    assert changes.status.eq("insufficient_observations").all()
    assert (
        er.loc[er["sample"] == "Within-mode common years", "status"]
        .isin(["ok", "insufficient_observations"])
        .all()
    )
    _, slopes = timing.slope_comparisons(modes, cfg)
    assert slopes.status.eq("insufficient_observations").all()


def test_missing_licensed_inputs_fail_without_public_output(tmp_path):
    output, private = tmp_path / "public", tmp_path / "private"
    with pytest.raises(FileNotFoundError, match="No empirical results were generated"):
        timing.build(
            inputs=tmp_path / "inputs",
            source=tmp_path / "cache",
            private=private,
            output=output,
        )
    assert not output.exists()
    assert not private.exists()


def test_output_isolation_rejects_sources_baseline_and_nonowned_directory(tmp_path):
    inputs, source, private = [tmp_path / p for p in ["inputs", "source", "private"]]
    with pytest.raises(ValueError, match="disjoint"):
        timing.validate_paths(inputs, source, private, source / "results")
    with pytest.raises(ValueError, match="Private"):
        timing.validate_paths(
            inputs, source, timing.RESULTS / "private", tmp_path / "public"
        )
    output = tmp_path / "baseline"
    output.mkdir()
    sentinel = output / "manifest.json"
    sentinel.write_text('{"baseline":true}')
    with pytest.raises(ValueError, match="not owned"):
        timing.validate_paths(inputs, source, private, output)
    assert sentinel.read_text() == '{"baseline":true}'


def test_symlink_into_source_is_rejected(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(source, target_is_directory=True)
    with pytest.raises(ValueError, match="disjoint"):
        timing.validate_paths(
            tmp_path / "inputs", source, tmp_path / "private", alias / "results"
        )


def test_build_routes_both_modes_in_isolation_and_only_publishes_aggregates(
    tmp_path, monkeypatch, annual, cfg
):
    """Builders are test doubles; actual estimation, alignment and publication run."""
    inputs, source, private, output = [
        tmp_path / p for p in ["inputs", "source", "private", "public"]
    ]
    for path in timing.required_inputs(inputs, source):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("synthetic-test-source")
    baseline = tmp_path / "baseline.csv"
    baseline.write_text("unchanged baseline")
    original_sources = {
        p: p.read_bytes() for p in timing.required_inputs(inputs, source)
    }
    cfg_before = copy.deepcopy(cfg)
    calls = []
    stocks = pd.DataFrame(
        dict(
            date=pd.to_datetime(["2000-01-31", "2000-01-31"]),
            gvkey=["private_issuer_a", "private_issuer_b"],
            paper_eligible=[True, True],
            available_date=pd.to_datetime(["1999-06-30"] * 2),
            formation_date=pd.to_datetime(["1999-12-31"] * 2),
            payout=[0.2, 0.7],
            mthprevcap=[10.0, 20.0],
            industry_id=[1, 1],
            industry_name=["Industry 1"] * 2,
        )
    )

    def feature_build(**kwargs):
        calls.append(kwargs)
        kwargs["results"].mkdir(parents=True)
        stocks.to_parquet(kwargs["stock_output"], index=False)

    def portfolio_build(**kwargs):
        assert kwargs["stock_path"].parent == kwargs["results"]
        assert kwargs["accounting_path"] == source / "accounting.parquet"
        annual.to_csv(kwargs["results"] / "annual.csv", index=False)

    monkeypatch.setattr(timing.features, "build", feature_build)
    monkeypatch.setattr(timing.annual_portfolios, "build", portfolio_build)
    monkeypatch.setattr(timing, "config", lambda: cfg)
    forecast_cfg = dict(
        evaluation_start=1995,
        evaluation_end=2009,
        minimum_training_pairs=10,
        bootstrap_draws=20,
        bootstrap_block_years=4,
        bootstrap_seed=11,
        interval_level=0.95,
    )
    monkeypatch.setattr(timing.forecast, "load_config", lambda: forecast_cfg)
    result = timing.build(inputs=inputs, source=source, private=private, output=output)
    assert result == output
    assert cfg == cfg_before
    assert baseline.read_text() == "unchanged baseline"
    assert all(p.read_bytes() == content for p, content in original_sources.items())
    assert [c["cfg"]["accounting_timing"] for c in calls] == list(timing.MODES)
    assert all(c["stock_output"].is_relative_to(private) for c in calls)
    assert all((output / name).is_file() for name in timing.ARTIFACTS)
    for path in output.glob("*.csv"):
        assert not {"gvkey", "permno", "ni", "dvc", "datadate"} & set(
            pd.read_csv(path).columns
        )
        assert "private_issuer" not in path.read_text()
    ledger = pd.read_csv(output / "forecast_ledger.csv")
    common = ledger[ledger["sample"] == "Common training and evaluation keys"]
    left, right = [common[common["mode"] == m] for m in timing.MODES]
    assert_frame_equal(
        left[timing.LEDGER_KEYS].reset_index(drop=True),
        right[timing.LEDGER_KEYS].reset_index(drop=True),
    )
    assert (ledger.train_end < ledger.target_year).all()
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["experiment"] == "accounting_timing"
    assert len(manifest["source_hashes"]) == 8
    timing.validate_paths(inputs, source, private, output)
