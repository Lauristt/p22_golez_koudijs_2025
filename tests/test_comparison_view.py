"""Validate comparable industry references and accessible magnitude labels."""

import pandas as pd
import pytest

from p22.sector.comparison_view import comparisons, render


def test_reference_excludes_aggregate_and_different_actual_years():
    annual = []
    estimates = []
    for industry, er, years in [
        (1, 0.2, [2000, 2001, 2002, 2003]),
        (2, 0.6, [2000, 2001, 2002, 2003]),
        (3, 100, [2000, 2001, 2003]),
        (-2, 8, [2000, 2001, 2002, 2003]),
    ]:
        annual += [
            dict(
                industry_id=industry,
                portfolio="All",
                year=y,
                segment=0,
                dp=-3.0,
                r=0.1,
                real_distribution_unit=1.0,
            )
            for y in years
        ]
        estimates.append(
            dict(
                industry_id=industry,
                industry_name=str(industry),
                portfolio="All",
                window="full",
                window_start=2001,
                window_end=2003,
                ER=er,
                n_obs=3,
                ER_lower=-1,
                ER_upper=2,
                EDG=1 - er,
                EDG_lower=-1,
                EDG_upper=2,
                quality_flags="",
            )
        )
    result = comparisons(pd.DataFrame(estimates), pd.DataFrame(annual))
    assert result.reference_mean.eq(0.4).all() and result.reference_count.eq(2).all()
    assert pd.isna(result.loc[result.industry_id == 3, "ER_minus_mean"].iloc[0])
    assert result.loc[result.industry_id == 1, "ER_minus_mean"].iloc[
        0
    ] == pytest.approx(-0.2)
    html = render(result, {})
    assert "Above" in html and "Below" in html and "+7.600" in html
    assert "not significance" in html
