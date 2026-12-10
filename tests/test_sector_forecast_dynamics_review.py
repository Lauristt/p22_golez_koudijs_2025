"""Dashboard timing and combination section: values read from generated outputs."""

import pandas as pd
import pytest

from p22.sector.forecast import POOLED
from p22.sector.forecast_dynamics_review import (
    ANCHOR,
    SITE_FILES,
    combination_summary,
    dynamics_section,
    episode_table,
)
from p22.site_release import REQUIRED


def episodes():
    rows = []
    for scope, sp, base in [(POOLED, "Pooled", 0), ("Paper-aligned market", "All", 10)]:
        for model, benchmark in [
            ("Dividend yield", "Historical mean"),
            ("Payout interaction", "Dividend yield"),
            ("Payout interaction", "Historical mean"),
        ]:
            rows.append(
                dict(
                    scope=scope,
                    scope_portfolio=sp,
                    model=model,
                    benchmark=benchmark,
                    positive_years=base + 7,
                    n_years=30,
                    best_year=2008,
                    worst_year=1997,
                    largest_year_share=0.1234,
                    peak_year=1996,
                    final_cumulative=-1.1214,
                    final_r2=-0.0457,
                )
            )
    return pd.DataFrame(rows)


def metrics():
    rows = []
    for sid, scope, r2 in [
        (-99, POOLED, -0.026),
        (1, "NoDur", 0.05),
        (2, "Durbl", -0.2),
        (-2, "Paper-aligned market", 0.01),
    ]:
        for model, shift in [
            ("Mean combination", 0),
            ("DMSPE combination", 0.001),
            ("Dividend yield", 0.02),
            ("Payout interaction", -0.03),
        ]:
            value = r2 + shift
            rows.append(
                dict(
                    scope_id=sid,
                    scope=scope,
                    portfolio="All",
                    model=model,
                    r2_oos=value,
                    lower=value - 0.05,
                    upper=value + 0.05,
                )
            )
    return pd.DataFrame(rows)


def write(tmp_path):
    cumulative, combination = tmp_path / "cumulative", tmp_path / "combination"
    cumulative.mkdir()
    combination.mkdir()
    episodes().to_csv(cumulative / "episodes.csv", index=False)
    metrics().to_csv(combination / "metrics.csv", index=False)
    pd.DataFrame(
        {
            "scope_id": [-99, -99, 1],
            "target_year": [1996, 1997, 1996],
            "Dividend yield": [0.5, 0.52, 0.9],
            "Payout interaction": [0.5, 0.48, 0.1],
        }
    ).to_csv(combination / "weights.csv", index=False)
    return cumulative, combination


def test_summary_counts_exclude_pooled_and_report_it_separately():
    s = combination_summary(metrics()).set_index("Forecast")
    # Non-pooled R2 for the mean combination: 0.05, -0.2, 0.01 -> two positive.
    assert s.loc["Mean combination", "Positive OOS R²"] == "2 of 3"
    assert s.loc["Mean combination", "Median OOS R²"] == pytest.approx(0.01)
    assert s.loc["Dividend yield", "Interval above zero"] == 1
    assert s.loc["Mean combination", "Pooled OOS R²"] == "-0.026 [-0.076, 0.024]"
    assert list(s.Combination) == ["Yes", "Yes", "No", "No"]


def test_episode_table_keeps_featured_rows_in_order():
    t = episode_table(episodes())
    assert len(t) == 6
    assert t.Classification.iloc[0].startswith("Pooled")
    assert t["Years with a gain"].iloc[0] == "7 of 30"
    assert t["Years with a gain"].iloc[3] == "17 of 30"


def test_section_reads_outputs_and_links_published_files(tmp_path):
    cumulative, combination = write(tmp_path)
    html = dynamics_section(lambda f: f.to_html(index=False), cumulative, combination)
    assert f'id="{ANCHOR}"' in html
    assert "between 0.48 and 0.50" in html
    assert "gains in 7 of 30 years" in html and "-1.121" in html
    for link in [
        "forecast_cumulative/figures/cumulative_sse.svg",
        "forecast_cumulative/episodes.csv",
        "forecast_combination/metrics.csv",
        "forecast_combination/weights.csv",
    ]:
        assert link in html and link in SITE_FILES


def test_every_dashboard_file_is_release_checked():
    assert {f"sector/{name}" for name in SITE_FILES} <= set(REQUIRED)
