"""Independent checks of the ratio diagnostics and controlled simulation design."""

import json

import numpy as np
import pandas as pd
import pytest

from p22.common import sha256
from p22.sector.er_power import (
    calibrate,
    experiment,
    paired_interval,
    simulate,
    summarize_trials,
)
from p22.sector.er_uncertainty import (
    ARTIFACTS,
    aligned_pairs,
    build,
    configuration,
    diagnostics,
    empirical_caption,
    quantiles,
)
from p22.sector.estimate import coefficients, stationary_indices


def calibration():
    """Known, correlated innovations unrelated to any empirical result."""
    loading = np.array(
        [
            [0.08, 0, 0, 0],
            [0.05, 0.06, 0, 0],
            [-0.02, 0, 0.08, 0],
            [-0.01, 0.01, 0.05, 0.05],
        ]
    )
    return {
        "mean_dp": [-3.5, -3.0],
        "mean_return": [0.06, 0.06],
        "mean_growth": [0.02, 0.02],
        "innovation_covariance": (loading @ loading.T).tolist(),
    }


def small_config():
    cfg = configuration()
    cfg.update(
        diagnostic_draws=31,
        monte_carlo_trials=3,
        simulation_bootstrap_draws=19,
        persistence_grid=[0.8],
        true_er_differences=[0.0, 0.3],
        long_sample_pairs=20,
    )
    return cfg


def annual_fixture():
    """Turn a complete state path into the estimator's annual source format."""
    years = np.arange(1990, 2016)
    values = simulate(calibration(), 0.85, 0.1, years[1:], np.random.default_rng(17))
    rows = []
    for industry in [0, -1]:
        for j, side in enumerate(["Low", "High"]):
            dp = np.r_[values[j, 0, 0], values[j, :, 3]]
            distribution = np.exp(np.r_[0, np.cumsum(values[j, :, 2])])
            for t, year in enumerate(years):
                # A missing annual row removes both adjacent pairs; never bridge it.
                if year == 2000:
                    continue
                rows.append(
                    dict(
                        industry_id=industry,
                        portfolio=side,
                        year=year,
                        segment=1,
                        dp=dp[t],
                        r=0 if t == 0 else values[j, t - 1, 1],
                        real_distribution_unit=distribution[t],
                    )
                )
    return pd.DataFrame(rows)


def test_joint_dgp_satisfies_present_value_identity_and_calendar_mask():
    cal = calibration()
    all_years = np.arange(1973, 2026)
    sparse_years = np.array([1973, 1974, 1988, 2024, 2025])
    full = simulate(cal, 0.9, 0.3, all_years, np.random.default_rng(1))
    sparse = simulate(cal, 0.9, 0.3, sparse_years, np.random.default_rng(1))
    np.testing.assert_array_equal(sparse, full[:, sparse_years - 1973])
    np.testing.assert_array_equal(full[:, 1:, 0], full[:, :-1, 3])
    mu = np.asarray(cal["mean_dp"])[:, None]
    rho = 1 / (1 + np.exp(mu))
    lhs = full[:, :, 1] - full[:, :, 2] + rho * (full[:, :, 3] - mu)
    constant = np.array(cal["mean_return"]) - np.array(cal["mean_growth"])
    np.testing.assert_allclose(lhs, full[:, :, 0] - mu + constant[:, None], atol=1e-14)
    with pytest.raises(ValueError, match="stationary"):
        simulate(cal, 1.0, 0.3, all_years, np.random.default_rng(1))


def test_calibration_matches_independent_ols_and_preserves_covariance():
    values = simulate(calibration(), 0.9, 0.1, np.arange(200), np.random.default_rng(3))
    actual = calibrate(values)
    residual = []
    for j in range(2):
        x = np.column_stack([np.ones(200), values[j, :, 0]])
        y = values[j][:, [3, 1]]
        beta = np.linalg.inv(x.T @ x) @ x.T @ y
        assert actual["observed_persistence"][j] == pytest.approx(beta[1, 0])
        residual.append(y - x @ beta)
    expected = np.cov(
        np.column_stack(
            [residual[0][:, 0], residual[1][:, 0], residual[0][:, 1], residual[1][:, 1]]
        ),
        rowvar=False,
    )
    np.testing.assert_allclose(actual["innovation_covariance"], expected, atol=1e-14)
    assert abs(expected[0, 1]) > 0


def test_known_population_slopes_recover_imposed_er_without_noise():
    x = np.linspace(-4, -2, 41)
    rho = 1 / (1 + np.exp(x.mean()))
    phi, theta = 0.9, 0.65
    br = theta * (1 - rho * phi)
    bg = br + rho * phi - 1
    values = np.column_stack([x, 0.1 + br * x, -0.1 + bg * x, -0.3 + phi * x])
    _, _, _, er, edg = coefficients(values)
    assert er == pytest.approx(theta)
    assert edg == pytest.approx(1 - theta)


def test_common_calendar_and_paired_intervals_keep_all_finite_flagged_draws():
    years, values, inventory = aligned_pairs(annual_fixture())
    assert 2000 not in years and 2001 not in years
    assert inventory.in_common_sample.all()
    cfg = small_config()
    cfg["denominator_warning"] = 10  # Flag every draw without dropping any.
    summary, comparison, draws = diagnostics(years, values, cfg)
    assert summary.near_zero_fraction.eq(1).all()
    assert len(draws) == 4 * cfg["diagnostic_draws"]
    wide = draws[draws.industry_id == 0].pivot(
        index="draw", columns="portfolio", values="ER"
    )
    expected = np.quantile(wide.Low - wide.High, [0.025, 0.975])
    np.testing.assert_allclose(
        comparison.iloc[0][["lower", "upper"]].astype(float), expected
    )
    ix = stationary_indices(years, 19, 5, np.random.default_rng(6))
    a = paired_interval(values[:2], years, cfg, np.random.default_rng(7), ix)
    b = paired_interval(values[:2][::-1], years, cfg, np.random.default_rng(7), ix)
    assert a["lower"] == pytest.approx(-b["upper"])
    assert a["upper"] == pytest.approx(-b["lower"])
    assert a["estimate"] == pytest.approx(-b["estimate"])
    assert quantiles([-1000, 0, 1000, np.nan], 0.95) == pytest.approx((-950, 950, 0.75))


def test_undefined_intervals_and_mcse_are_reported_separately():
    trials = pd.DataFrame(
        {
            "estimate": [0, 0.2, np.nan],
            "lower": [-0.1, 0.1, np.nan],
            "upper": [0.1, 0.3, np.nan],
            "finite_draw_fraction": [1, 1, 0],
            "near_zero_draw_fraction": [0, 0.2, 0],
            "terminal_failure_draw_fraction": [0, 0, 0],
        }
    )
    result = summarize_trials(trials, 0)
    assert result["defined_intervals"] == 2
    assert result["undefined_interval_fraction"] == pytest.approx(1 / 3)
    assert result["rejection_rate"] == 0.5
    assert result["coverage"] == 0.5
    assert result["rejection_mc_se"] == pytest.approx(np.sqrt(0.25 / 2))
    constant = np.ones((2, 10, 4))
    output = paired_interval(
        constant, np.arange(10), small_config(), np.random.default_rng(9)
    )
    assert np.isnan(output["lower"]) and output["finite_draw_fraction"] == 0


def test_seeded_experiment_and_complete_public_data_build(tmp_path):
    cfg = small_config()
    cfg["confidence_level"] = 0.9
    annual = annual_fixture()
    years, values, _ = aligned_pairs(annual)
    a, trials_a, _ = experiment(values[:2], years, cfg)
    b, trials_b, _ = experiment(values[:2], years, cfg)
    pd.testing.assert_frame_equal(a, b)
    pd.testing.assert_frame_equal(trials_a, trials_b)
    assert len(a) == 6 and len(trials_a) == 18
    assert set(a.rate_label) == {"type_I_error", "power"}
    assert a.confidence_level.eq(0.9).all()
    summary, comparison, _ = diagnostics(years, values, cfg)
    assert "90 percent paired interval" in empirical_caption(summary, comparison)
    source, protocol, output = (
        tmp_path / "annual.csv",
        tmp_path / "config.json",
        tmp_path / "output",
    )
    annual.to_csv(source, index=False)
    protocol.write_text(json.dumps(cfg))
    build(source, output, protocol, progress=None)
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["input_sha256"] == sha256(source)
    assert set(manifest["output_sha256"]) == set(ARTIFACTS) - {"manifest.json"}
    for name, digest in manifest["output_sha256"].items():
        assert sha256(output / name) == digest
    html = (output / "index.html").read_text()
    assert "Conditional power and coverage experiment" in html
    assert "not observed market evidence" in html
    assert 'href="simulation_trials.csv"' in html
