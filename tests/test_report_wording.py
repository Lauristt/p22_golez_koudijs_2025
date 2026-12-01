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
