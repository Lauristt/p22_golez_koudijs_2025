"""Ensure refreshed empirical outcomes change report conclusions appropriately."""

import pandas as pd
import pytest

from p22.submission import forecast_interpretation, interval_interpretation


@pytest.mark.parametrize(
    "bounds,expected",
    [
        ((-1, 1), "includes zero"),
        ((0, 1), "includes zero"),
        ((0.1, 0.5), "higher"),
        ((-0.5, -0.1), "lower"),
        ((float("nan"), 1), "unavailable"),
        ((2, 1), "unavailable"),
    ],
)
def test_interval_conclusions(bounds, expected):
    assert expected in interval_interpretation(*bounds)


@pytest.mark.parametrize(
    "interaction,expected", [(1, "lower than"), (3, "higher than"), (2, "equal to")]
)
def test_forecast_rankings(interaction, expected):
    metrics = pd.DataFrame(
        {
            "model": ["Payout interaction", "Dividend yield", "Historical mean"],
            "rmse_log_pp": [interaction, 2, 2],
        }
    )
    result = forecast_interpretation(metrics)
    assert expected + " dividend yield" in result
    assert expected + " historical mean" in result
    assert "not evidence of statistically established" in result


def test_unavailable_forecasts_do_not_claim_a_winner():
    from p22.submission import forecast_caption

    metrics = pd.DataFrame(
        {
            "model": ["Payout interaction", "Dividend yield", "Historical mean"],
            "rmse_log_pp": [float("nan"), 2, 2],
        }
    )
    assert "unavailable" in forecast_caption(metrics)
    metrics.loc[0, "rmse_log_pp"] = float("inf")
    assert "unavailable" in forecast_caption(metrics)


@pytest.mark.parametrize(
    "passed,changed,missing,unexpected,expected",
    [
        (True, [], [], [], "All 257 baseline input files match"),
        (False, ["a", "b"], ["c"], [], "2 of 257 baseline files have changed bytes"),
        (False, [], ["c"], ["d"], "0 of 257 baseline files have changed bytes"),
    ],
)
def test_source_comparison_wording(passed, changed, missing, unexpected, expected):
    from p22.submission import source_comparison_statement

    result = source_comparison_statement(
        dict(
            passed=passed,
            checked_files=257,
            changed=changed,
            missing=missing,
            unexpected=unexpected,
        )
    )
    assert expected in result
    if not passed:
        assert f"{len(missing)} baseline files are missing" in result
        assert f"{len(unexpected)} additional files are present" in result
        assert "do not by themselves establish changed observations" in result


def test_detailed_panels_preserve_every_value_and_identifying_key():
    from p22.submission import detailed_robustness_panels

    frame = pd.DataFrame(
        {
            "scope": ["Industry A", "Industry B"],
            "portfolio": ["Low", "High"],
            "model": ["Interaction"] * 2,
            "benchmark": ["Mean"] * 2,
            **{f"stat_{i}": [i + 0.1, i + 0.2] for i in range(9)},
        }
    )
    panels = list(detailed_robustness_panels(frame))
    for column in frame.columns.difference(["model", "benchmark"]):
        matching = [p for _, p in panels if column in p]
        assert matching
        for panel in matching:
            pd.testing.assert_series_equal(panel[column], frame[column])
    assert all("Interaction" in label and "Mean" in label for label, _ in panels)
    assert all(len(panel.columns) <= 6 for _, panel in panels)


def test_report_coverage_rejects_website_only_statistical_tables():
    from p22.submission import validate_report_coverage

    names = [
        "sector/display_comparisons.csv",
        "sector/comparison.csv",
        "sector/er_uncertainty/diagnostics.csv",
        "sector/er_uncertainty/simulation_metrics.csv",
        "sector/estimates.csv",
        "sector/payout_slope.csv",
        "sector/forecast/metrics.csv",
        "sector/forecast/mechanism.csv",
    ]
    names += [
        f"sector/forecast_robustness/{n}.csv"
        for n in [
            "summary",
            "start_years",
            "clark_west",
            "restricted",
            "economic_value",
        ]
    ]
    names = [
        f"replication/strip_method_comparison/{n}.csv"
        for n in ["estimates", "contrasts", "coverage", "agreement"]
    ] + names
    manifest = [{"kind": "table", "path": n} for n in names]
    validate_report_coverage(manifest)
    with pytest.raises(ValueError, match="economic_value"):
        validate_report_coverage(manifest[:-1])
