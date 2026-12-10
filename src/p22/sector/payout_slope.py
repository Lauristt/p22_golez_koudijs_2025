"""Figure 3 across industry payout groups: does higher payout mean lower ER?

The paper's Figure 3 fits ER on the average payout ratio across its time-series
samples (Tables 4-5) and payout-sorted portfolios (Tables 6-7), and finds that
higher payout goes with lower ER. This module asks the same question of the
tracker's 24 industry payout groups: the Low and High payout portfolios of each
French 12 industry.

Every group is estimated on the annual pairs all groups share, so each ER comes
from the same calendar years. One set of stationary-bootstrap year draws is
applied to every group at once; each draw re-estimates the 24 ERs and average
payouts and refits the slopes. The intervals therefore carry the joint
time-series estimation error of the points, including common market shocks.
They condition on these 12 industries rather than treating them as a sample.

Slopes are in ER per 10 percentage points of payout:

* Across groups: ER on payout through all groups, the analogue of Figure 3.
* Within industries: industry fixed effects. With two groups per industry this
  is each industry's Low-minus-High ER regressed on its Low-minus-High payout.
* Across unflagged groups: drops groups whose common-year estimate is flagged
  (near-zero denominator, failed terminal condition, singular or unstable).
* Across groups, own full samples: point estimate only, since samples differ.
* Paper Figure 3: the replication's own Tables 4-7 points, for reference.

This check is exploratory. It was added after the published tracker estimates
had been inspected, so it is not a preregistered test.
"""

import numpy as np
import pandas as pd

from ..common import OUT
from .data import RESULTS, config
from .estimate import coefficients, fit, pairs, stationary_indices

PORTFOLIOS = ["Low", "High"]
PROBLEM_FLAGS = {
    "insufficient_observations",
    "near_zero_denominator",
    "terminal_condition_failed",
    "singular_estimate",
    "unstable_bootstrap",
}
COLUMNS = ["x", "r", "g", "next_dp"]
SLOPE_COLUMNS = [
    "specification",
    "sample",
    "n_groups",
    "n_years",
    "start",
    "end",
    "slope_per_10pp",
    "lower",
    "upper",
    "r_squared",
    "valid_draw_fraction",
]
POINT_COLUMNS = [
    "sample",
    "industry_id",
    "industry_name",
    "portfolio",
    "n_obs",
    "start",
    "end",
    "payout_pct",
    "ER",
    "ER_lower",
    "ER_upper",
    "denominator",
    "flagged",
    "quality_flags",
]
ARTIFACTS = [
    "payout_slope.csv",
    "payout_slope_points.csv",
    "figures/payout_slope.svg",
    "figures/payout_slope.png",
]
FIGURE_3 = OUT / "figure_data/figure_3.csv"


def group_pairs(annual):
    """Annual regression pairs with the payout ratio of the predictor year.

    ``pairs`` dates each pair by its outcome year t+1; payout is taken from year
    t, the year whose dividend-price ratio is the predictor. Pairs without a
    finite payout are dropped.
    """
    p = pairs(annual)
    payout = annual.drop_duplicates("year").set_index("year").payout_ratio
    p["payout"] = payout.reindex(p.year - 1).to_numpy(float)
    return p[np.isfinite(p.payout)].reset_index(drop=True)


def groups(annual):
    """Pairs for each industry with both payout groups, keyed (id, name, label)."""
    sleeves = annual[(annual.industry_id >= 1) & annual.portfolio.isin(PORTFOLIOS)]
    out = {}
    for (industry, name), g in sleeves.groupby(["industry_id", "industry_name"]):
        sides = {label: group_pairs(side) for label, side in g.groupby("portfolio")}
        if all(label in sides and len(sides[label]) for label in PORTFOLIOS):
            for label in PORTFOLIOS:
                out[(int(industry), name, label)] = sides[label]
    return out


def slope(x, y):
    """OLS slope of y on x along the last axis, with an intercept."""
    xc = x - x.mean(axis=-1, keepdims=True)
    yc = y - y.mean(axis=-1, keepdims=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        return (xc * yc).sum(axis=-1) / (xc * xc).sum(axis=-1)


def r_squared(x, y):
    """Squared correlation of x and y along the last axis."""
    xc = x - x.mean(axis=-1, keepdims=True)
    yc = y - y.mean(axis=-1, keepdims=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        return (xc * yc).sum(axis=-1) ** 2 / (
            (xc * xc).sum(axis=-1) * (yc * yc).sum(axis=-1)
        )


def within(dx, dy):
    """Industry fixed-effects slope and R2 from Low-minus-High differences."""
    with np.errstate(divide="ignore", invalid="ignore"):
        b = (dx * dy).sum(axis=-1) / (dx * dx).sum(axis=-1)
        r2 = (dx * dy).sum(axis=-1) ** 2 / (
            (dx * dx).sum(axis=-1) * (dy * dy).sum(axis=-1)
        )
    return b, r2


def interval(draws, level=0.95):
    """Percentile interval over finite draws, and the finite fraction."""
    good = np.isfinite(draws)
    if not good.any():
        return np.nan, np.nan, 0.0
    low, high = np.quantile(draws[good], [(1 - level) / 2, (1 + level) / 2])
    return low, high, good.mean()


def paper_reference(path=FIGURE_3):
    """The paper's Figure 3 slope from the replication's Tables 4-7 points."""
    f = pd.read_csv(path)
    x, y = f.Payout.to_numpy(float), f.ER.to_numpy(float)
    return {
        "specification": "Paper Figure 3",
        "sample": "Replication Tables 4-7",
        "n_groups": len(f),
        "slope_per_10pp": 10 * slope(x, y),
        "r_squared": r_squared(x, y),
    }


def estimate(annual, cfg):
    """Return the points and slope rows on common years and own full samples."""
    sets = groups(annual)
    if not sets:
        return pd.DataFrame(columns=POINT_COLUMNS), []
    keys = sorted(sets, key=lambda k: (k[0], PORTFOLIOS.index(k[2])))
    common = set.intersection(*(set(sets[k].year) for k in keys))
    points, rows = [], []
    for key in keys:
        p = sets[key]
        _, _, _, er, _ = coefficients(p[COLUMNS].to_numpy(float))
        points.append(
            {
                "sample": "Own full sample",
                "industry_id": key[0],
                "industry_name": key[1],
                "portfolio": key[2],
                "n_obs": len(p),
                "start": int(p.year.min()),
                "end": int(p.year.max()),
                "payout_pct": 100 * p.payout.mean(),
                "ER": er,
            }
        )
    own = pd.DataFrame(points)
    rows.append(
        {
            "specification": "Across groups",
            "sample": "Own full samples",
            "n_groups": len(own),
            "start": int(own.start.min()),
            "end": int(own.end.max()),
            "slope_per_10pp": 10 * slope(own.payout_pct.to_numpy(), own.ER.to_numpy()),
            "r_squared": r_squared(own.payout_pct.to_numpy(), own.ER.to_numpy()),
        }
    )
    if len(common) < cfg["minimum_regression_pairs"]:
        return own.reindex(columns=POINT_COLUMNS), rows
    years = np.array(sorted(common))
    idx = stationary_indices(
        years,
        cfg["bootstrap_draws"],
        cfg["bootstrap_block_years"],
        np.random.default_rng(cfg["bootstrap_seed"]),
    )
    er_draws, payout_draws = [], []
    for key in keys:
        f = sets[key].set_index("year").loc[years].reset_index()
        v = f[COLUMNS].to_numpy(float)
        est = fit(f, cfg, indices=idx)
        flags = set(est["quality_flags"].split(";"))
        points.append(
            {
                "sample": "Common years",
                "industry_id": key[0],
                "industry_name": key[1],
                "portfolio": key[2],
                "n_obs": len(f),
                "start": int(years.min()),
                "end": int(years.max()),
                "payout_pct": 100 * f.payout.mean(),
                "ER": est["ER"],
                "ER_lower": est["ER_lower"],
                "ER_upper": est["ER_upper"],
                "denominator": est["denominator"],
                "flagged": bool(flags & PROBLEM_FLAGS),
                "quality_flags": est["quality_flags"],
            }
        )
        er_draws.append(coefficients(v[idx])[3])
        payout_draws.append(100 * f.payout.to_numpy(float)[idx].mean(axis=1))
    frame = pd.DataFrame(points).reindex(columns=POINT_COLUMNS)
    pts = frame[frame["sample"] == "Common years"].reset_index(drop=True)
    er_b, pay_b = np.column_stack(er_draws), np.column_stack(payout_draws)
    x, y = pts.payout_pct.to_numpy(float), pts.ER.to_numpy(float)
    low = np.flatnonzero(pts.portfolio == "Low")
    high = np.flatnonzero(pts.portfolio == "High")
    base = {"sample": "Common years", "n_years": len(years)}
    base |= {"start": int(years.min()), "end": int(years.max())}

    def add(name, n, point, r2, draws):
        lo, hi, valid = interval(10 * draws)
        rows.append(
            base
            | {
                "specification": name,
                "n_groups": n,
                "slope_per_10pp": 10 * point,
                "lower": lo,
                "upper": hi,
                "r_squared": r2,
                "valid_draw_fraction": valid,
            }
        )

    add("Across groups", len(pts), slope(x, y), r_squared(x, y), slope(pay_b, er_b))
    b, r2 = within(x[low] - x[high], y[low] - y[high])
    db, _ = within(pay_b[:, low] - pay_b[:, high], er_b[:, low] - er_b[:, high])
    add("Within industries", len(pts), b, r2, db)
    keep = ~pts.flagged.to_numpy(bool)
    if keep.sum() >= 3:
        add(
            "Across unflagged groups",
            int(keep.sum()),
            slope(x[keep], y[keep]),
            r_squared(x[keep], y[keep]),
            slope(pay_b[:, keep], er_b[:, keep]),
        )
    order = ["Across groups", "Within industries", "Across unflagged groups"]
    rows.sort(
        key=lambda r: (r["sample"] != "Common years", order.index(r["specification"]))
    )
    return frame, rows


def render_figure(points, slopes, directory=RESULTS):
    """Scatter the common-year points with our fit and the paper's Figure 3 line."""
    import matplotlib.pyplot as plt

    from ..figures import save, theme

    theme()
    fig, ax = plt.subplots(figsize=(7, 4.6), layout="constrained")
    pts = points[points["sample"] == "Common years"]
    if pts.empty:
        ax.text(
            0.5,
            0.5,
            "Insufficient common annual pairs",
            transform=ax.transAxes,
            ha="center",
        )
    else:
        for name, g in pts.groupby("industry_name", sort=False):
            g = g.set_index("portfolio").loc[PORTFOLIOS]
            ax.plot(g.payout_pct, g.ER, color="#B6B6B0", lw=0.8, zorder=1)
            ax.annotate(
                name,
                (g.payout_pct.High, g.ER.High),
                xytext=(4, 2),
                textcoords="offset points",
                fontsize=7,
                color="#5E6462",
            )
        for label, face in [("Low", "none"), ("High", "#171717")]:
            g = pts[pts.portfolio == label]
            ax.scatter(
                g.payout_pct,
                g.ER,
                s=34,
                facecolors=face,
                edgecolors="#171717",
                label=f"{label} payout",
                zorder=3,
            )
        flagged = pts[pts.flagged.astype(bool)]
        if len(flagged):
            ax.scatter(
                flagged.payout_pct,
                flagged.ER,
                s=110,
                facecolors="none",
                edgecolors="#B6B6B0",
                linestyle=":",
                label="Flagged estimate",
                zorder=2,
            )
        xx = np.linspace(pts.payout_pct.min(), pts.payout_pct.max(), 50)
        s = slopes.set_index(["specification", "sample"])
        ours = s.loc[("Across groups", "Common years"), "slope_per_10pp"] / 10
        ax.plot(
            xx,
            pts.ER.mean() + ours * (xx - pts.payout_pct.mean()),
            color="#1F6F5F",
            lw=1.4,
            label="Fit across groups",
        )
        if ("Paper Figure 3", "Replication Tables 4-7") in s.index:
            paper = s.loc[
                ("Paper Figure 3", "Replication Tables 4-7"), "slope_per_10pp"
            ]
            ax.plot(
                xx,
                pts.ER.mean() + paper / 10 * (xx - pts.payout_pct.mean()),
                color="#5E6462",
                lw=1.1,
                ls="--",
                label="Paper's Figure 3 slope",
            )
        ax.axhline(0, color="#B6B6B0", ls=":", lw=0.8)
        ax.legend(fontsize=8, loc="best")
    ax.set(
        xlabel="Average payout ratio (%)",
        ylabel="Expected-return share (ER)",
        title="Figure 3 across industry payout groups (exploratory)",
    )
    save(fig, "payout_slope", directory)


def verdict(slopes):
    """One sentence describing the across-group slope against the paper's sign."""
    s = slopes.set_index(["specification", "sample"])
    key = ("Across groups", "Common years")
    if key not in s.index:
        return "Insufficient common annual pairs; no slope is reported."
    row = s.loc[key]
    text = (
        f"Across industry payout groups the slope is {row.slope_per_10pp:.3f} "
        f"[{row.lower:.3f}, {row.upper:.3f}] ER per 10 payout points"
    )
    paper = ("Paper Figure 3", "Replication Tables 4-7")
    value = s.loc[paper, "slope_per_10pp"] if paper in s.index else np.nan
    reference = f" (paper's Figure 3: {value:.3f})" if np.isfinite(value) else ""
    if row.lower > 0:
        return text + f", the opposite sign to the paper{reference}."
    if row.upper < 0:
        return text + f", the same sign as the paper{reference}."
    contains = (
        f" and the paper's slope{reference}"
        if np.isfinite(value) and row.lower <= value <= row.upper
        else ""
    )
    return (
        text
        + f". The interval includes zero{contains}, so these data cannot tell whether the paper's relationship holds across industry payout groups."
    )


def caption(directory=RESULTS):
    """Generated-report caption for the slope table and figure, read from the CSV."""
    slopes = pd.read_csv(directory / "payout_slope.csv")
    common = slopes[slopes["sample"] == "Common years"]
    years = (
        f" on the {int(common.n_years.iloc[0])} annual pairs all groups share "
        f"({int(common.start.iloc[0])}-{int(common.end.iloc[0])})"
        if len(common)
        else ""
    )
    return (
        "Figure 3 across industry payout groups. Exploratory: added after the tracker "
        "estimates were inspected, not a preregistered test. ER is regressed on average "
        "payout across the Low and High payout groups of the French 12 industries"
        f"{years}; slopes are ER per 10 payout points with joint stationary-bootstrap "
        "95 percent intervals, which do not cover accounting revisions or model "
        "misspecification. " + verdict(slopes)
    )


def section(render_table, directory=RESULTS):
    """Dashboard HTML for the check, read from the generated CSV."""
    cfg = config()
    slopes = pd.read_csv(directory / "payout_slope.csv")
    common = slopes[slopes["sample"] == "Common years"]
    sample = (
        f"the {int(common.n_years.iloc[0])} annual pairs they share "
        f"({int(common.start.iloc[0])}–{int(common.end.iloc[0])})"
        if len(common)
        else "their shared annual pairs"
    )
    display = slopes.assign(
        n_years=slopes.n_years.map(lambda v: str(int(v)) if pd.notna(v) else "—")
    )
    return f"""<h2 id="payout-slope">Does Figure 3 hold across industry payout groups?</h2>
<p>The paper's Figure 3 fits ER on average payout across its historical samples and payout portfolios and finds higher payout with lower ER.
This check asks the same question of the 24 industry payout groups (Low and High payout within each French 12 industry), using {sample}.
It is exploratory: it was added after the tracker's estimates had been inspected and is not a preregistered test.</p>
<p><strong>{verdict(slopes)}</strong></p>
{render_table(display)}
<figure><img src="figures/payout_slope.svg" alt="ER against average payout for the industry payout groups"><figcaption>Each industry's Low (open) and High (filled) payout groups are joined by a grey line. The solid line is the fit across groups; the dashed line has the slope of the paper's Figure 3. Dotted rings mark flagged estimates.</figcaption></figure>
<p>Slopes are in ER per 10 percentage points of average payout. One set of {cfg["bootstrap_draws"]} stationary-bootstrap year draws (expected block length {cfg["bootstrap_block_years"]} years) re-estimates every group's ER and average payout and refits each slope, so the 95% intervals reflect the points' joint estimation error, including common market shocks.
They condition on these 12 industries, do not cover accounting revisions or model misspecification, and are not available for the own-full-sample and paper rows.
Within industries uses industry fixed effects, so it compares only each industry's own Low and High groups.</p>
<p><a href="payout_slope.csv">Download slopes (CSV)</a> · <a href="payout_slope_points.csv">Download group points (CSV)</a></p>"""


def build(directory=RESULTS, figure_3=FIGURE_3):
    """Write payout_slope.csv, payout_slope_points.csv and the scatter figure."""
    cfg = config()
    annual = pd.read_csv(directory / "annual.csv")
    points, rows = estimate(annual, cfg)
    rows.append(paper_reference(figure_3))
    slopes = pd.DataFrame(rows).reindex(columns=SLOPE_COLUMNS)
    points.to_csv(directory / "payout_slope_points.csv", index=False)
    slopes.to_csv(directory / "payout_slope.csv", index=False)
    render_figure(points, slopes, directory)
    print(verdict(slopes), flush=True)
