"""Figure 3 across industry payout groups: timing, shared samples and slopes."""

import numpy as np
import pandas as pd
import pytest

from p22.sector.data import config
from p22.sector.estimate import fit, stationary_indices
from p22.sector.payout_slope import (
    build,
    estimate,
    group_pairs,
    groups,
    section,
)


def annual(industries=4, years=range(1960, 2000), noise=0.01, seed=0, sign=-1):
    """Groups whose return predictability, and so ER, moves with payout.

    dp follows an AR(1); next return loads on dp with a slope that falls (sign=-1)
    or rises (sign=1) with payout, and dividend growth is unpredictable, so ER is
    roughly proportional to that slope.
    """
    rng = np.random.default_rng(seed)
    years = list(years)
    rows = []
    for i in range(1, industries + 1):
        for label, payout in [("Low", 0.2 + 0.05 * i), ("High", 0.6 + 0.05 * i)]:
            k = 0.26 + sign * 0.5 * (payout - 0.5)
            x = np.empty(len(years))
            x[0] = -3.0
            for t in range(1, len(years)):
                x[t] = -3 + 0.5 * (x[t - 1] + 3) + rng.normal(0, 0.1)
            r = np.r_[0.05, 0.05 + k * (x[:-1] + 3) + rng.normal(0, noise, len(x) - 1)]
            d = np.exp(np.cumsum(0.02 + rng.normal(0, 0.01, len(years))))
            for t, year in enumerate(years):
                rows.append(
                    {
                        "industry_id": i,
                        "industry_name": f"I{i}",
                        "portfolio": label,
                        "year": year,
                        "segment": 0,
                        "r": r[t],
                        "dp": x[t],
                        "real_distribution_unit": d[t],
                        "payout_ratio": payout,
                    }
                )
    return pd.DataFrame(rows)


def rows(result):
    points, slopes = result
    return points, pd.DataFrame(slopes).set_index(["specification", "sample"])


def test_payout_is_taken_from_the_predictor_year():
    a = annual(industries=1)
    a["payout_ratio"] = a.year / 10_000
    p = group_pairs(a[a.portfolio == "Low"])
    np.testing.assert_allclose(p.payout, (p.year - 1) / 10_000)


def test_industries_missing_a_payout_group_are_excluded():
    a = annual(industries=3)
    a = a[~((a.industry_id == 2) & (a.portfolio == "High"))]
    assert {k[0] for k in groups(a)} == {1, 3}


def test_negative_relationship_is_recovered_with_interval_below_zero():
    points, s = rows(estimate(annual(), config()))
    across = s.loc[("Across groups", "Common years")]
    assert across.n_groups == 8 and across.upper < 0
    assert s.loc[("Within industries", "Common years")].upper < 0
    positive = rows(estimate(annual(sign=1), config()))[1]
    assert positive.loc[("Across groups", "Common years")].lower > 0


def test_slopes_match_hand_calculations_on_the_common_points():
    points, s = rows(estimate(annual(), config()))
    pts = points[points["sample"] == "Common years"]
    x, y = pts.payout_pct.to_numpy(), pts.ER.to_numpy()
    assert s.loc[("Across groups", "Common years")].slope_per_10pp == pytest.approx(
        10 * np.polyfit(x, y, 1)[0]
    )
    low, high = (pts[pts.portfolio == p].reset_index() for p in ["Low", "High"])
    dx, dy = low.payout_pct - high.payout_pct, low.ER - high.ER
    assert s.loc[("Within industries", "Common years")].slope_per_10pp == pytest.approx(
        10 * (dx @ dy) / (dx @ dx)
    )


def test_all_groups_use_common_years_and_identical_bootstrap_draws():
    cfg = config()
    a = annual()
    a = a[~((a.industry_id == 3) & (a.portfolio == "Low") & (a.year < 1965))]
    points, s = rows(estimate(a, cfg))
    pts = points[points["sample"] == "Common years"]
    assert set(pts.start) == {1966} and set(pts.n_obs) == {34}
    assert s.loc[("Across groups", "Common years")].n_years == 34
    years = np.arange(1966, 2000)
    idx = stationary_indices(
        years,
        cfg["bootstrap_draws"],
        cfg["bootstrap_block_years"],
        np.random.default_rng(cfg["bootstrap_seed"]),
    )
    first = group_pairs(a[(a.industry_id == 1) & (a.portfolio == "Low")])
    expected = fit(first.set_index("year").loc[years].reset_index(), cfg, idx)
    row = pts.iloc[0]
    assert (row.industry_id, row.portfolio) == (1, "Low")
    assert row.ER_lower == pytest.approx(expected["ER_lower"])
    assert row.ER_upper == pytest.approx(expected["ER_upper"])


def test_too_few_common_years_reports_only_point_estimates():
    a = annual(years=range(1960, 1975))
    points, s = rows(estimate(a, config()))
    assert list(s.index) == [("Across groups", "Own full samples")]
    assert points["sample"].eq("Own full sample").all()


def test_build_writes_outputs_with_paper_reference_and_exploratory_label(tmp_path):
    annual().to_csv(tmp_path / "annual.csv", index=False)
    paper = pd.DataFrame({"Payout": [30.0, 60.0, 90.0], "ER": [1.0, 0.7, 0.4]})
    paper.to_csv(tmp_path / "figure_3.csv", index=False)
    build(directory=tmp_path, figure_3=tmp_path / "figure_3.csv")
    slopes = pd.read_csv(tmp_path / "payout_slope.csv")
    reference = slopes[slopes.specification == "Paper Figure 3"].iloc[0]
    assert reference.slope_per_10pp == pytest.approx(-0.1)
    assert pd.isna(reference.lower) and reference.n_groups == 3
    for name in ["payout_slope_points.csv", "figures/payout_slope.svg"]:
        assert (tmp_path / name).exists()
    html = section(lambda f: f.to_html(), directory=tmp_path)
    assert "exploratory" in html and "not a preregistered test" in html
    assert "the same sign as the paper (paper's Figure 3: -0.100)" in html
