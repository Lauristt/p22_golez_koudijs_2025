"""Joint annual regressions and moving-block uncertainty; no share clipping."""

import numpy as np
import pandas as pd

from .data import RESULTS, config


def pairs(annual):
    """Line up each year's log dividend-to-price ratio with next year's outcomes.

    Returns one row per consecutive-year pair in the same segment: predictor ``x``
    (dp at t), next-year return ``r``, real distribution growth ``g`` and
    ``next_dp``. Gaps, segment changes and non-positive distributions are dropped.
    """
    a = annual.sort_values("year").copy()
    following = a.shift(-1)
    good = (following.year == a.year + 1) & (following.segment == a.segment)
    result = pd.DataFrame(
        {
            "year": following.year,
            "x": a.dp,
            "r": following.r,
            "g": np.log(
                following.real_distribution_unit.where(
                    following.real_distribution_unit > 0
                )
                / a.real_distribution_unit.where(a.real_distribution_unit > 0)
            ),
            "next_dp": following.dp,
        }
    )
    return (
        result[good].replace([np.inf, -np.inf], np.nan).dropna().reset_index(drop=True)
    )


def coefficients(values):
    """Accept (..., observations, [dp, return, growth, next dp])."""
    x = values[..., 0]
    y = values[..., 1:]
    xc = x - x.mean(axis=-1, keepdims=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        b = (xc[..., None] * y).sum(axis=-2) / (xc * xc).sum(axis=-1)[..., None]
        rho = 1 / (1 + np.exp(x.mean(axis=-1)))
        denominator = 1 - rho * b[..., 2]
        er = b[..., 0] / denominator
        edg = -b[..., 1] / denominator
    return b, rho, denominator, er, edg


def block_indices(years, draws, block, rng):
    """Noncircular blocks never bridge missing calendar years."""
    n = len(years)
    block = min(block, n)
    starts = [
        i for i in range(n - block + 1) if np.all(np.diff(years[i : i + block]) == 1)
    ]
    if not starts:
        raise ValueError("No contiguous bootstrap block available")
    return (
        rng.choice(starts, size=(draws, int(np.ceil(n / block))))[..., None]
        + np.arange(block)
    ).reshape(draws, -1)[:, :n]


def stationary_indices(years, draws, mean_block, rng):
    """Stationary time-series bootstrap; gaps force a new random block.

    Every observed pair can start a block, including short runs and isolated
    years. This avoids excluding observations that cannot start a fixed-length
    moving block. Joint equation rows and compared portfolios share indices.
    """
    years = np.asarray(years)
    n = len(years)
    indices = np.empty((draws, n), dtype=int)
    indices[:, 0] = rng.integers(n, size=draws)
    for t in range(1, n):
        previous = indices[:, t - 1]
        candidate = (previous + 1) % n
        contiguous = (previous + 1 < n) & (years[candidate] == years[previous] + 1)
        keep = contiguous & (rng.random(draws) < 1 - 1 / mean_block)
        indices[:, t] = np.where(keep, candidate, rng.integers(n, size=draws))
    return indices


def fit(frame, cfg, indices=None):
    """Estimate ER and EDG for one sample, with bootstrap intervals and flags.

    Too few pairs returns only an ``insufficient_observations`` flag. Otherwise the
    row carries the three predictive slopes, rho, the ER/EDG denominator, 95%
    stationary-bootstrap intervals, and flags for a near-zero denominator, a failed
    terminal condition or an unstable bootstrap. Shares are never clipped to [0, 1].
    """
    n = len(frame)
    if n < cfg["minimum_regression_pairs"]:
        return {"n_obs": n, "quality_flags": "insufficient_observations"}
    v = frame[["x", "r", "g", "next_dp"]].to_numpy(float)
    b, rho, denom, er, edg = coefficients(v)
    flags = ["cash_dividends", "annual_formation", "revised_accounting"]
    if abs(denom) < cfg["denominator_warning"]:
        flags.append("near_zero_denominator")
    if abs(rho * b[2]) >= 1:
        flags.append("terminal_condition_failed")
    if not np.isfinite([*b, rho, denom, er, edg]).all():
        flags.append("singular_estimate")
    row = dict(
        n_obs=n,
        beta_return=b[0],
        beta_growth=b[1],
        beta_dp=b[2],
        rho=rho,
        denominator=denom,
        ER=er,
        EDG=edg,
        coefficient_restriction=b[0] - b[1] + rho * b[2],
        window_start=int(frame.year.min()),
        window_end=int(frame.year.max()),
    )
    if indices is None:
        indices = stationary_indices(
            frame.year.to_numpy(),
            cfg["bootstrap_draws"],
            cfg["bootstrap_block_years"],
            np.random.default_rng(cfg["bootstrap_seed"]),
        )
    bb, rr, dd, ee, gg = coefficients(v[indices])
    valid = np.isfinite(ee) & np.isfinite(gg)
    row["bootstrap_valid_fraction"] = valid.mean()
    row["bootstrap_unstable_fraction"] = (
        (abs(dd) < cfg["denominator_warning"]) | (abs(rr * bb[:, 2]) >= 1)
    ).mean()
    if row["bootstrap_unstable_fraction"] > 0.1:
        flags.append("unstable_bootstrap")
    for label, values in [("ER", ee), ("EDG", gg)]:
        low, high = (
            np.quantile(values[valid], [0.025, 0.975])
            if valid.sum() > 0
            else (np.nan, np.nan)
        )
        row[label + "_lower"] = low
        row[label + "_upper"] = high
    row["quality_flags"] = ";".join(flags)
    return row


def build():
    """Write estimates.csv for every portfolio and window, and comparison.csv.

    The comparison measures the Low-minus-High payout ER gap for the
    industry-neutral (ID 0) and market-wide (ID -1) groups, using a common set of
    years and identical bootstrap draws for all four portfolios.
    """
    cfg = config()
    annual = pd.read_csv(RESULTS / "annual.csv")
    rows = []
    pairsets = {}
    for (industry, name, portfolio), group in annual.groupby(
        ["industry_id", "industry_name", "portfolio"]
    ):
        p = pairs(group)
        pairsets[(industry, portfolio)] = p
        windows = [("full", p)]
        for length in cfg["rolling_windows"]:
            for end in range(int(group.year.min()) + length, int(group.year.max()) + 1):
                windows.append(
                    (str(length), p[(p.year > end - length) & (p.year <= end)])
                )
        for window, frame in windows:
            if frame.empty:
                continue
            row = fit(frame, cfg)
            latest = group[group.year <= frame.year.max()].iloc[-1]
            row.update(
                industry_id=industry,
                industry_name=name,
                portfolio=portfolio,
                window=window,
                estimate_asof=int(frame.year.max()),
                frequency="annual",
                firm_count=latest.firm_count,
                market_cap_coverage=latest.market_cap_coverage,
                payout_ratio=latest.payout_ratio,
                dividend_yield=latest.dividend_yield,
                source_version=cfg["retrieval_cutoff"],
            )
            rows.append(row)
    pd.DataFrame(rows).to_csv(RESULTS / "estimates.csv", index=False)
    # Same calendar sample AND same bootstrap draws on all four portfolios.
    keys = [(i, p) for i in [0, -1] for p in ["Low", "High"]]
    common = set.intersection(
        *(set(pairsets.get(k, pd.DataFrame(columns=["year"])).year) for k in keys)
    )
    comparisons = []
    if len(common) >= cfg["minimum_regression_pairs"]:
        years = np.array(sorted(common))
        idx = stationary_indices(
            years,
            cfg["bootstrap_draws"],
            cfg["bootstrap_block_years"],
            np.random.default_rng(cfg["bootstrap_seed"]),
        )
        for industry in [0, -1]:
            values = []
            boots = []
            for label in ["Low", "High"]:
                f = (
                    pairsets[(industry, label)]
                    .set_index("year")
                    .loc[years]
                    .reset_index()
                )
                v = f[["x", "r", "g", "next_dp"]].to_numpy(float)
                values.append(coefficients(v)[3])
                boots.append(coefficients(v[idx])[3])
            diff = boots[0] - boots[1]
            diff = diff[np.isfinite(diff)]
            comparisons.append(
                dict(
                    industry_id=industry,
                    comparison="Industry-neutral" if industry == 0 else "Market-wide",
                    n_obs=len(years),
                    start=int(years.min()),
                    end=int(years.max()),
                    low_ER=values[0],
                    high_ER=values[1],
                    low_minus_high_ER=values[0] - values[1],
                    lower=np.quantile(diff, 0.025),
                    upper=np.quantile(diff, 0.975),
                )
            )
    pd.DataFrame(
        comparisons,
        columns=[
            "industry_id",
            "comparison",
            "n_obs",
            "start",
            "end",
            "low_ER",
            "high_ER",
            "low_minus_high_ER",
            "lower",
            "upper",
        ],
    ).to_csv(RESULTS / "comparison.csv", index=False)
    print(
        f"Estimates: {len(rows):,}; common comparison years: {len(common)}", flush=True
    )
