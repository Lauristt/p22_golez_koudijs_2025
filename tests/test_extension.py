"""Forecast timing, independent OLS, paired uncertainty and portable outputs."""

import json
from html.parser import HTMLParser
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import statsmodels.api as sm

from p22.extension import MODELS, evaluate, forecast, load_config


def sample():
    rng = np.random.default_rng(6)
    years = np.arange(1946, 2023)
    return pd.DataFrame(
        {
            "target_year": years,
            "origin_year": years - 1,
            "dp_log": rng.normal(-3, 0.4, len(years)),
            "payout": rng.uniform(0.2, 0.8, len(years)),
            "ret_next": rng.normal(0.06, 0.2, len(years)),
            "payout_first_year": years - 11,
            "payout_last_year": years - 2,
        }
    )


def test_forecasts_match_independent_uncentered_statsmodels():
    data = sample()
    ledger, _ = forecast(data, load_config())
    for year in [1981, 2001, 2022]:
        train = data[data.target_year < year]
        test = data[data.target_year == year]

        # Uncentered interactions span the same design; verify independently.
        def uncentered(f):
            return np.column_stack(
                [np.ones(len(f)), f.dp_log, f.payout, f.dp_log * f.payout]
            )

        expected = (
            sm.OLS(train.ret_next, uncentered(train)).fit().predict(uncentered(test))[0]
        )
        got = ledger[
            (ledger.target_year == year) & (ledger.model == "Payout interaction")
        ]
        assert got.forecast.iloc[0] == pytest.approx(expected, abs=1e-12)
        mean = ledger[
            (ledger.target_year == year) & (ledger.model == "Historical mean")
        ]
        assert mean.forecast.iloc[0] == pytest.approx(train.ret_next.mean())
        assert got.train_n.iloc[0] == year - 1946


def test_future_outcomes_and_predictors_cannot_change_prior_forecasts():
    data = sample()
    base, coefficients = forecast(data, load_config())
    changed = data.copy()
    changed.loc[changed.target_year >= 2000, "ret_next"] += 10
    changed.loc[changed.origin_year >= 2000, ["dp_log", "payout"]] *= 2
    new, new_coefficients = forecast(changed, load_config())
    cols = ["model", "target_year", "forecast", "train_end"]
    pd.testing.assert_frame_equal(
        base.loc[base.target_year <= 2000, cols], new.loc[new.target_year <= 2000, cols]
    )
    pd.testing.assert_frame_equal(
        coefficients[coefficients.target_year <= 2000],
        new_coefficients[new_coefficients.target_year <= 2000],
    )
    assert not np.allclose(
        base[base.target_year > 2000].forecast, new[new.target_year > 2000].forecast
    )


def test_missing_evaluation_year_is_not_silently_dropped():
    with pytest.raises(ValueError, match="missing years"):
        forecast(sample().query("target_year != 2000"), load_config())


def test_paired_bootstrap_identical_losses_have_zero_interval():
    ledger, _ = forecast(sample(), load_config())
    ledger["error"] = 0.1
    metrics, comparisons = evaluate(ledger, load_config())
    assert (metrics[["r2_vs_mean", "r2_vs_yield"]] == 0).all().all()
    assert (comparisons[["mse_gain_log_pp_squared", "lower", "upper"]] == 0).all().all()


def test_bootstrap_reproducible_and_metric_denominator_correct():
    ledger, _ = forecast(sample(), load_config())
    cfg = load_config()
    metrics, intervals = evaluate(ledger, cfg)
    pd.testing.assert_frame_equal(intervals, evaluate(ledger, cfg)[1])
    errors = ledger.pivot(index="target_year", columns="model", values="error")
    for model in MODELS:
        expected = (
            1 - (errors[model] ** 2).sum() / (errors["Dividend yield"] ** 2).sum()
        )
        assert metrics.set_index("model").loc[model, "r2_vs_yield"] == pytest.approx(
            expected
        )


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in ("href", "src") and value:
                self.links.append(value)


@pytest.mark.skipif(
    not Path("docs/review/index.html").exists(), reason="Build site first"
)
def test_review_links_and_no_machine_paths():
    root = Path("docs/review")
    for file in root.rglob("*.html"):
        content = file.read_text()
        assert "/Users/" not in content and "file://" not in content
        parser = Links()
        parser.feed(content)
        for link in parser.links:
            if ":" in link or link.startswith("#"):
                continue
            assert (file.parent / link.split("#")[0]).exists(), (file, link)
    manifest = json.loads((root / "replication/extension/manifest.json").read_text())
    assert all(not Path(k).is_absolute() for k in manifest["code_sha256"])
