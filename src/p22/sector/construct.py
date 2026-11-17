"""Industry portfolios with explicit units, issuer accounting and coverage flags.

The first release uses CIZ effective terminal distributions. They satisfy the
constructed monthly return identity but are NOT literal cash dividends.
"""

import re
import numpy as np
import pandas as pd

from ..common import write_json
from .data import cache_dir, config, RESULTS


def industry_map(text):
    lookup = np.full(10000, 12, dtype=int)
    labels = {12: "Other"}
    current = None
    for line in text.splitlines():
        header = re.match(r"\s*(\d{1,2})\s+(\w+)\s+", line)
        bounds = re.match(r"\s*(\d{4})-(\d{4})", line)
        if header:
            current = int(header[1])
            labels[current] = header[2]
        elif bounds:
            lookup[int(bounds[1]) : int(bounds[2]) + 1] = current
    return lookup, labels


def accounting_features(frame, cfg):
    f = frame.copy()
    for c in ["datadate", "pdate", "fdate"]:
        f[c] = pd.to_datetime(f[c])
    f = f[f.datadate <= pd.Timestamp(cfg["retrieval_cutoff"])]
    duplicates = f.duplicated(["gvkey", "fyear"], keep=False)
    f = f[~duplicates].sort_values(["gvkey", "fyear"]).copy()
    for col in ["ni", "dvc"]:
        f[col] = pd.to_numeric(f[col], errors="coerce")
    h = cfg["payout_window_years"]
    group = f.groupby("gvkey", sort=False)
    for col in ["ni", "dvc"]:
        f[col + "_sum"] = group[col].transform(
            lambda s: s.rolling(h, min_periods=h).sum()
        )
    span = group.fyear.transform(lambda s: s - s.shift(h - 1))
    f["eligible_payout"] = (span == h - 1) & (f.ni_sum > 0) & (f.dvc_sum >= 0)
    # A missing input anywhere in a ten-year window prevents a score.
    f["payout"] = (f.dvc_sum / f.ni_sum).where(f.eligible_payout)
    conservative = f.datadate + pd.DateOffset(months=cfg["accounting_lag_months"])
    f["available_date"] = pd.concat([conservative, f.pdate, f.fdate], axis=1).max(
        axis=1
    )
    return f, int(duplicates.sum())


def attach_accounting(stocks, accounts, links):
    """Join links at each formation date, reject ambiguous links, then as-of accounts."""
    s = stocks.copy()
    s["formation_date"] = s.date - pd.offsets.MonthEnd(1)
    l = links.copy()
    l["permno"] = pd.to_numeric(l.lpermno, errors="coerce")
    l = l.dropna(subset=["permno"])
    l["permno"] = l.permno.astype(int)
    l["linkdt"] = pd.to_datetime(l.linkdt)
    l["linkenddt"] = pd.to_datetime(l.linkenddt).fillna(pd.Timestamp.max.normalize())
    s["_row"] = np.arange(len(s))
    joined = s[["_row", "permno", "formation_date"]].merge(l, on="permno", how="inner")
    joined = joined[
        (joined.formation_date >= joined.linkdt)
        & (joined.formation_date <= joined.linkenddt)
    ]
    joined = joined[["_row", "gvkey"]].drop_duplicates()
    ambiguous = joined.duplicated("_row", keep=False)
    ambiguous_n = int(joined.loc[ambiguous, "_row"].nunique())
    joined = joined[~ambiguous]
    s = s.merge(joined, on="_row", how="left")
    available = accounts[
        ["gvkey", "available_date", "datadate", "ni_sum", "dvc_sum", "payout"]
    ].copy()
    # Multiple accounting periods released on the same date: use latest fiscal period.
    available = available.sort_values(["datadate"]).drop_duplicates(
        ["gvkey", "available_date"], keep="last"
    )
    linked = s[s.gvkey.notna()].sort_values("formation_date")
    if len(linked):
        linked = pd.merge_asof(
            linked,
            available.sort_values("available_date"),
            by="gvkey",
            left_on="formation_date",
            right_on="available_date",
            direction="backward",
        )
        # Do not carry an abandoned company's accounting indefinitely.
        stale = (linked.formation_date - linked.datadate).dt.days > 730
        linked.loc[stale, ["payout", "ni_sum", "dvc_sum"]] = np.nan
    unlinked = s[s.gvkey.isna()]
    return pd.concat([linked, unlinked], ignore_index=True), ambiguous_n


def portfolio_month(group, minimum_coverage):
    cap = group.mthprevcap
    valid = (
        np.isfinite(group.mthret)
        & np.isfinite(group.mthretx)
        & (group.mthret >= -1)
        & (group.mthretx >= -1)
    )
    coverage = cap[valid].sum() / cap.sum() if cap.sum() > 0 else 0
    g = group[valid]
    weights = g.mthprevcap / g.mthprevcap.sum()
    r = float((weights * g.mthret).sum()) if len(g) else np.nan
    rx = float((weights * g.mthretx).sum()) if len(g) else np.nan
    # Never turn negative proxy distributions into positive observations by clipping.
    quality = ""
    if coverage < minimum_coverage:
        quality += "low_return_coverage;"
    if not np.isfinite(r) or not np.isfinite(rx) or rx <= -1:
        quality += "invalid_return;"
    if np.isfinite(r) and r - rx < 0:
        quality += "negative_effective_distribution;"
    if quality:
        r = rx = np.nan
    return {
        "total_return": r,
        "price_return": rx,
        "distribution_yield": r - rx,
        "firm_count": int(g.permco.nunique()),
        "security_count": len(g),
        "market_cap_coverage": float(coverage),
        "eligible_cap": float(cap.sum()),
        "quality_flags": quality,
    }


def construct(stocks, accounts, links, text, cfg):
    s = stocks.copy()
    s["date"] = pd.to_datetime(s.mthcaldt) + pd.offsets.MonthEnd(0)
    for c in ["mthret", "mthretx", "mthprevcap", "mthcap", "mthprc", "mthprevprc"]:
        s[c] = pd.to_numeric(s[c], errors="coerce")
    if s.duplicated(["permno", "date"]).any():
        raise ValueError("Duplicate stock-month keys")
    s = s.sort_values(["permno", "date"])
    months = s.date.dt.year * 12 + s.date.dt.month
    previous = months.groupby(s.permno).shift(1)
    s["industry_sic"] = s.groupby("permno").siccd.shift(1)
    # Lagged historical industry assignment; first observations and gaps excluded.
    usable = (
        (months - previous == 1) & s.industry_sic.between(1, 9999) & (s.mthprevcap > 0)
    )
    excluded = int((~usable).sum())
    s = s[usable].copy()
    lookup, labels = industry_map(text)
    s["industry_id"] = lookup[s.industry_sic.astype(int)]
    ac, duplicate_accounts = accounting_features(accounts, cfg)
    s, ambiguous = attach_accounting(s, ac, links)
    # Give all linked classes the largest class's lagged industry, once per issuer.
    issuer_industry = (
        s[s.gvkey.notna()]
        .sort_values("mthprevcap")
        .drop_duplicates(["date", "gvkey"], keep="last")[
            ["date", "gvkey", "industry_id"]
        ]
        .rename(columns={"industry_id": "issuer_industry"})
    )
    s = s.merge(issuer_industry, on=["date", "gvkey"], how="left")
    s["industry_id"] = s.issuer_industry.fillna(s.industry_id).astype(int)
    records = []
    minimum = cfg["minimum_firms_per_side"]
    for (date, industry), g in s.groupby(["date", "industry_id"], sort=True):
        record = portfolio_month(g, cfg["minimum_market_cap_coverage"])
        # Only one accounting observation per issuer; largest share class determines
        # its industry when classes disagree. Return weights retain all classes.
        eligible = g[g.payout.notna() & g.gvkey.notna()]
        issuers = eligible.sort_values("mthprevcap").drop_duplicates(
            "gvkey", keep="last"
        )
        payout = (
            float(issuers.dvc_sum.sum() / issuers.ni_sum.sum())
            if len(issuers) and issuers.ni_sum.sum() > 0
            else np.nan
        )
        record.update(
            date=date,
            industry_id=int(industry),
            industry_name=labels[industry],
            portfolio="All",
            payout_ratio=payout,
            accounting_firms=len(issuers),
            accounting_cap_coverage=float(
                eligible.mthprevcap.sum() / g.mthprevcap.sum()
            ),
        )
        records.append(record)
        if len(issuers) < minimum * 2:
            continue
        # Median split by issuer, tie handling never separates equal payout scores.
        threshold = issuers.payout.median()
        low = set(issuers.loc[issuers.payout <= threshold, "gvkey"])
        high = set(issuers.loc[issuers.payout > threshold, "gvkey"])
        if min(len(low), len(high)) < minimum:
            continue
        for label, members in [("Low", low), ("High", high)]:
            block = eligible[eligible.gvkey.isin(members)]
            rec = portfolio_month(block, cfg["minimum_market_cap_coverage"])
            companies = issuers[issuers.gvkey.isin(members)]
            rec.update(
                date=date,
                industry_id=int(industry),
                industry_name=labels[industry],
                portfolio=label,
                payout_ratio=float(companies.dvc_sum.sum() / companies.ni_sum.sum()),
                accounting_firms=len(companies),
                accounting_cap_coverage=record["accounting_cap_coverage"],
            )
            records.append(rec)
    monthly = pd.DataFrame(records)
    # Equal industry weights on both sides, only months when every industry has both.
    all_ids = set(labels)
    neutral = []
    for date, g in monthly[monthly.portfolio.isin(["Low", "High"])].groupby("date"):
        if any(
            set(g[g.portfolio == label].industry_id) != all_ids
            for label in ["Low", "High"]
        ):
            continue
        for label in ["Low", "High"]:
            block = g[g.portfolio == label]
            if block[["total_return", "price_return"]].isna().any().any():
                continue
            neutral.append(
                {
                    "date": date,
                    "industry_id": 0,
                    "industry_name": "Industry-neutral",
                    "portfolio": label,
                    "total_return": block.total_return.mean(),
                    "price_return": block.price_return.mean(),
                    "distribution_yield": block.distribution_yield.mean(),
                    "firm_count": int(block.firm_count.sum()),
                    "security_count": int(block.security_count.sum()),
                    "market_cap_coverage": block.market_cap_coverage.min(),
                    "accounting_cap_coverage": block.accounting_cap_coverage.min(),
                    "eligible_cap": block.eligible_cap.sum(),
                    "payout_ratio": np.nan,
                    "accounting_firms": int(block.accounting_firms.sum()),
                    "quality_flags": "",
                }
            )
    monthly = pd.concat([monthly, pd.DataFrame(neutral)], ignore_index=True)
    # Market-wide payout sorts on the same eligible universe, for comparison.
    market = []
    for date, g in s.groupby("date"):
        rec = portfolio_month(g, cfg["minimum_market_cap_coverage"])
        rec.update(
            date=date,
            industry_id=-2,
            industry_name="Aggregate market",
            portfolio="All",
            payout_ratio=np.nan,
            accounting_firms=0,
            accounting_cap_coverage=np.nan,
        )
        market.append(rec)
    for date, g in s[s.payout.notna() & s.gvkey.notna()].groupby("date"):
        issuers = g.sort_values("mthprevcap").drop_duplicates("gvkey", keep="last")
        if len(issuers) < 2 * minimum:
            continue
        threshold = issuers.payout.median()
        for label, mask in [
            ("Low", issuers.payout <= threshold),
            ("High", issuers.payout > threshold),
        ]:
            companies = issuers[mask]
            if len(companies) < minimum:
                continue
            block = g[g.gvkey.isin(companies.gvkey)]
            rec = portfolio_month(block, cfg["minimum_market_cap_coverage"])
            rec.update(
                date=date,
                industry_id=-1,
                industry_name="Market-wide payout sort",
                portfolio=label,
                payout_ratio=float(companies.dvc_sum.sum() / companies.ni_sum.sum()),
                accounting_firms=len(companies),
                accounting_cap_coverage=np.nan,
            )
            market.append(rec)
    monthly = pd.concat([monthly, pd.DataFrame(market)], ignore_index=True)
    diagnostics = {
        "stock_rows": len(stocks),
        "excluded_initial_gap_or_missing_industry_weight": excluded,
        "ambiguous_link_stock_months": ambiguous,
        "duplicate_issuer_fiscal_rows_excluded": duplicate_accounts,
        "eligible_payout_stock_months": int(s.payout.notna().sum()),
        "retained_stock_months": len(s),
        "delisting_months_retained": int(
            (s.mthdelflg.notna() & s.mthdelflg.ne("N")).sum()
        ),
        "distribution_definition": cfg["distribution_measure"],
    }
    return monthly, diagnostics


def annualize(monthly, cpi, cfg):
    """Accumulate distributions in a common price-only unit; no index-dollar mixing.

    A monthly unit pays P_previous*(R-Rx) and has ex-distribution value
    P_previous*(1+Rx). Cash is withdrawn, not reinvested. Annual return uses
    ending unit price plus the year's distributions, then year-end deflation.
    """
    cpi = cpi.copy()
    cpi.index = pd.to_datetime(cpi.index) + pd.offsets.MonthEnd(0)
    rows = []
    for (industry, name, label), g in monthly.groupby(
        ["industry_id", "industry_name", "portfolio"]
    ):
        g = g.sort_values("date").set_index("date")
        g = g.reindex(pd.date_range(g.index.min(), g.index.max(), freq="ME"))
        # Restart a unit after a broken month, but never bridge it in regressions.
        unit = 1.0
        segment = 0
        previous_valid = False
        monthly_rows = []
        for date, r in g.iterrows():
            valid = (
                np.isfinite(r.price_return)
                and np.isfinite(r.distribution_yield)
                and r.price_return > -1
                and r.distribution_yield >= 0
            )
            if not valid:
                previous_valid = False
                segment += 1
                unit = 1.0
                continue
            if not previous_valid:
                unit = 1.0
            d = unit * r.distribution_yield
            price = unit * (1 + r.price_return)
            monthly_rows.append(
                {
                    "date": date,
                    "year": date.year,
                    "P": price,
                    "D": d,
                    "start_P": unit,
                    "segment": segment,
                    "firm_count": r.firm_count,
                    "market_cap_coverage": r.market_cap_coverage,
                    "accounting_cap_coverage": r.accounting_cap_coverage,
                    "payout_ratio": r.payout_ratio,
                }
            )
            unit = price
            previous_valid = True
        m = pd.DataFrame(monthly_rows)
        if m.empty:
            continue
        for year, block in m.groupby("year"):
            if (
                year > cfg["annual_end_year"]
                or len(block) != 12
                or block.segment.nunique() != 1
            ):
                continue
            end = block.iloc[-1]
            start = block.iloc[0]
            cend = cpi.get(pd.Timestamp(year=year, month=12, day=31), np.nan)
            cstart = cpi.get(pd.Timestamp(year=year - 1, month=12, day=31), np.nan)
            if not np.isfinite(cend) or not np.isfinite(cstart):
                raise ValueError("CPI does not cover full annual endpoints")
            d = block.D.sum()
            p = end.P
            rows.append(
                {
                    "industry_id": int(industry),
                    "industry_name": name,
                    "portfolio": label,
                    "year": int(year),
                    "segment": int(end.segment),
                    "price_unit": p,
                    "effective_distribution_unit": d,
                    "real_price_unit": p / cend,
                    "real_distribution_unit": d / cend,
                    "r": np.log((p + d) / start.start_P * cstart / cend),
                    "dp": np.log(d / p) if d > 0 else np.nan,
                    "dividend_yield": d / p,
                    "payout_ratio": end.payout_ratio,
                    "firm_count": int(block.firm_count.min()),
                    "market_cap_coverage": float(block.market_cap_coverage.min()),
                    "accounting_cap_coverage": float(
                        block.accounting_cap_coverage.min()
                    ),
                    "quality_flags": "effective_distribution_proxy"
                    + (";zero_distribution" if d <= 0 else ""),
                }
            )
    return pd.DataFrame(rows)


def build():
    cfg = config()
    base = cache_dir()
    RESULTS.mkdir(parents=True, exist_ok=True)
    stocks = pd.concat(
        [pd.read_parquet(p) for p in sorted(base.glob("stocks_*.parquet"))],
        ignore_index=True,
    )
    accounts = pd.read_parquet(base / "accounting.parquet")
    links = pd.read_parquet(base / "links.parquet")
    monthly, diagnostics = construct(
        stocks, accounts, links, (base / "industry.txt").read_text(), cfg
    )
    cpi_frame = pd.read_csv(base / "cpi.csv")
    cpi = pd.Series(
        pd.to_numeric(cpi_frame.iloc[:, 1], errors="coerce").values,
        index=pd.to_datetime(cpi_frame.iloc[:, 0]),
    )
    annual = annualize(monthly, cpi, cfg)
    monthly.to_parquet(RESULTS / "monthly.parquet", index=False)
    annual.to_csv(RESULTS / "annual.csv", index=False)
    diagnostics["annual_rows"] = len(annual)
    diagnostics["annual_range"] = [int(annual.year.min()), int(annual.year.max())]
    write_json(RESULTS / "construction.json", diagnostics)
    # A diagnostic, not an assertion that the unadjusted event sum is a valid yield.
    cash = pd.concat(
        [pd.read_parquet(p) for p in sorted(base.glob("cash_*.parquet"))],
        ignore_index=True,
    )
    cash["date"] = pd.to_datetime(cash.disexdt) + pd.offsets.MonthEnd(0)
    usd = cash[(cash.distype == "CD") & (cash.dispaymenttype == "USD")].copy()
    usd["disdivamt"] = pd.to_numeric(usd.disdivamt, errors="coerce")
    summed = (
        usd.groupby(["permno", "date"]).disdivamt.sum().rename("unadjusted_cash_amount")
    )
    check = stocks.copy()
    check["date"] = pd.to_datetime(check.mthcaldt) + pd.offsets.MonthEnd(0)
    check = check.merge(summed, on=["permno", "date"], how="left")
    check["unadjusted_cash_yield"] = (
        check.unadjusted_cash_amount.fillna(0) / check.mthprevprc
    )
    check["effective_yield"] = check.mthret - check.mthretx
    check["absolute_gap"] = (check.unadjusted_cash_yield - check.effective_yield).abs()
    diagnostic = check.groupby(check.date.dt.year).agg(
        stock_months=("permno", "size"),
        median_yield_gap=("absolute_gap", "median"),
        p95_yield_gap=("absolute_gap", lambda x: x.quantile(0.95)),
    )
    diagnostic.to_csv(RESULTS / "cash_diagnostics.csv")
    print(diagnostics, flush=True)
