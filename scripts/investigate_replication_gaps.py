"""Read cached inputs and write exploratory diagnostics; never tune production settings."""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from p22.common import CLEAN, OUT
from p22.smoothing import growth_volatility_ratio


def investigate():
    """Measure convention, horizon and overlap differences without changing inputs."""
    u = pd.read_parquet(CLEAN / "Data_US_1871_2022.parquet")
    smoothing = []
    for start, end in [(1871, 1945), (1945, 2022), (1871, 2022)]:
        g = u[u.Year.between(start, end)]
        for convention, scale in [("nominal", 1), ("real", g.CPI)]:
            ratio, n = growth_volatility_ratio(
                g.D_nom_WG / scale, g.E_nom_WG / scale, g.Year
            )
            smoothing.append(
                dict(
                    start=start,
                    end=end,
                    convention=convention,
                    ratio=ratio,
                    growth_pairs=n,
                )
            )
    a = pd.read_parquet(CLEAN / "portfolios.parquet")
    b = pd.read_parquet(CLEAN / "portfolios_updated.parquet")
    joined = a.merge(b, on=["year", "portfolio"], suffixes=("_author", "_rebuild"))
    stock = []
    for label, g in joined.groupby("portfolio"):
        for start, end in [(1970, 2022), (1970, 2021), (1970, 1995), (1996, 2022)]:
            f = g[g.year.between(start, end)].copy()
            stock.append(
                dict(
                    portfolio=label,
                    start=start,
                    end=end,
                    n=len(f),
                    return_corr=f.ret_author.corr(f.ret_rebuild),
                    growth_corr=f.dg_author.corr(f.dg_rebuild),
                    growth_rmse=float(
                        np.sqrt(((f.dg_author - f.dg_rebuild) ** 2).mean())
                    ),
                    growth_sd_author=float(f.dg_author.std()),
                    growth_sd_rebuild=float(f.dg_rebuild.std()),
                )
            )
    a = pd.read_parquet(CLEAN / "strips.parquet")
    a["ym"] = a.Date.dt.to_period("M")
    b = pd.read_parquet(CLEAN / "strips_rebuilt.parquet")
    b["ym"] = pd.PeriodIndex(b.ym, freq="M")
    f = (
        a.merge(b, on="ym")
        .set_index("ym")
        .reindex(pd.period_range(a.ym.min(), a.ym.max(), freq="M"))
    )
    strips = []
    for h in [1, 12, 24]:
        x = np.log1p(f.Div_strip_ret).rolling(h, min_periods=h).sum()
        y = np.log1p(f.strip_ret).rolling(h, min_periods=h).sum()
        g = pd.concat([x.rename("author"), y.rename("rebuild")], axis=1).dropna()
        strips.append(
            dict(
                months=h,
                matched_windows=len(g),
                correlation=g.author.corr(g.rebuild),
                rmse_log_return=float(np.sqrt(((g.author - g.rebuild) ** 2).mean())),
                sd_author=g.author.std(),
                sd_rebuild=g.rebuild.std(),
            )
        )
    error = np.log(f.p18 / f.Div_strip_18m)
    diagnostics = dict(
        price_correlation=f.p18.corr(f.Div_strip_18m),
        median_absolute_price_gap=float((f.p18 / f.Div_strip_18m - 1).abs().median()),
        log_price_error_lag1=error.autocorr(),
        monthly_simple_return_corr=f.strip_ret.corr(f.Div_strip_ret),
        return_error_lag1=(
            np.log1p(f.strip_ret) - np.log1p(f.Div_strip_ret)
        ).autocorr(),
        missing_rebuilt_price_months=int(f.p18.isna().sum()),
        missing_rebuilt_return_months=int(f.strip_ret.isna().sum()),
    )
    panel = pd.read_parquet(
        CLEAN / "sector_stock_months.parquet",
        columns=[
            "date",
            "datadate",
            "paper_eligible",
            "cash_payer_years",
            "positive_dividend_years",
            "payout",
            "ni_sum",
        ],
    )
    panel = panel[(panel.date.dt.month == 1) & panel.date.dt.year.between(1970, 2022)]
    eligible = panel[panel.paper_eligible]
    ages = (
        (eligible.date.dt.year - eligible.datadate.dt.year).value_counts().sort_index()
    )
    formation = dict(
        eligible_security_formations=len(eligible),
        fiscal_closing_year_age_counts={str(k): int(v) for k, v in ages.items()},
        calendar_payers_with_score_excluded_by_fiscal_dividend_screen=int(
            (
                (panel.cash_payer_years == 10)
                & panel.payout.notna()
                & (panel.positive_dividend_years != 10)
            ).sum()
        ),
        calendar_payers_with_nonpositive_ten_year_earnings=int(
            ((panel.cash_payer_years == 10) & panel.ni_sum.le(0)).sum()
        ),
    )
    result = dict(
        formation_diagnostics=formation,
        smoothing=smoothing,
        stock_overlap=stock,
        strip_horizons=strips,
        strip_diagnostics=diagnostics,
        interpretation="Exploratory diagnostics, not new acceptance thresholds. Horizon and subsample comparisons do not establish causality or validate a tuned construction.",
    )
    target = OUT.parent / "research/replication_gap_diagnostics.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    investigate()
