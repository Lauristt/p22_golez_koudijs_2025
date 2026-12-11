"""Conditional finite-sample experiments for the Low-minus-High ER estimator.

This is a controlled joint AR(1) experiment, not an estimated structural model.
The full calendar state path is simulated before an observation mask is applied.
The return/growth slopes impose known population ER and EDG, while a joint
innovation covariance calibrated on observed pairs retains common shocks.
"""

import numpy as np
import pandas as pd

from .estimate import coefficients, stationary_indices


def calibrate(values):
    """Calibrate means and [u_L, u_H, e_L, e_H] covariance on aligned pairs.

    ``values`` has shape (2, n_pairs, 4), ordered Low/High and x/r/g/next_dp.
    Estimated persistence is reported only. The simulation uses its declared
    stationary persistence grid, never a silently clipped fitted coefficient.
    """
    values = np.asarray(values, dtype=float)
    if values.ndim != 3 or values.shape[0] != 2 or values.shape[2] != 4:
        raise ValueError("Expected two aligned portfolios with x/r/g/next_dp")
    if values.shape[1] < 8 or not np.isfinite(values).all():
        raise ValueError(
            "Calibration needs at least eight complete paired observations"
        )
    residuals, persistence = [], []
    for v in values:
        design = np.column_stack([np.ones(len(v)), v[:, 0]])
        if np.linalg.matrix_rank(design) != 2:
            raise ValueError("Calibration predictor is constant")
        betas = np.linalg.lstsq(design, v[:, [3, 1]], rcond=None)[0]
        residuals.append(v[:, [3, 1]] - design @ betas)
        persistence.append(float(betas[1, 0]))
    innovations = np.column_stack(
        [residuals[0][:, 0], residuals[1][:, 0], residuals[0][:, 1], residuals[1][:, 1]]
    )
    covariance = np.cov(innovations, rowvar=False, ddof=1)
    if np.linalg.eigvalsh(covariance).min() < -1e-10:
        raise ValueError("Innovation covariance is not positive semidefinite")
    return {
        "mean_dp": values[:, :, 0].mean(axis=1).tolist(),
        "mean_return": values[:, :, 1].mean(axis=1).tolist(),
        "mean_growth": values[:, :, 2].mean(axis=1).tolist(),
        "observed_persistence": persistence,
        "innovation_order": ["dp_low", "dp_high", "return_low", "return_high"],
        "innovation_covariance": covariance.tolist(),
        "calibration_pairs": int(values.shape[1]),
    }


def simulate(calibration, persistence, difference, years, rng, average_er=0.5):
    """Generate one joint calendar path and retain only requested outcome years.

    For centered dp z, r = a_r + b_r*z + e and
    g = a_g + b_g*z + e + rho*u, where z_next = phi*z + u.
    Thus r-g+rho*z_next = z+a_r-a_g for every simulated observation;
    population ER is theta and EDG is 1-theta. Sample rho is re-estimated later.
    """
    years = np.asarray(years, dtype=int)
    if len(years) < 2 or np.any(np.diff(years) <= 0):
        raise ValueError("Simulation outcome years must be unique and increasing")
    phi = np.broadcast_to(np.asarray(persistence, dtype=float), (2,))
    if np.any(abs(phi) >= 1):
        raise ValueError("The declared stationary DGP requires abs(phi) < 1")
    mu = np.asarray(calibration["mean_dp"])
    rho = 1 / (1 + np.exp(mu))
    theta = average_er + np.array([difference, -difference]) / 2
    br = theta * (1 - rho * phi)
    bg = br + rho * phi - 1
    sigma = np.asarray(calibration["innovation_covariance"])
    stationary_cov = sigma[:2, :2] / (1 - phi[:, None] * phi[None, :])
    z = rng.multivariate_normal(np.zeros(2), stationary_cov, check_valid="raise")
    full_years = np.arange(years[0], years[-1] + 1)
    shocks = rng.multivariate_normal(
        np.zeros(4), sigma, size=len(full_years), check_valid="raise"
    )
    out = np.empty((2, len(full_years), 4))
    ar = np.asarray(calibration["mean_return"])
    ag = np.asarray(calibration["mean_growth"])
    for t, shock in enumerate(shocks):
        u, e = shock[:2], shock[2:]
        next_z = phi * z + u
        out[:, t, 0] = mu + z
        out[:, t, 1] = ar + br * z + e
        out[:, t, 2] = ag + bg * z + e + rho * u
        out[:, t, 3] = mu + next_z
        z = next_z
    return out[:, years - years[0], :]


def paired_interval(values, years, cfg, rng, indices=None):
    """Refit every coefficient and rho in paired calendar-aware bootstrap draws.

    Finite estimates remain included even with a near-zero denominator or failed
    terminal condition. Undefined draws and intervals are reported, never trimmed
    to make intervals shorter. An entirely undefined interval returns NaNs.
    """
    if indices is None:
        indices = stationary_indices(
            years,
            cfg["simulation_bootstrap_draws"],
            cfg["bootstrap_block_years"],
            rng,
        )
    b, rho, denominator, er, _ = coefficients(values)
    bb, rr, dd, ee, _ = coefficients(values[:, indices, :])
    differences = ee[0] - ee[1]
    finite = np.isfinite(differences)
    alpha = (1 - cfg["confidence_level"]) / 2
    limits = (
        np.quantile(differences[finite], [alpha, 1 - alpha])
        if finite.any()
        else [np.nan, np.nan]
    )
    return {
        "estimate": float(er[0] - er[1]),
        "lower": float(limits[0]),
        "upper": float(limits[1]),
        "finite_draw_fraction": float(finite.mean()),
        "near_zero_draw_fraction": float(
            np.any(abs(dd) < cfg["denominator_warning"], axis=0).mean()
        ),
        "terminal_failure_draw_fraction": float(
            np.any(abs(rr * bb[..., 2]) >= 1, axis=0).mean()
        ),
        "point_near_zero": bool(np.any(abs(denominator) < cfg["denominator_warning"])),
        "point_terminal_failure": bool(np.any(abs(rho * b[..., 2]) >= 1)),
    }


def rate_and_se(indicator):
    """Binomial Monte Carlo standard error conditional on the supplied trials."""
    indicator = np.asarray(indicator, dtype=bool)
    if not len(indicator):
        return np.nan, np.nan
    rate = float(indicator.mean())
    return rate, float(np.sqrt(rate * (1 - rate) / len(indicator)))


def summarize_trials(trials, truth):
    """Keep undefined intervals separate; rates use defined intervals only."""
    defined = np.isfinite(trials.lower) & np.isfinite(trials.upper)
    usable = trials[defined]
    reject = (usable.lower > 0) | (usable.upper < 0)
    cover = (usable.lower <= truth) & (usable.upper >= truth)
    rejection, rejection_se = rate_and_se(reject)
    coverage, coverage_se = rate_and_se(cover)
    undefined, undefined_se = rate_and_se(~defined)
    error = trials.estimate.to_numpy(float) - truth
    error = error[np.isfinite(error)]
    width = usable.upper - usable.lower
    return {
        "trials": len(trials),
        "defined_intervals": int(defined.sum()),
        "undefined_interval_fraction": undefined,
        "undefined_interval_mc_se": undefined_se,
        "finite_estimate_fraction": float(np.isfinite(trials.estimate).mean()),
        "rejection_rate": rejection,
        "rejection_mc_se": rejection_se,
        "rate_label": "type_I_error" if truth == 0 else "power",
        "coverage": coverage,
        "coverage_mc_se": coverage_se,
        "median_interval_width": float(width.median()),
        "p90_interval_width": float(width.quantile(0.9)),
        "mean_bias": float(error.mean()) if len(error) else np.nan,
        "rmse": float(np.sqrt(np.mean(error**2))) if len(error) else np.nan,
        "median_error": float(np.median(error)) if len(error) else np.nan,
        "p05_error": float(np.quantile(error, 0.05)) if len(error) else np.nan,
        "p95_error": float(np.quantile(error, 0.95)) if len(error) else np.nan,
        "mean_finite_draw_fraction": float(trials.finite_draw_fraction.mean()),
        "mean_near_zero_draw_fraction": float(trials.near_zero_draw_fraction.mean()),
        "mean_terminal_failure_draw_fraction": float(
            trials.terminal_failure_draw_fraction.mean()
        ),
    }


def experiment(values, observed_years, cfg, progress=None):
    """Run the complete declared grid; seed each scenario reproducibly."""
    calibration = calibrate(values)
    observed_years = np.asarray(observed_years, dtype=int)
    sample_designs = {
        "observed_calendar": observed_years,
        "contiguous_same_n": np.arange(len(observed_years)),
        "contiguous_long": np.arange(cfg["long_sample_pairs"]),
    }
    scenarios = [
        (phi, effect, design, years)
        for phi in cfg["persistence_grid"]
        for effect in cfg["true_er_differences"]
        for design, years in sample_designs.items()
    ]
    seeds = np.random.SeedSequence(cfg["simulation_seed"]).spawn(len(scenarios))
    summaries, ledgers = [], []
    for scenario, ((phi, effect, design, years), seed) in enumerate(
        zip(scenarios, seeds)
    ):
        rng = np.random.default_rng(seed)
        rows = []
        metadata = {
            "scenario": scenario,
            "persistence": phi,
            "true_difference": effect,
            "confidence_level": cfg["confidence_level"],
            "sample_design": design,
            "n_pairs": len(years),
            "calendar_span": int(years[-1] - years[0] + 1),
        }
        for trial in range(cfg["monte_carlo_trials"]):
            simulated = simulate(
                calibration, phi, effect, years, rng, cfg["average_true_er"]
            )
            result = paired_interval(simulated, years, cfg, rng)
            rows.append(dict(trial=trial, **result))
        frame = pd.DataFrame(rows)
        summaries.append(dict(metadata, **summarize_trials(frame, effect)))
        ledgers.append(frame.assign(**metadata))
        if progress:
            progress(
                f"Monte Carlo scenario {scenario + 1}/{len(scenarios)}: "
                f"{design}, phi={phi}, difference={effect}"
            )
    return pd.DataFrame(summaries), pd.concat(ledgers, ignore_index=True), calibration
