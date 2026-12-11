"""Calendar integrity and common-estimator checks without licensed inputs."""

import json

import numpy as np
import pandas as pd
import pytest

from p22 import strip_method_comparison as comparison
from p22.econometrics import regression


def inputs():
    """Deterministic artificial inputs, used only for tests and never published."""
    months = pd.period_range("1996-01", "2025-08", freq="M")
    t = np.arange(len(months))
    dividends = 2 + 0.002 * t + 0.2 * np.sin(t / 6)
    annual = pd.Series(dividends).rolling(12).sum().to_numpy()
    annual[:11] = 24 + 0.002 * t[:11]
    inflation = 0.002 + 0.0005 * np.sin(t / 5)
    price = annual * np.exp(0.1 * np.sin(t / 11) + 1)
    returns = 0.007 + 0.02 * np.cos(t / 8) + 0.005 * np.sin(t / 3)
    reference = pd.DataFrame(
        dict(
            Date=months.to_timestamp("M"),
            Div_a=annual,
            Div_m=dividends,
            Inflation=inflation,
            CPI=100 * np.cumprod(1 + inflation),
            Div_strip_18m=price,
            Div_strip_ret=returns,
            SP_500=2000 + t,
            SP_ret=0.01 + 0.005 * np.cos(t / 10),
        )
    )
    authors = reference.iloc[:324].copy()
    rebuilt = pd.DataFrame(
        dict(
            ym=months.astype(str),
            p18=price * (1 + 0.02 * np.cos(t / 7)),
            strip_ret=returns + 0.001 * np.sin(t / 9),
        )
    )
    reference.loc[324:, "Div_strip_18m"] = rebuilt.p18.iloc[324:]
    reference.loc[324:, "Div_strip_ret"] = rebuilt.strip_ret.iloc[324:]
    return authors, rebuilt, reference


def sources():
    return comparison.prepare_sources(*inputs(), comparison.config())


def test_monthly_rejects_duplicate_and_retains_holes():
    a, _, _ = inputs()
    with pytest.raises(ValueError, match="unique"):
        comparison.monthly(pd.concat([a, a.iloc[[4]]]), "authors")
    m = comparison.monthly(a.drop(index=4), "authors")
    assert len(m) == len(a)
    assert not m.loc["1996-05", "source_row_present"]
    assert np.isnan(m.loc["1996-05", "Div_a"])


def test_month_fields_cannot_silently_disagree():
    a, _, _ = inputs()
    a["ym"] = a.Date.dt.to_period("M").astype(str)
    a.loc[2, "ym"] = "1990-03"
    with pytest.raises(ValueError, match="conflicting month"):
        comparison.monthly(a, "authors")


def test_origin_and_outcome_use_exact_t_plus_one_through_t_plus_twelve():
    frame = sources()["authors_baseline"]
    result = comparison.outcome_ledger(frame).iloc[7]
    span = frame.iloc[8:20]
    assert result.origin_month == "1996-08"
    assert result.outcome_month == "1997-08"
    assert result.predictor == pytest.approx(
        np.log(frame.Div_a.iloc[7] / frame.Div_strip_18m.iloc[7])
    )
    assert result.real_return == pytest.approx(
        np.log1p(span.Div_strip_ret).sum() - np.log1p(span.Inflation).sum()
    )
    assert result.real_dividend_growth == pytest.approx(
        np.log(frame.Div_a.iloc[19] / frame.Div_a.iloc[7])
        - np.log1p(span.Inflation).sum()
    )
    assert len(comparison.outcome_ledger(frame)) == len(frame) - 12


def test_missing_calendar_month_invalidates_every_crossing_window():
    frame = sources()["authors_baseline"].drop(pd.Period("2000-06", "M"))
    ledger = comparison.outcome_ledger(frame).set_index("origin_month")
    assert not ledger.loc["1999-06":"2000-06", "eligible"].any()
    assert ledger.loc["1999-05", "eligible"]
    assert ledger.loc["2000-07", "eligible"]
    assert ledger.loc["1999-06":"2000-06", "missing_source_month"].all()


def test_missing_return_or_level_is_not_hidden_by_endpoint_growth():
    frame = sources()["authors_baseline"]
    frame.loc["2000-06", "Div_a"] = np.nan
    ledger = comparison.outcome_ledger(frame).set_index("origin_month")
    assert not ledger.loc["1999-06":"2000-06", "eligible"].any()
    frame = sources()["authors_baseline"]
    frame.loc["2000-06", "Div_strip_ret"] = np.nan
    ledger = comparison.outcome_ledger(frame).set_index("origin_month")
    assert not ledger.loc["1999-06":"2000-05", "eligible"].any()
    assert ledger.loc["2000-06", "eligible"]  # Return at origin is not an outcome.


def test_trailing_dividends_cross_year_boundary_and_retain_missing_months():
    a, b, ref = inputs()
    prepared = comparison.prepare_sources(a, b, ref, comparison.config())
    frame = prepared["hybrid_extended"]
    assert frame.loc["2023-01", "Div_a"] == pytest.approx(ref.Div_m.iloc[313:325].sum())
    ref.loc[ref.Date == pd.Timestamp("2023-01-31"), "Div_m"] = np.nan
    frame = comparison.prepare_sources(a, b, ref, comparison.config())[
        "hybrid_extended"
    ]
    assert frame.loc["2023-01":"2023-12", "Div_a"].isna().all()
    assert np.isfinite(frame.loc["2024-01", "Div_a"])
    ref = inputs()[2]
    ref.loc[324, "Div_a"] += 0.5
    with pytest.raises(ValueError, match="trailing 12-month"):
        comparison.prepare_sources(a, b, ref, comparison.config())


def test_reference_validation_rejects_vintages_and_inconsistent_cpi():
    a, b, ref = inputs()
    ref.loc[50, "Inflation"] += 0.001
    with pytest.raises(ValueError, match="Historical reference"):
        comparison.prepare_sources(a, b, ref, comparison.config())
    a, b, ref = inputs()
    ref.loc[330, "CPI"] *= 1.1
    with pytest.raises(ValueError, match="CPI and decimal"):
        comparison.prepare_sources(a, b, ref, comparison.config())
    a, b, ref = inputs()
    ref.loc[330, "Div_strip_ret"] += 0.001
    with pytest.raises(ValueError, match="Post-paper reference"):
        comparison.prepare_sources(a, b, ref, comparison.config())


def test_cpi_units_do_not_change_estimates_when_scale_is_consistent():
    a, b, ref = inputs()
    expected = comparison.compare(
        comparison.prepare_sources(a, b, ref, comparison.config()), comparison.config()
    )[0]
    a.CPI *= 10
    ref.CPI *= 10
    actual = comparison.compare(
        comparison.prepare_sources(a, b, ref, comparison.config()), comparison.config()
    )[0]
    pd.testing.assert_frame_equal(actual, expected)


def test_calendar_hac_matches_authors_estimator_on_complete_months():
    t = np.arange(90)
    p = np.sin(t / 7) + t / 300
    y = 0.4 + 0.8 * p + np.cos(t / 3)
    actual = comparison.calendar_regression(y, p, t + 400, 12)
    expected = regression(y, p, 12)
    np.testing.assert_allclose(actual.beta, expected.beta, rtol=1e-12)
    np.testing.assert_allclose(actual.stderr, expected.stderr, rtol=1e-12)
    np.testing.assert_allclose(actual.tstat, expected.tstat, rtol=1e-12)


def test_gap_hac_uses_calendar_distance_not_surviving_row_distance():
    dates = np.array([0, 1, 2, 4, 5, 10, 11, 12, 15, 16, 17, 18, 20])
    p = np.sin(dates / 4)
    y = 2 + p + np.cos(dates / 2)
    fit = comparison.calendar_regression(y, p, dates, 3)
    x = np.column_stack([np.ones(len(p)), p])
    score = x * fit.residual[:, None]
    meat = np.zeros((2, 2))
    for i in range(len(dates)):
        for j in range(len(dates)):
            distance = abs(dates[i] - dates[j])
            if distance <= 3:
                meat += (1 - distance / 4) * np.outer(score[i], score[j])
    bread = np.linalg.inv(x.T @ x)
    np.testing.assert_allclose(fit.stderr, np.sqrt(np.diag(bread @ meat @ bread)))
    assert not np.allclose(fit.stderr, regression(y, p, 3).stderr)


def test_complete_series_matches_existing_strip_table_two(monkeypatch, tmp_path):
    from p22 import strips

    frame = sources()["authors_baseline"]
    tables = {}
    monkeypatch.setattr(
        strips, "save_table", lambda n, values, *args: tables.update({n: values})
    )
    strips.calculate(frame.reset_index(drop=True), tmp_path)
    estimate = comparison.estimate(
        comparison.outcome_ledger(frame), comparison.config()
    )
    expected = tables[2][:8, 1]
    actual = [
        estimate[k]
        for k in [
            "return_slope",
            "return_t",
            "return_t_nonoverlap",
            "return_r2",
            "growth_slope",
            "growth_t",
            "growth_t_nonoverlap",
            "growth_r2",
        ]
    ]
    np.testing.assert_allclose(actual, expected, atol=1e-10, rtol=1e-10)
    assert estimate["ER"] == pytest.approx(tables[2][12, 1])
    assert estimate["EDG"] == pytest.approx(tables[2][14, 1])


def test_common_windows_are_identical_for_each_method_contrast_and_nested():
    a, b, ref = inputs()
    b.loc[70, "p18"] = np.nan
    prepared = comparison.prepare_sources(a, b, ref, comparison.config())
    estimates, contrasts, coverage, audit, checks = comparison.compare(
        prepared, comparison.config()
    )
    assert checks.passed.all()
    common = {
        k: set(v.loc[v.in_common_sample, "outcome_month"])
        for k, v in audit.groupby("variant")
    }
    assert common["authors_baseline"] == common["rebuilt_baseline"]
    assert common["hybrid_extended"] == common["rebuilt_extended"]
    assert common["authors_baseline"] < common["rebuilt_extended"]
    assert "2002-11" not in common["authors_baseline"]
    own = estimates[estimates["sample"] == "own"].set_index("variant")
    assert (
        own.loc["authors_baseline", "n_obs"] == own.loc["rebuilt_baseline", "n_obs"] + 1
    )
    for stat in ["ER", "EDG"]:
        values = contrasts[contrasts.statistic == stat].set_index("contrast").difference
        assert values.iloc[:3].sum() == pytest.approx(values.loc["combined_change"])
    assert (
        coverage.set_index("variant").loc["rebuilt_baseline", "missing_strip_prices"]
        == 1
    )


def test_build_exports_aggregate_outputs_and_provenance(tmp_path):
    paths = []
    for name, frame in zip(["authors", "rebuilt", "reference"], inputs()):
        path = tmp_path / f"{name}.parquet"
        frame.to_parquet(path, index=False)
        paths.append(path)
    output = tmp_path / "out"
    estimates = comparison.build(*paths, directory=output)
    assert len(estimates) == 8
    assert all((output / name).is_file() for name in comparison.ARTIFACTS)
    audit = pd.read_csv(output / "window_audit.csv")
    assert not {
        "predictor",
        "real_return",
        "real_dividend_growth",
        "Div_a",
        "Div_strip_18m",
    } & set(audit)
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["endpoints"]["rebuilt_extended"]["last"] == "2025-08"
    assert set(manifest["input_hashes"]) == {"authors", "rebuilt", "reference"}
    assert "not causal" in (output / "index.html").read_text()


def test_invalid_config_cannot_change_lags_in_a_direct_run(tmp_path):
    cfg = comparison.config()
    cfg["hac_monthly_lags"] = 2
    path = tmp_path / "cfg.json"
    path.write_text(json.dumps(cfg))
    with pytest.raises(ValueError, match="lag conventions"):
        comparison.build(config_path=path)
