"""Annual formation, dividend-payer screens and cash-distributing portfolio units."""

from pathlib import Path

import numpy as np
import pandas as pd

from ..common import CLEAN, write_json
from .construct import annualize
from .data import RESULTS, cache_dir, config


def memberships(january, minimum):
    """Freeze issuer sorts at January formation; ties remain together on the low side."""
    eligible = january[january.paper_eligible].copy()
    groups = []
    for industry, g in eligible.groupby("industry_id"):
        issuers = g.sort_values("mthprevcap").drop_duplicates("gvkey", keep="last")
        cut = issuers.payout.median()
        for label, mask in [
            ("All", np.ones(len(issuers), dtype=bool)),
            ("Low", issuers.payout <= cut),
            ("High", issuers.payout > cut),
        ]:
            names = issuers.loc[mask, "gvkey"]
            if label != "All" and len(names) < minimum:
                continue
            groups.append(
                (int(industry), g.industry_name.iloc[0], label, g[g.gvkey.isin(names)])
            )
    issuers = eligible.sort_values("mthprevcap").drop_duplicates("gvkey", keep="last")
    if len(issuers):
        cut = issuers.payout.median()
        q1, q2 = issuers.payout.quantile([1 / 3, 2 / 3])
        specs = [
            (-1, "Market-wide", "Low", issuers.payout <= cut),
            (-1, "Market-wide", "High", issuers.payout > cut),
            (-2, "Paper-aligned market", "All", np.ones(len(issuers), dtype=bool)),
            (-2, "Paper-aligned market", "Low", issuers.payout <= q1),
            (
                -2,
                "Paper-aligned market",
                "Medium",
                (issuers.payout > q1) & (issuers.payout <= q2),
            ),
            (-2, "Paper-aligned market", "High", issuers.payout > q2),
            (-2, "Paper-aligned market", "Below 0.5", issuers.payout < 0.5),
            (-2, "Paper-aligned market", "Above 0.5", issuers.payout >= 0.5),
        ]
        for industry, name, label, mask in specs:
            selected = issuers.loc[mask, "gvkey"]
            if len(selected) >= minimum:
                groups.append(
                    (industry, name, label, eligible[eligible.gvkey.isin(selected)])
                )
    return groups


def hold_year(formation, monthly, minimum_coverage):
    """Value weights drift with ex-distribution returns; no intra-year re-sorting.

    Ordinary cash dividends are withdrawn. Other distributions remain represented
    by CRSP's ex-distribution return convention. Missing security returns lower
    coverage rather than being silently replaced with zero.
    """
    wealth = formation.set_index("permno").mthprevcap.astype(float)
    wealth /= wealth.sum()
    ids = wealth.index
    records = []
    for date, month in monthly.groupby("date", sort=True):
        g = month.set_index("permno").reindex(ids)
        live = wealth > 0
        valid = (
            g.mthretx.notna()
            & g.cash_yield.notna()
            & (g.mthretx >= -1)
            & (g.cash_yield >= 0)
        )
        denom = wealth.sum()
        if denom <= 0:
            break
        coverage = float(wealth[valid].sum() / denom)
        weights = wealth.where(valid, 0)
        if weights.sum() > 0:
            weights /= weights.sum()
        rx = float((weights * g.mthretx.fillna(0)).sum())
        cash = float((weights * g.cash_yield.fillna(0)).sum())
        effective = float((weights * (g.mthret - g.mthretx).fillna(0)).sum())
        quality = (
            "" if coverage >= minimum_coverage and rx > -1 else "low_return_coverage"
        )
        records.append(
            dict(
                date=date,
                total_return=rx + cash if not quality else np.nan,
                price_return=rx if not quality else np.nan,
                distribution_yield=cash if not quality else np.nan,
                effective_distribution_yield=effective,
                market_cap_coverage=coverage,
                firm_count=int(g.loc[live & valid, "permco"].nunique()),
                security_count=int((live & valid).sum()),
                weight_sum=float(weights.sum()),
                quality_flags=quality,
            )
        )
        # A missing member is not treated as a profitable liquidation: its weight is
        # retained for the next coverage test. A recorded -100% return exhausts it.
        wealth = wealth * (1 + g.mthretx.where(valid, 0).fillna(0))
        # Terminal proceeds are already in this month's CRSP return. Reinvest
        # that wealth pro rata in surviving holdings at the next month boundary,
        # instead of treating a delisted identifier as a perpetually missing stock.
        retired = g.mthdelflg.notna() & g.mthdelflg.ne("N")
        wealth.loc[retired] = 0.0
    return records


def build(
    *, cfg=None, stock_path=None, accounting_path=None, cpi_path=None, results=None
):
    """Construct annual portfolios, common-industry comparisons and complete-year inputs."""
    cfg = config() if cfg is None else dict(cfg)
    stock_path = (
        Path(stock_path)
        if stock_path is not None
        else CLEAN / "sector_stock_months.parquet"
    )
    accounting_path = (
        Path(accounting_path)
        if accounting_path is not None
        else cache_dir() / "accounting.parquet"
    )
    cpi_path = Path(cpi_path) if cpi_path is not None else cache_dir() / "cpi.csv"
    results = Path(results) if results is not None else RESULTS
    results.mkdir(parents=True, exist_ok=True)
    s = pd.read_parquet(stock_path)
    accounting = pd.read_parquet(accounting_path)
    accounting = accounting[~accounting.duplicated(["gvkey", "fyear"], keep=False)]
    accounting["ni"] = pd.to_numeric(accounting.ni, errors="coerce")
    records = []
    formations = []
    for year, g in s.groupby("year", sort=True):
        january = g[g.date.dt.month == 1]
        # Total issuer cap, not one denominator per class, prevents earnings duplication.
        issuer_cap = january.groupby("gvkey").mthprevcap.sum()
        earnings = accounting[accounting.fyear == year].set_index("gvkey").ni
        for industry, name, label, members in memberships(
            january, cfg["minimum_firms_per_side"]
        ):
            ids = members.permno
            rows = hold_year(
                members, g[g.permno.isin(ids)], cfg["minimum_market_cap_coverage"]
            )
            weight = members.mthprevcap / members.mthprevcap.sum()
            # CRSP cap is thousands of USD; Compustat NI is millions of USD.
            ey = members.gvkey.map(earnings) * 1000 / members.gvkey.map(issuer_cap)
            earning_coverage = float(weight[ey.notna()].sum())
            earnings_yield = (
                float((weight * ey).sum()) if earning_coverage >= 0.95 else np.nan
            )
            issuers = members.drop_duplicates("gvkey")
            payout = float(issuers.dvc_sum.sum() / issuers.ni_sum.sum())
            for row in rows:
                row.update(
                    industry_id=industry,
                    industry_name=name,
                    portfolio=label,
                    payout_ratio=payout,
                    accounting_firms=len(issuers),
                    accounting_cap_coverage=earning_coverage,
                    earnings_yield=earnings_yield,
                )
                records.append(row)
            formations.append(
                dict(
                    year=int(year),
                    industry_id=industry,
                    portfolio=label,
                    firms=len(issuers),
                    securities=len(members),
                    earnings_coverage=earning_coverage,
                )
            )
    monthly = pd.DataFrame(records)
    # At each January invest equally in the same 12 industry sleeves. Sleeve
    # weights drift within the year; both sides have identical initial weights.
    neutral = []
    for year, block in monthly[
        (monthly.industry_id > 0) & monthly.portfolio.isin(["Low", "High"])
    ].groupby(monthly.date.dt.year):
        first = block[block.date.dt.month == 1]
        if any(
            set(first[first.portfolio == p].industry_id) != set(range(1, 13))
            for p in ["Low", "High"]
        ):
            continue
        for label in ["Low", "High"]:
            wealth = pd.Series(1 / 12, index=range(1, 13), dtype=float)
            for date, g in block[block.portfolio == label].groupby("date"):
                g = g.set_index("industry_id").reindex(wealth.index)
                if g[["price_return", "distribution_yield"]].isna().any().any():
                    break
                w = pd.Series(1 / 12, index=wealth.index)
                rx = float((w * g.price_return).sum())
                d = float((w * g.distribution_yield).sum())
                neutral.append(
                    dict(
                        date=date,
                        industry_id=0,
                        industry_name="Industry-neutral",
                        portfolio=label,
                        total_return=rx + d,
                        price_return=rx,
                        distribution_yield=d,
                        firm_count=int(g.firm_count.sum()),
                        security_count=int(g.security_count.sum()),
                        market_cap_coverage=g.market_cap_coverage.min(),
                        accounting_cap_coverage=g.accounting_cap_coverage.min(),
                        payout_ratio=np.nan,
                        earnings_yield=float((w * g.earnings_yield).sum()),
                        weight_sum=w.sum(),
                        quality_flags="",
                    )
                )

    monthly = pd.concat([monthly, pd.DataFrame(neutral)], ignore_index=True)
    c = pd.read_csv(cpi_path)
    cpi = pd.Series(
        pd.to_numeric(c.iloc[:, 1], errors="coerce").values,
        index=pd.to_datetime(c.iloc[:, 0]),
    )
    annual = annualize(monthly, cpi, cfg)
    annual["quality_flags"] = "cash_dividends;annual_formation;revised_accounting"
    monthly.to_parquet(results / "monthly.parquet", index=False)
    annual.to_csv(results / "annual.csv", index=False)
    pd.DataFrame(formations).to_csv(results / "formations.csv", index=False)
    import json

    audit = json.loads((results / "cleaning.json").read_text())
    audit.update(
        annual_rows=len(annual),
        annual_range=[int(annual.year.min()), int(annual.year.max())],
        max_weight_sum_error=float(abs(monthly.weight_sum - 1).max()),
        max_monthly_cash_identity_error=float(
            abs(
                monthly.total_return - monthly.price_return - monthly.distribution_yield
            ).max()
        ),
    )
    write_json(results / "construction.json", audit)
    print(audit, flush=True)
