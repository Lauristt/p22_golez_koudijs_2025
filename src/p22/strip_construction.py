"""Construct monthly S&P 500 dividend strip prices from end-of-day SPX options.

Follows the description in Golez and Koudijs (2025, Section 2.3) of the Golez and
Jackwerth (2024) series, with end-of-day OptionMetrics quotes instead of intraday
matches. For each month-end and expiry, put-call parity gives

    C(K) - P(K) = [S - PV(dividends to expiry)] - B * K,

so a regression of call-minus-put mid prices on strike yields the dividend strip
price PV = S - intercept and the implied discount factor B = -slope, without an
outside interest rate. End-of-day quotes are noisier than intraday matches, so the
regression is Theil-Sen (median of pairwise slopes) on quotes with a bid-ask spread
of at most 10% of the mid, which reduced the monthly return noise most when the
1996-2022 rebuild was compared with the authors' series. Because dividends are
nonnegative, a strip to a later expiry can never be worth less than one to an
earlier expiry; each month's estimates are projected onto that no-arbitrage
restriction (pair-weighted isotonic regression in maturity). Pure functions only;
pulling data happens in pull_wrds.py.
"""

import numpy as np
import pandas as pd
from scipy.stats import theilslopes
from sklearn.isotonic import IsotonicRegression

MONEYNESS = (0.85, 1.15)  # Strikes used, relative to the index level.
MAX_RELATIVE_SPREAD = 0.10
MIN_PAIRS = 5
DISCOUNT_RANGE = (0.80, 1.02)  # Plausible B for 0.2-3 year maturities.


def pair_quotes(options):
    """Match calls and puts with the same date, expiry, strike and settlement."""
    o = options.assign(mid=(options.best_bid + options.best_offer) / 2)
    o = o[(o.best_offer - o.best_bid) <= MAX_RELATIVE_SPREAD * o.mid]
    keys = ["date", "exdate", "strike", "am_settlement"]
    calls = o[o.cp_flag == "C"].groupby(keys, as_index=False).mid.mean()
    puts = o[o.cp_flag == "P"].groupby(keys, as_index=False).mid.mean()
    return calls.merge(puts, on=keys, suffixes=("_call", "_put"))


def strip_prices(options, index):
    """Return one dividend strip price per month-end and expiry.

    ``options`` has date, exdate, cp_flag, strike, best_bid, best_offer and
    am_settlement; ``index`` has date and spindx (the S&P 500 level).
    """
    pairs = pair_quotes(options).merge(index[["date", "spindx"]], on="date")
    pairs = pairs[
        pairs.strike.between(MONEYNESS[0] * pairs.spindx, MONEYNESS[1] * pairs.spindx)
    ]
    rows = []
    for (date, exdate, am), g in pairs.groupby(["date", "exdate", "am_settlement"]):
        if len(g) < MIN_PAIRS:
            continue
        slope, intercept = theilslopes(g.mid_call - g.mid_put, g.strike)[:2]
        rows.append(
            {
                "date": date,
                "exdate": exdate,
                "am_settlement": am,
                "tau": (exdate - date).days / 365.0,
                "pairs": len(g),
                "discount": -slope,
                "strip": g.spindx.iloc[0] - intercept,
            }
        )
    columns = ["date", "exdate", "am_settlement", "tau", "pairs", "discount", "strip"]
    out = pd.DataFrame(rows, columns=columns)
    ok = out.discount.between(*DISCOUNT_RANGE) & (out.strip > 0)
    # Prefer standard AM-settled expiries when both settle types share a date.
    out = out[ok].sort_values(["date", "exdate", "am_settlement"])
    out = out.drop_duplicates(["date", "exdate"], keep="last")
    return monotone_in_maturity(out).reset_index(drop=True)


def monotone_in_maturity(strips):
    """Project each month's strip prices onto prices nondecreasing in maturity."""
    out = strips.sort_values(["date", "tau"]).copy()
    out["raw_strip"] = out.strip
    for _, g in out.groupby("date"):
        fit = IsotonicRegression(increasing=True).fit_transform(
            g.tau, g.strip, sample_weight=g.pairs
        )
        out.loc[g.index, "strip"] = fit
    return out


def constant_maturity(strips, years):
    """Linearly interpolate strip prices to a fixed maturity at each month-end."""
    rows = []
    for date, g in strips.groupby("date"):
        g = g.sort_values("tau")
        below, above = g[g.tau <= years], g[g.tau >= years]
        if below.empty or above.empty:
            continue
        lo, hi = below.iloc[-1], above.iloc[0]
        w = 0.0 if hi.tau == lo.tau else (years - lo.tau) / (hi.tau - lo.tau)
        rows.append({"date": date, "strip": lo.strip + w * (hi.strip - lo.strip)})
    return pd.DataFrame(rows)


def held_expiry(strips, date, target=1.9, window=(1.3, 2.1)):
    """Pick the expiry bought at a January or July rebalancing date."""
    g = strips[(strips.date == date) & strips.tau.between(*window)]
    if g.empty:
        return None
    return g.loc[(g.tau - target).abs().idxmin(), "exdate"]


def strategy_returns(strips, dividends):
    """Monthly return on holding one strip, rolled each January and July.

    Return in month t = (price_t + dividends paid in t) / price_{t-1} - 1 for the
    same expiry, which was chosen at the most recent January/July month-end.
    """
    dates = sorted(strips.date.unique())
    div = dividends.set_index("date").div_m
    rows, held = [], None
    for prev, date in zip(dates[:-1], dates[1:]):
        if held is None or pd.Timestamp(prev).month in (1, 7):
            held = held_expiry(strips, prev) or held
        p0 = strips[(strips.date == prev) & (strips.exdate == held)].strip
        p1 = strips[(strips.date == date) & (strips.exdate == held)].strip
        ret = np.nan
        if len(p0) and len(p1) and date in div.index:
            ret = (p1.iloc[0] + div[date]) / p0.iloc[0] - 1
        rows.append({"date": date, "held_exdate": held, "strip_ret": ret})
    return pd.DataFrame(rows)
