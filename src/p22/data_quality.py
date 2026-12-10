"""Validate observed data identities and independent cash fields; render the evidence."""

import json

import numpy as np
import pandas as pd

from .common import CLEAN, OUT, ROOT, write_json
from .figures import save, theme
from .sector.data import RESULTS

QUALITY = OUT.parent / "quality"


def build():
    """Apply registered gates, retain failures, and produce a table and figure."""
    cfg = json.loads((ROOT / "config/data_validation.json").read_text())
    QUALITY.mkdir(parents=True, exist_ok=True)
    rows = []

    def check(name, value, limit, meaning):
        rows.append(
            dict(
                check=name,
                observed=float(value),
                tolerance=float(limit),
                passed=bool(value <= limit),
                meaning=meaning,
            )
        )

    strips = pd.read_parquet(CLEAN / "strips.parquet")
    gap = np.max(abs(strips.CPI.pct_change().iloc[1:] - strips.Inflation.iloc[1:]))
    check(
        "Inflation reconciles with CPI",
        gap,
        cfg["identity_absolute_tolerance"],
        "Independent CPI and reported inflation agree.",
    )
    source = pd.read_parquet(CLEAN / "portfolios.parquet")
    counts = source.pivot(index="year", columns="portfolio", values="n_stocks")
    check(
        "Author tercile counts sum to all",
        abs(counts[["Low", "Medium", "High"]].sum(axis=1) - counts.All).max(),
        0,
        "All eligible firms are allocated once.",
    )
    stock = pd.read_parquet(CLEAN / "sector_stock_months.parquet")
    check(
        "Clean stock-month duplicate keys",
        stock.duplicated(["permno", "date"]).sum(),
        0,
        "A security cannot receive duplicate return weight.",
    )
    audit = json.loads((RESULTS / "construction.json").read_text())
    check(
        "Cash event matching failure fraction",
        audit["unmatched_cash_event_fraction"],
        cfg["unmatched_cash_event_fraction_maximum"],
        "Ex-date factors and preceding prices are available for eligible cash events.",
    )
    check(
        "Portfolio weights sum to one",
        audit["max_weight_sum_error"],
        cfg["weight_sum_tolerance"],
        "Weights conserve invested portfolio value.",
    )
    check(
        "Monthly cash return identity",
        audit["max_monthly_cash_identity_error"],
        cfg["identity_absolute_tolerance"],
        "Unit price change and withdrawn cash reconcile to the constructed holding return.",
    )
    # Unlike the constructed identity, this compares separate CRSP return and event fields.
    cash = stock[stock.cash_yield > 0].copy()
    cash["cash_effective_gap"] = (cash.mthret - cash.mthretx - cash.cash_yield).abs()
    check(
        "Cash versus effective yield: paying months",
        cash.cash_effective_gap.median(),
        cfg["maximum_median_monthly_cash_vs_effective_yield_gap"],
        "Small differences are expected from ex-date reinvestment; large gaps indicate unit/action errors.",
    )
    from .coverage import annual_coverage
    from .sector.data import config as sector_config

    monthly = pd.read_parquet(RESULTS / "monthly.parquet")
    annual = pd.read_csv(RESULTS / "annual.csv")
    omissions = annual_coverage(monthly, annual, sector_config()["annual_end_year"])
    omissions.to_csv(QUALITY / "annual_coverage.csv", index=False)
    check(
        "Unexplained annual omissions",
        int(omissions.reason.eq("unexplained omission").sum()),
        cfg["maximum_unexplained_annual_omissions"],
        "Every omitted annual outcome has a recorded formation, month or return-coverage reason.",
    )
    annual_gap = (
        cash.groupby("year")
        .cash_effective_gap.agg(["median", "max", lambda x: x.quantile(0.95)])
        .rename(columns={"<lambda_0>": "p95"})
    )
    annual_gap.to_csv(QUALITY / "cash_reconciliation.csv")
    frame = pd.DataFrame(rows)
    frame.to_csv(QUALITY / "checks.csv", index=False)
    frame.to_html(
        QUALITY / "checks.html",
        index=False,
        border=0,
        float_format=lambda x: f"{x:.3g}",
    )
    counts = pd.read_csv(RESULTS / "filter_counts.csv")
    counts.to_csv(QUALITY / "coverage.csv", index=False)
    monthly = pd.read_parquet(RESULTS / "monthly.parquet")
    coverage = (
        monthly[monthly.industry_id > 0]
        .groupby(["industry_name", "portfolio"])
        .agg(
            first_month=("date", "min"),
            last_month=("date", "max"),
            observed_months=("date", "size"),
            failed_months=("quality_flags", lambda s: int(s.fillna("").ne("").sum())),
        )
    )
    coverage.to_csv(QUALITY / "industry_coverage.csv")
    theme()
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 1, figsize=(7, 6), layout="constrained")
    for column, color, style, label in [
        ("raw_stock_months", "#B6B6B0", ":", "Raw common shares"),
        ("linked_accounting", "#404040", "--", "Usable accounting"),
        ("ten_year_payers", "#1F6F5F", "-", "Ten-year payers"),
    ]:
        axes[0].plot(counts.year, counts[column], color=color, ls=style, label=label)
    axes[0].set(
        ylabel="Stock-month observations",
        title="The dividend-history screen changes the research universe",
    )
    axes[0].legend(fontsize=8)
    axes[1].plot(
        annual_gap.index,
        annual_gap["median"],
        color="#1F6F5F",
        label="Median absolute gap",
    )
    axes[1].plot(
        annual_gap.index,
        annual_gap.p95,
        color="#5E6462",
        ls="--",
        label="95th percentile",
    )
    axes[1].axhline(
        cfg["maximum_median_monthly_cash_vs_effective_yield_gap"],
        color="#404040",
        ls=":",
        label="Median acceptance limit",
    )
    axes[1].set(
        xlabel="Calendar year",
        ylabel="Monthly yield difference",
        title="Cash-event yields reconcile approximately with independent return fields",
    )
    axes[1].legend(fontsize=8)
    save(fig, "data_validation", QUALITY)
    passed = bool(frame.passed.all())
    caption = (
        f"{int(frame.passed.sum())} of {len(frame)} registered checks pass. "
        f"The median cash-versus-effective yield gap on dividend-paying months is {cash.cash_effective_gap.median():.6f}; "
        "cash withdrawals and daily dividend reinvestment are different conventions. "
        "The coverage panel records observed filter attrition, not an assumed target count. "
        "A passing identity does not establish exact equivalence to the authors' stock-selection procedure."
    )
    write_json(
        QUALITY / "summary.json",
        dict(passed=passed, caption=caption, registration=cfg["status"]),
    )
    if not passed:
        raise ValueError("Registered data-quality gates failed; see quality/checks.csv")
