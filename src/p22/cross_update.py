"""Recompute Tables 6/7 and Figure 3 from cash-based stock portfolios, with overlap evidence."""

import numpy as np
import pandas as pd
from .common import CLEAN, OUT, settings, write_json
from . import portfolios
from .ingest import PORTFOLIOS
from .figures import theme, save
from .econometrics import regression
from .sector.data import RESULTS


def portfolio_inputs(annual):
    """Map constructed cash/earnings units into the original estimator's schema."""
    a = annual[annual.industry_id == -2].copy()
    # Enforce a shared, uninterrupted calendar sample across all six portfolios.
    common = set.intersection(
        *(set(a[a.portfolio == label].year) for label in PORTFOLIOS)
    )
    years = sorted(common)
    if not years or np.any(np.diff(years) != 1):
        raise ValueError("Cross-section requires a common consecutive annual sample")
    frames = []
    for label in PORTFOLIOS:
        g = a[(a.portfolio == label) & a.year.isin(years)].sort_values("year")
        if g.segment.nunique() != 1:
            raise ValueError("Portfolio unit history has a break")
        d = g.real_distribution_unit.to_numpy()
        e = g.real_earnings_unit.to_numpy()
        # Missing realized earnings invalidate earnings-dependent summaries only;
        # they do not justify discarding observed dividend/return outcomes.
        dg = np.r_[np.nan, np.diff(np.log(d))]
        # Negative aggregate earnings have no real logarithm; smoothing uses the
        # same finite growth dates rather than inventing an earnings epsilon.
        eg = np.r_[np.nan, np.diff(np.log(np.where(e > 0, e, np.nan)))]
        frames.append(
            pd.DataFrame(
                dict(
                    year=g.year.to_numpy(),
                    portfolio=label,
                    n_stocks=g.firm_count.to_numpy(),
                    dp=g.dp.to_numpy(),
                    dividends=d,
                    earnings=e,
                    dg=dg,
                    eg=eg,
                    ret=g.r.to_numpy(),
                    retx=np.log(g.price_unit.to_numpy() / g.start_price_unit.to_numpy())
                    + np.log(g.real_price_unit.to_numpy() / g.price_unit.to_numpy())
                    - np.log(
                        np.r_[
                            g.real_price_unit.iloc[0] / g.price_unit.iloc[0],
                            (g.real_price_unit / g.price_unit).to_numpy()[:-1],
                        ]
                    ),
                )
            )
        )
    return pd.concat(frames, ignore_index=True)


def build():
    """Estimate updates and report overlap gaps instead of silently splicing unlike portfolios."""
    target = OUT / "update"
    data = portfolio_inputs(pd.read_csv(RESULTS / "annual.csv"))
    data.to_parquet(CLEAN / "portfolios_updated.parquet", index=False)
    start = int(data.year.min())
    end = int(data.year.max())
    note = f"Stock-level rebuild, {start}-{end}; annual formation, established dividend payers and split-adjusted cash. Earlier author sample is not spliced onto unmatched units."
    portfolios.calculate(data, target, note)
    authors = pd.read_parquet(CLEAN / "portfolios.parquet")
    overlap = authors.year.between(start, settings()["baseline_end_year"])
    author_common = authors[overlap]
    portfolios.calculate(
        author_common,
        target / "author_common",
        f"Author inputs restricted to {start}-2022.",
    )
    portfolios.calculate(
        data[data.year <= 2022],
        target / "rebuild_common",
        f"Rebuilt inputs restricted to {start}-2022.",
    )
    checks = []
    for label in PORTFOLIOS:
        a = author_common[author_common.portfolio == label].merge(
            data[data.portfolio == label], on="year", suffixes=("_author", "_rebuild")
        )
        checks.append(
            dict(
                portfolio=label,
                years=len(a),
                first_year=int(a.year.min()),
                last_year=int(a.year.max()),
                dp_correlation=a.dp_author.corr(a.dp_rebuild),
                return_correlation=a.ret_author.corr(a.ret_rebuild),
                growth_correlation=a.dg_author.corr(a.dg_rebuild),
                missing_rebuilt_earnings_years=int(a.earnings_rebuild.isna().sum()),
                mean_firm_count_ratio=float(
                    (a.n_stocks_rebuild / a.n_stocks_author).mean()
                ),
            )
        )
    pd.DataFrame(checks).to_csv(target / "cross_source_checks.csv", index=False)
    tables = {
        n: pd.read_csv(target / f"tables/table_{n}.csv", index_col=0)
        for n in [4, 5, 6, 7]
    }
    points = []
    for source, pay, er in [
        ("time", tables[4].loc["Payout (%)"], tables[5].loc["ER"]),
        ("cross", tables[6].loc["Payout (%)"], tables[7].loc["ER"]),
    ]:
        for label in pay.index:
            points.append(
                dict(Payout=pay[label], ER=er[label], Source=source, sample=label)
            )
    frame = pd.DataFrame(points)
    frame.to_csv(target / "figure_data/figure_3.csv", index=False)
    theme()
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7, 4.6), layout="constrained")
    for source, marker, color in [("time", "s", "#5E6462"), ("cross", "o", "#1F6F5F")]:
        g = frame[frame.Source == source]
        ax.scatter(g.Payout, g.ER, marker=marker, color=color, label=source)
    fit = regression(frame.ER.to_numpy(), frame.Payout.to_numpy(), 0)
    x = np.linspace(frame.Payout.min(), frame.Payout.max(), 100)
    ax.plot(x, fit.beta[0] + fit.beta[1] * x, color="#5E6462", lw=1)
    ax.set(
        xlabel="Payout ratio (%)",
        ylabel="Expected-return share",
        title="Updated payout and valuation decomposition",
    )
    ax.legend()
    save(fig, "figure_3", target)
    low = float(tables[7].loc["ER", "Low"])
    high = float(tables[7].loc["ER", "High"])
    write_json(
        target / "cross_summary.json",
        dict(
            first_year=start,
            last_year=end,
            low_ER=low,
            high_ER=high,
            direction_holds=bool(low > high),
            joint_figure_slope=float(fit.beta[1]),
            limitations="Shorter available stock-history sample; conservative accounting lag and negative-earnings exclusion. Overlap discrepancies are reported, not accepted as exact stock-level replication.",
        ),
    )
