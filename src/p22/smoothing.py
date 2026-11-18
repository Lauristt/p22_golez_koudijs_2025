"""Estimate U.S. dividend smoothing and expose nominal versus real conventions."""

import numpy as np
import pandas as pd

from .common import CLEAN


def growth_volatility_ratio(dividends, earnings, years):
    """Use matched consecutive years with positive levels; never bridge missing years."""
    d, e, y = map(lambda v: np.asarray(v, dtype=float), (dividends, earnings, years))
    valid = (np.diff(y) == 1) & (d[1:] > 0) & (d[:-1] > 0) & (e[1:] > 0) & (e[:-1] > 0)
    dg = np.log(d[1:][valid] / d[:-1][valid])
    eg = np.log(e[1:][valid] / e[:-1][valid])
    finite = np.isfinite(dg) & np.isfinite(eg)
    if finite.sum() < 3 or np.std(eg[finite], ddof=1) == 0:
        raise ValueError("Insufficient matched growth observations for smoothing")
    return float(np.std(dg[finite], ddof=1) / np.std(eg[finite], ddof=1)), int(
        finite.sum()
    )


def us_smoothing(source, end):
    """The nominal convention reproduces the published postwar entry; show real sensitivity."""
    u = pd.read_parquet(CLEAN / f"{source}.parquet")
    u = u[u.Year.between(1945, end)]
    nominal, n = growth_volatility_ratio(u.D_nom_WG, u.E_nom_WG, u.Year)
    real, _ = growth_volatility_ratio(u.D_nom_WG / u.CPI, u.E_nom_WG / u.CPI, u.Year)
    return dict(
        nominal=nominal,
        real=real,
        matched_growth_years=n,
        interpretation="Nominal growth reproduces the printed post-1945 smoothing entry. Real growth is reported as a separate convention sensitivity; the paper describes the summaries as real.",
        historical_limitation="Raw early earnings and the separate upstream estimation file are absent. Prewar/full-history smoothing remains supplied, not independently recomputed.",
    )
