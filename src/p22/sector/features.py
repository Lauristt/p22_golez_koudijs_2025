"""Prepare payout signals, historical eligibility and issuer assignments from tidy data."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..common import CLEAN, ROOT, write_json
from .clean import industry_map, tidy_accounts
from .data import RESULTS, cache_dir, config


def accounting_features(frame, cfg):
    """Compute each issuer's trailing payout ratio and when it became public.

    The payout ratio is the sum of common dividends over the sum of net income
    across ``payout_window_years`` consecutive fiscal years. It is only defined
    when the window has no gaps, summed income is positive and summed dividends are
    non-negative. ``available_date`` is the latest of the fiscal year end plus the
    configured reporting lag and the Compustat publication dates.
    """
    f, duplicate_count = tidy_accounts(frame, cfg)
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
    release = pd.concat([conservative, f.pdate, f.fdate], axis=1).max(axis=1)
    # A trailing-window signal cannot precede any constituent's release. This
    # matters when older periods are published after the terminal fiscal period.
    f["_release_ns"] = release.astype("int64")
    available_ns = f.groupby("gvkey", sort=False)._release_ns.transform(
        lambda x: x.rolling(h, min_periods=1).max()
    )
    f["available_date"] = pd.to_datetime(available_ns)
    f = f.drop(columns="_release_ns")
    return f, duplicate_count


def attach_accounting(stocks, accounts, links, timing="reporting_availability"):
    """Join date-valid links, then select accounts using the requested timing rule."""
    s = stocks.copy()
    s["formation_date"] = s.date - pd.offsets.MonthEnd(1)
    link = links.copy()
    link["permno"] = pd.to_numeric(link.lpermno, errors="coerce")
    link = link.dropna(subset=["permno"])
    link["permno"] = link.permno.astype(int)
    link["linkdt"] = pd.to_datetime(link.linkdt)
    link["linkenddt"] = pd.to_datetime(link.linkenddt).fillna(
        pd.Timestamp.max.normalize()
    )
    s["_row"] = np.arange(len(s))
    joined = s[["_row", "permno", "formation_date"]].merge(
        link, on="permno", how="inner"
    )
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
    if timing == "prior_calendar_year":
        # Retrospective annual formation: keep publication dates as provenance,
        # but select the last fiscal close in the prior calendar year.
        available["_account_year"] = available.datadate.dt.year
        available = available.sort_values("datadate").drop_duplicates(
            ["gvkey", "_account_year"], keep="last"
        )
        s["_account_year"] = s.date.dt.year - 1
        linked = s.merge(
            available, on=["gvkey", "_account_year"], how="left", validate="many_to_one"
        ).drop(columns="_account_year")
        return linked, ambiguous_n
    if timing != "reporting_availability":
        raise ValueError(f"Unknown accounting timing: {timing}")
    # Multiple accounting periods released on the same date: use latest fiscal period.
    available = available.sort_values(["datadate"]).drop_duplicates(
        ["gvkey", "available_date"], keep="last"
    )
    # A delayed older fiscal period must not replace a newer period already
    # available. Keep only releases advancing the issuer's fiscal-period frontier.
    available = available.sort_values(["gvkey", "available_date", "datadate"])
    frontier = available.groupby("gvkey").datadate.cummax()
    available = available[available.datadate == frontier]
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


def cash_yields(events):
    """Cash per beginning-of-month share, adjusted for splits before the ex-date.

    A cumulative share factor falls from 4 to 1 across a four-for-one split.
    Thus previous_factor / ex_date_factor is shares held per original share.
    Ex-date cash is divided by the absolute preceding month-end stock price.
    """
    d = events.copy()
    for col in ["disdivamt", "dlycumfacshr", "previous_share_factor", "previous_price"]:
        d[col] = pd.to_numeric(d[col], errors="coerce")
    d["date"] = pd.to_datetime(d.disexdt) + pd.offsets.MonthEnd(0)
    d["valid_cash_event"] = (
        (d.disdivamt >= 0)
        & (d.dlycumfacshr > 0)
        & (d.previous_share_factor > 0)
        & (d.previous_price.abs() > 0)
    )
    d["cash_yield"] = (
        (d.disdivamt * d.previous_share_factor / d.dlycumfacshr)
        / d.previous_price.abs()
    ).where(d.valid_cash_event)
    grouped = d.groupby(["permno", "date"]).agg(
        cash_yield=("cash_yield", lambda x: x.sum(min_count=1)),
        cash_events=("disseqnbr", "size"),
        cash_events_valid=("valid_cash_event", "sum"),
    )
    grouped.loc[grouped.cash_events_valid != grouped.cash_events, "cash_yield"] = np.nan
    return grouped.reset_index(), d


def build(
    *, cfg=None, inputs=None, stock_output=None, results=None, industry_path=None
):
    """Build research features, timing choices, universe flags and diagnostics."""
    cfg = config() if cfg is None else dict(cfg)
    base = cache_dir()
    inputs = Path(inputs) if inputs is not None else CLEAN / "sector_inputs"
    stock_output = (
        Path(stock_output)
        if stock_output is not None
        else CLEAN / "sector_stock_months.parquet"
    )
    results = Path(results) if results is not None else RESULTS
    industry_path = (
        Path(industry_path) if industry_path is not None else base / "industry.txt"
    )
    stock_output.parent.mkdir(parents=True, exist_ok=True)
    results.mkdir(parents=True, exist_ok=True)
    stocks = pd.read_parquet(inputs / "stocks.parquet")
    events = pd.read_parquet(inputs / "cash_events.parquet")
    metadata = json.loads((inputs / "metadata.json").read_text())
    cash, events = cash_yields(events)
    s = stocks.merge(cash, on=["permno", "date"], how="left", validate="one_to_one")
    s.loc[s.cash_events.isna(), "cash_yield"] = 0.0
    s["cash_events"] = s.cash_events.fillna(0).astype(int)
    s = s.sort_values(["permno", "date"])
    months = s.date.dt.year * 12 + s.date.dt.month
    lagged = s.groupby("permno").siccd.shift()
    usable = (
        (months - months.groupby(s.permno).shift() == 1)
        & lagged.between(1, 9999)
        & (s.mthprevcap > 0)
    )
    s["lagged_sic"] = lagged
    lookup, labels = industry_map(industry_path.read_text())
    s = s[usable].copy()
    s["industry_id"] = lookup[s.lagged_sic.astype(int)]
    accounts, duplicates = accounting_features(
        pd.read_parquet(inputs / "accounts.parquet"), cfg
    )
    duplicates = metadata["duplicate_issuer_fiscal_rows_excluded"]
    accounts["positive_dividend_years"] = accounts.groupby("gvkey").dvc.transform(
        lambda x: x.gt(0).rolling(10, min_periods=10).sum()
    )
    s, ambiguous = attach_accounting(
        s,
        accounts,
        pd.read_parquet(inputs / "links.parquet"),
        timing=cfg["accounting_timing"],
    )
    s = s.merge(
        accounts[["gvkey", "datadate", "positive_dividend_years"]],
        on=["gvkey", "datadate"],
        how="left",
        validate="many_to_one",
    )
    # Calendar-year CRSP payer history, excluding the formation/current year.
    paid = stocks[["permno", "date"]].merge(cash, on=["permno", "date"], how="left")
    paid["year"] = paid.date.dt.year
    annual = paid.groupby(["permno", "year"]).agg(
        dividend_paid=("cash_yield", lambda x: bool((x > 0).any()))
    )
    history = []
    for permno, g in annual.reset_index().groupby("permno", sort=False):
        g = g.set_index("year").reindex(range(int(g.year.min()), int(g.year.max()) + 1))
        count = (
            g.dividend_paid.eq(True)
            .astype(int)
            .rolling(10, min_periods=10)
            .sum()
            .shift(1)
        )
        history.append(
            pd.DataFrame(
                {
                    "permno": permno,
                    "year": count.index,
                    "cash_payer_years": count.values,
                }
            )
        )
    s["year"] = s.date.dt.year
    s = s.merge(
        pd.concat(history, ignore_index=True),
        on=["permno", "year"],
        how="left",
        validate="many_to_one",
    )
    s["paper_eligible"] = (
        s.payout.notna()
        & s.gvkey.notna()
        & (s.cash_payer_years == 10)
        & (s.positive_dividend_years == 10)
    )
    issuer_industry = (
        s[s.gvkey.notna()]
        .sort_values("mthprevcap")
        .drop_duplicates(["date", "gvkey"], keep="last")[
            ["date", "gvkey", "industry_id"]
        ]
        .rename(columns={"industry_id": "issuer_industry"})
    )
    s = s.merge(
        issuer_industry, on=["date", "gvkey"], how="left", validate="many_to_one"
    )
    s["industry_id"] = s.issuer_industry.fillna(s.industry_id).astype(int)
    s["industry_name"] = s.industry_id.map(labels)
    s.to_parquet(stock_output, index=False)
    # Counts are measured, not asserted to match an invented expected attrition rate.
    counts = (
        stocks.groupby(stocks.date.dt.year).size().rename("raw_stock_months").to_frame()
    )
    counts["valid_lagged_industry_and_cap"] = s.groupby("year").size()
    counts["linked_accounting"] = s[s.payout.notna()].groupby("year").size()
    counts["ten_year_payers"] = s[s.paper_eligible].groupby("year").size()
    counts.fillna(0).astype(int).rename_axis("year").to_csv(
        results / "filter_counts.csv"
    )
    relevant = events.merge(s[["permno", "date"]], on=["permno", "date"], how="inner")
    unmatched = float((~relevant.valid_cash_event).mean())
    gap = (s.mthret - s.mthretx - s.cash_yield).abs()
    diagnostics = {
        "stock_rows": len(stocks),
        "retained_stock_months": len(s),
        "ambiguous_link_stock_months": ambiguous,
        "duplicate_issuer_fiscal_rows_excluded": duplicates,
        "accounting_timing": cfg["accounting_timing"],
        "delisting_months_retained": int(
            (s.mthdelflg.notna() & s.mthdelflg.ne("N")).sum()
        ),
        "cash_events": len(relevant),
        "unmatched_cash_event_fraction": unmatched,
        "median_cash_effective_gap": float(gap.median()),
        "distribution_definition": "Split-adjusted USD cash dividends on ex-dates; cash withdrawn monthly.",
        "calendar_payer_history_start": int(stocks.date.dt.year.min()),
    }
    write_json(results / "cleaning.json", diagnostics)
    thresholds = json.loads((ROOT / "config/data_validation.json").read_text())
    if unmatched > thresholds["unmatched_cash_event_fraction_maximum"]:
        raise ValueError(
            "Cash-event matching failed the predeclared data gate; inspect cleaning.json"
        )
