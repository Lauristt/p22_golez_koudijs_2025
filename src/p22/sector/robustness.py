"""Richer two-state forecasting sensitivity with the correct VAR long-run mapping."""

import numpy as np
import pandas as pd

from .data import RESULTS, config


def var_decomposition(group):
    """Project future returns/growth on log D/P and current dividend growth jointly."""
    g = group.sort_values("year").copy()
    g["growth"] = np.log(g.real_distribution_unit / g.real_distribution_unit.shift())
    good = (g.year.diff() == 1) & (g.segment == g.segment.shift())
    g.loc[~good, "growth"] = np.nan
    rows = []
    for i in range(len(g) - 1):
        a, b = g.iloc[i], g.iloc[i + 1]
        if b.year != a.year + 1 or b.segment != a.segment:
            continue
        rows.append([b.year, a.dp, a.growth, b.r, b.dp, b.growth])
    f = (
        pd.DataFrame(
            rows, columns=["year", "dp", "growth", "r_next", "dp_next", "growth_next"]
        )
        .replace([np.inf, -np.inf], np.nan)
        .dropna()
    )
    if len(f) < config()["minimum_regression_pairs"]:
        return dict(
            n_obs=len(f),
            ER=np.nan,
            EDG=np.nan,
            quality_flags="insufficient_observations",
        )
    x = f[["dp", "growth"]].to_numpy()
    design = np.column_stack([np.ones(len(x)), x])
    b = np.linalg.lstsq(
        design, f[["r_next", "dp_next", "growth_next"]].to_numpy(), rcond=None
    )[0][1:]
    transition = b[:, 1:].T
    rho = 1 / (1 + np.exp(x[:, 0].mean()))
    spectral = float(max(abs(np.linalg.eigvals(rho * transition))))
    matrix = np.eye(2) - rho * transition
    covariance = np.cov(x, rowvar=False, ddof=1)[:, 0] / np.var(x[:, 0], ddof=1)
    flags = "terminal_condition_failed" if spectral >= 1 else ""
    if np.linalg.cond(matrix) > 1e10:
        return dict(
            n_obs=len(f),
            ER=np.nan,
            EDG=np.nan,
            quality_flags="singular_long_run_mapping",
        )
    er = float(b[:, 0] @ np.linalg.solve(matrix, covariance))
    edg = float(-b[:, 2] @ np.linalg.solve(matrix, covariance))
    return dict(
        n_obs=len(f),
        start=int(f.year.min()),
        end=int(f.year.max()),
        ER=er,
        EDG=edg,
        discounted_spectral_radius=spectral,
        quality_flags=flags + ";sensitivity_point_estimate_only",
    )


def build():
    """Report full-sample two-state results beside the main scalar specification."""
    annual = pd.read_csv(RESULTS / "annual.csv")
    rows = []
    for (industry, name, portfolio), g in annual.groupby(
        ["industry_id", "industry_name", "portfolio"]
    ):
        row = var_decomposition(g)
        row.update(industry_id=industry, industry_name=name, portfolio=portfolio)
        rows.append(row)
    pd.DataFrame(rows).to_csv(RESULTS / "var_sensitivity.csv", index=False)
