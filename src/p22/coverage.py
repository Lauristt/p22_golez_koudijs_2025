"""Explain every omitted annual portfolio outcome using construction evidence."""

import numpy as np
import pandas as pd


def annual_coverage(monthly, annual, end_year):
    """Classify missing outcomes; an unexplained complete-year omission is a failure."""
    rows = []
    monthly = monthly.assign(year=monthly.date.dt.year, month=monthly.date.dt.month)
    first = int(monthly.year.min())
    for (industry, name, portfolio), group in monthly.groupby(
        ["industry_id", "industry_name", "portfolio"]
    ):
        observed = set(
            annual.loc[
                (annual.industry_id == industry) & (annual.portfolio == portfolio),
                "year",
            ]
        )
        for year in range(first, end_year + 1):
            g = group[group.year == year]
            months = set(g.month)
            invalid = int(
                (
                    ~np.isfinite(g.total_return) | ~np.isfinite(g.distribution_yield)
                ).sum()
            )
            if year in observed:
                reason = "included"
            elif 1 not in months:
                reason = "no January portfolio under eligibility/minimum-firm rules"
            elif months != set(range(1, 13)):
                reason = "incomplete calendar months or missing industry sleeve"
            elif invalid:
                reason = "invalid monthly returns/cash coverage"
            else:
                reason = "unexplained omission"
            rows.append(
                dict(
                    industry_id=industry,
                    industry_name=name,
                    portfolio=portfolio,
                    year=year,
                    observed_months=len(months),
                    invalid_months=invalid,
                    included=year in observed,
                    reason=reason,
                )
            )
    return pd.DataFrame(rows)
