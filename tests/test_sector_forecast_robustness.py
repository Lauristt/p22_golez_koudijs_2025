"""Forecast robustness: Clark-West, FDR, Campbell-Thompson restrictions, CER, start years."""

import math

import numpy as np
import pandas as pd
import pytest

from p22.sector.forecast import POOLED, features, forecast
from p22.sector.forecast_robustness import (
    allocations,
    benjamini_hochberg,
    clark_west,
    economic_value,
    effective_slope,
    restricted,
    restricted_scores,
    start_years,
    summary,
)

CFG = {
    "evaluation_start": 1996,
    "evaluation_end": 2025,
    "minimum_training_pairs": 20,
    "bootstrap_block_years": 5,
    "bootstrap_draws": 100,
    "bootstrap_seed": 2026,
    "interval_level": 0.95,
    "perturbation_year": 2006,
}
RCFG = {
    "start_years": [1991, 1996, 2006],
    "risk_aversion": 3,
    "weight_bounds": [0.0, 1.5],
    "test_level": 0.05,
}
YEARS = range(1970, 2026)
RATES = pd.DataFrame(
    {"exante_log_real": 0.01, "realized_real": 0.01}, index=pd.Index(YEARS, name="year")
)


def annual(seed=0, industries=(1, 2), slope=0.1):
    rng = np.random.default_rng(seed)
    rows = []
    for industry in industries:
        for portfolio, base in [("Low", 0.3), ("High", 0.7), ("All", 0.5)]:
            dp = -3.5 + np.cumsum(rng.normal(0, 0.1, len(YEARS)))
            payout = base + rng.normal(0, 0.05, len(YEARS))
            r = rng.normal(0.05, 0.15, len(YEARS))
            r[1:] += slope * (dp[:-1] + 3.5)
            for i, year in enumerate(YEARS):
                rows.append(
                    dict(
                        industry_id=industry,
                        industry_name=f"Industry {industry}",
                        portfolio=portfolio,
                        year=year,
                        segment=0,
                        r=r[i],
                        dp=dp[i],
                        payout_ratio=payout[i],
                    )
                )
    return pd.DataFrame(rows)


def ledger_rows(rows):
    return pd.DataFrame(
        rows,
        columns=[
            "scope_id",
            "scope",
            "scope_portfolio",
            "industry_id",
            "portfolio",
            "model",
            "target_year",
            "actual",
            "forecast",
        ],
    )


def test_clark_west_matches_hand_computation():
    rng = np.random.default_rng(1)
    rows = []
    for y in range(2000, 2020):
        actual = rng.normal()
        for m, f in [
            ("Historical mean", 0.0),
            ("Dividend yield", 0.5 * actual + rng.normal(0, 0.1)),
            ("Payout interaction", rng.normal()),
        ]:
            rows.append((1, "S", "All", 1, "All", m, y, actual, f))
    ledger = ledger_rows(rows)
    out = clark_west(ledger, RCFG).set_index(["model", "benchmark"])
    w = ledger.pivot(index="target_year", columns="model", values="forecast")
    a = ledger.groupby("target_year").actual.first()
    fb, fm = w["Historical mean"], w["Dividend yield"]
    f = (a - fb) ** 2 - ((a - fm) ** 2 - (fb - fm) ** 2)
    stat = f.mean() / (f.std(ddof=1) / math.sqrt(len(f)))
    row = out.loc[("Dividend yield", "Historical mean")]
    assert row.cw_statistic == pytest.approx(stat)
    assert row.p_value < 0.01 and row.rejects_at_level


def test_benjamini_hochberg_known_values():
    q = benjamini_hochberg([0.01, 0.04, 0.03, np.nan, 0.5])
    assert q[0] == pytest.approx(0.04)
    assert q[1] == pytest.approx(0.04 * 4 / 3)  # rank 3 of 4
    assert q[2] == pytest.approx(0.04 * 4 / 3)  # 0.06 at rank 2, made monotone
    assert np.isnan(q[3]) and q[4] == pytest.approx(0.5)


def test_effective_slope_reads_interaction_and_skips_sleeve_dummies():
    test = pd.DataFrame({"payout": [0.2, 0.8]})
    centers = pd.Series({"dp": 0.0, "payout": 0.5})
    beta = np.array([9.0, 9.0, 0.4, 0.0, -1.0])  # two sleeve intercepts first
    columns = ["const", "dp", "payout", "interaction"]
    slope = effective_slope(beta, columns, test, centers, pooled=True)
    assert slope == pytest.approx([0.4 + 0.3, 0.4 - 0.3])
    single = effective_slope(
        np.array([1.0, -0.2]), ["const", "dp"], test, centers, False
    )
    assert single == pytest.approx([-0.2, -0.2])


def test_restrictions_revert_wrong_signs_and_respect_the_floor():
    data = features(annual(slope=-0.3))  # true dp slope negative: should revert
    base = forecast(data, CFG)
    rates = RATES.assign(exante_log_real=0.04)
    out = restricted(data, CFG, rates)
    assert (out.forecast >= 0.04 - 1e-12).all()
    keys = ["scope", "industry_id", "portfolio", "target_year"]
    mean = base[base.model == "Historical mean"].set_index(keys).forecast
    dy = out[out.model == "Dividend yield"].set_index(keys).forecast
    reverted = (dy - np.maximum(mean.reindex(dy.index), 0.04)).abs() < 1e-12
    assert reverted.mean() > 0.5
    assert set(out.scope) == set(base.scope) and POOLED in set(out.scope)
    assert len(out) == len(base)


def test_start_years_rescore_one_ledger_that_reproduces_the_baseline():
    data = features(annual())
    base = forecast(data, CFG)
    table, extended = start_years(data, CFG, RCFG)
    keys = ["scope", "industry_id", "portfolio", "model", "target_year"]
    joined = base.merge(extended, on=keys, suffixes=("", "_ext"))
    assert len(joined) == len(base)
    assert (joined.forecast - joined.forecast_ext).abs().max() < 1e-12
    assert sorted(table.evaluation_start.unique()) == RCFG["start_years"]
    assert table.pooled_first_target.min() >= 1991


def test_weights_are_bounded_and_foresight_has_positive_economic_value():
    data = features(annual(industries=(1,)))
    base = forecast(data, CFG)
    a = allocations(base, data, RATES, RCFG)
    assert a.weight.between(*RCFG["weight_bounds"]).all()
    oracle = base.copy()
    good = oracle.model == "Payout interaction"
    oracle.loc[good, "forecast"] = oracle.loc[good, "actual"]
    value = economic_value(oracle, data, RATES, RCFG)
    gain = value[value.model == "Payout interaction"].cer_gain_pp
    assert (gain > 0).all()


def test_report_captions_read_generated_outputs(tmp_path, monkeypatch):
    from p22 import submission

    data = features(annual())
    base = forecast(data, CFG)
    cw = clark_west(base, RCFG)
    rest = restricted_scores(base, restricted(data, CFG, RATES), CFG)
    value = economic_value(base, data, RATES, RCFG)
    starts, _ = start_years(data, CFG, RCFG)
    for name, frame in [
        ("summary", summary(cw, rest, value, RCFG)),
        ("economic_value", value),
        ("start_years", starts),
    ]:
        frame.to_csv(tmp_path / f"{name}.csv", index=False)
    monkeypatch.setattr(submission, "ROBUST", tmp_path)
    text = submission.forecast_robustness_caption()
    pooled = value[(value.scope_id == -99) & (value.model == "Payout interaction")]
    assert f"of {cw.scope_id.ne(-99).sum() // 3} classifications" in text
    assert (
        f"{int((pooled.cer_gain_pp > 0).sum())} of {len(pooled)} sleeves gain" in text
    )
    assert f"first scored years {min(RCFG['start_years'])}-" in text
    assert "over 6 classifications" in submission.start_years_caption()


def test_changed_goyal_bytes_are_reported_and_used(tmp_path, monkeypatch, capsys):
    from p22.sector import forecast_robustness as module

    path = tmp_path / "Data2025.xlsx"
    pd.DataFrame(
        {
            "yyyy": [2000, 2001],
            "tbl": [0.05, 0.02],
            "Rfree": [0.06, 0.03],
            "infl": [0.03, 0.01],
        }
    ).to_excel(path, sheet_name="Annual", index=False)
    monkeypatch.setattr(module, "RAW_GOYAL", path)
    monkeypatch.setattr(module, "SOURCE", {"sha256": "0" * 64, "sheet": "Annual"})
    rates = module.bills()
    assert "Source difference" in capsys.readouterr().out
    assert rates.loc[2000, "exante_log_real"] == pytest.approx(
        math.log1p(0.05) - math.log1p(0.03)
    )
    assert rates.loc[2001, "realized_real"] == pytest.approx(1.03 / 1.01 - 1)
