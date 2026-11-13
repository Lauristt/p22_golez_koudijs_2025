"""Validate the U.S. annual series and build point-in-time inputs for the extension.

Proposed PayoutForecast extension (pending instructor agreement). Timing convention,
for a forecast made at the end of year t:

* ``dp_log``   = log(D_real_t / P_real_t), known at the end of year t.
* ``payout``   = sum(D_nom_WG, t-lag-window+1 .. t-lag) / sum(E_nom_WG, same years).
  With the default window=10, lag=1 this is years t-10 .. t-1, so earnings for year t
  are never used at origin t.
* ``ret_next`` = log((P_real_{t+1} + D_real_{t+1}) / P_real_t), the real log return
  realised in year t+1 (the forecast target).

Nothing here estimates a model; this module only checks inputs and aligns dates.
"""

import json

import numpy as np
import pandas as pd

REQUIRED = ["Year", "P_nom", "D_nom", "P_real", "D_real", "CPI", "D_nom_WG", "E_nom_WG"]
POSITIVE = ["P_nom", "D_nom", "P_real", "D_real", "CPI"]
DEFLATION_TOLERANCE = 1e-6


class InputValidationError(ValueError):
    """Raised when the annual input fails a blocking check."""


def check_us_annual(frame):
    """Return a list of check records; ``passed`` False means the input is unusable.

    Checks are deliberately explicit so their results can be written to a report.
    Informational records (``blocking`` False) document definitions without failing.
    """
    checks = []

    def add(name, passed, detail, blocking=True):
        checks.append(
            {
                "check": name,
                "passed": bool(passed),
                "blocking": blocking,
                "detail": detail,
            }
        )

    missing = [c for c in REQUIRED if c not in frame.columns]
    add("Required columns present", not missing, f"missing: {missing}")
    if missing:
        return checks

    years = frame["Year"].to_numpy()
    integer_years = np.all(np.isfinite(years)) and np.all(years == np.round(years))
    add("Years are integers", integer_years, f"{len(years)} rows")
    contiguous = (
        integer_years and len(years) == len(set(years)) and np.all(np.diff(years) == 1)
    )
    add(
        "Years unique, ascending and contiguous",
        contiguous,
        f"{years.min():.0f}-{years.max():.0f}" if len(years) else "empty",
    )

    bad = [c for c in REQUIRED[1:] if not np.all(np.isfinite(frame[c].to_numpy(float)))]
    add("All required values finite (no silent gaps)", not bad, f"nonfinite: {bad}")
    if bad:
        return checks

    nonpositive = [c for c in POSITIVE if np.any(frame[c].to_numpy(float) <= 0)]
    add(
        "Prices, dividends and CPI strictly positive", not nonpositive, f"{nonpositive}"
    )

    # Real = nominal / CPI times one constant (CPI base year), shared by P and D.
    scale_p = frame.P_real * frame.CPI / frame.P_nom
    scale_d = frame.D_real * frame.CPI / frame.D_nom
    reference = float(np.median(scale_p))
    deviation = float(
        max(np.max(abs(scale_p / reference - 1)), np.max(abs(scale_d / reference - 1)))
    )
    add(
        "Real series = nominal / CPI with one fixed scale",
        deviation < DEFLATION_TOLERANCE,
        f"scale {reference:.6g}; max relative deviation {deviation:.2e}",
    )

    wg_gap = float(np.max(abs(frame.D_nom_WG / frame.D_nom - 1)))
    add(
        "D_nom_WG vs D_nom (payout numerator definition)",
        True,
        f"max relative difference {wg_gap:.2e}; payout uses D_nom_WG / E_nom_WG",
        blocking=False,
    )
    return checks


def assert_valid(frame):
    """Raise if any blocking check fails; return the check records otherwise."""
    checks = check_us_annual(frame)
    failed = [c for c in checks if c["blocking"] and not c["passed"]]
    if failed:
        lines = "; ".join(f"{c['check']} ({c['detail']})" for c in failed)
        raise InputValidationError(lines)
    return checks


def build_features(frame, window=10, lag=1):
    """Align predictors and the next-year target by forecast origin year.

    Rows whose payout window is incomplete keep ``payout`` as NaN; the last origin
    keeps ``ret_next`` as NaN. Callers drop them explicitly rather than here, so the
    coverage of every sample is visible.
    """
    if window < 1 or lag < 0:
        raise ValueError("window must be >= 1 and lag >= 0")
    assert_valid(frame)
    d = frame.sort_values("Year").reset_index(drop=True)
    year = d.Year.astype(int)

    dividends = d.D_nom_WG.rolling(window, min_periods=window).sum().shift(lag)
    earnings = d.E_nom_WG.rolling(window, min_periods=window).sum().shift(lag)
    complete = earnings.notna()
    if np.any(earnings[complete] <= 0):
        bad = year[complete & (earnings <= 0)].tolist()
        raise InputValidationError(f"Nonpositive rolling earnings at origins {bad}")

    p, dr = d.P_real, d.D_real
    out = pd.DataFrame(
        {
            "origin_year": year,
            "dp_log": np.log(dr / p),
            "payout": dividends / earnings,
            "payout_first_year": (year - lag - window + 1).where(complete),
            "payout_last_year": (year - lag).where(complete),
            "target_year": year + 1,
            "ret_next": np.log((p.shift(-1) + dr.shift(-1)) / p),
        }
    )
    out["payout_first_year"] = out["payout_first_year"].astype("Int64")
    out["payout_last_year"] = out["payout_last_year"].astype("Int64")
    return out


def main():
    """Validate the packaged U.S. file and print the check records and coverage."""
    from .common import CLEAN

    frame = pd.read_parquet(CLEAN / "Data_US_1871_2022.parquet")
    checks = assert_valid(frame)
    features = build_features(frame)
    usable = features.dropna(subset=["payout", "ret_next"])
    print(json.dumps(checks, indent=2))
    print(
        f"Usable origins {usable.origin_year.min()}-{usable.origin_year.max()} "
        f"({len(usable)} rows); targets {usable.target_year.min()}-"
        f"{usable.target_year.max()}"
    )


if __name__ == "__main__":
    main()
