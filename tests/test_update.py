"""Splicing the Goyal update onto the authors' U.S. series."""

import numpy as np
import pandas as pd
import pytest

from p22.update_data import splice

SCALE = 2.0


def authors(n=10, start=1910):
    """Authors-style rows: real = nominal / CPI * one fixed scale."""
    year = np.arange(start, start + n)
    cpi = 100 * 1.02 ** np.arange(n)
    p = 50.0 + np.arange(n)
    d = 2.0 + 0.1 * np.arange(n)
    return pd.DataFrame(
        {
            "Year": year,
            "P_nom": p,
            "D_nom": d,
            "P_real": p * SCALE / cpi,
            "D_real": d * SCALE / cpi,
            "CPI": cpi,
            "Recession": 0,
            "D_nom_WG": d,
            "E_nom_WG": 4.0 + 0.1 * np.arange(n),
        }
    )


def goyal(base, extra=3):
    """Goyal-style rows matching ``base`` exactly, then ``extra`` new years."""
    last = base.Year.max()
    new_years = np.arange(last + 1, last + 1 + extra)
    infl = np.r_[np.nan, base.CPI.pct_change().to_numpy()[1:], [0.03] * extra]
    return pd.DataFrame(
        {
            "Year": np.r_[base.Year, new_years],
            "price": np.r_[base.P_nom, 70.0 + np.arange(extra)],
            "d12": np.r_[base.D_nom_WG, 3.0 + np.arange(extra)],
            "e12": np.r_[base.E_nom_WG, 6.0 + np.arange(extra)],
            "infl": infl,
        }
    )


def test_matching_sources_append_new_years_with_chained_cpi():
    base = authors()
    updated, checks = splice(base, goyal(base), end_year=1922)
    assert all(c["passed"] for c in checks)
    assert updated.Year.tolist() == list(range(1910, 1923))
    new = updated[updated.Year > 1919]
    assert new.CPI.to_numpy() == pytest.approx(
        base.CPI.iloc[-1] * 1.03 ** np.arange(1, 4)
    )
    # Real values keep the authors' scale, so real returns splice without a jump.
    assert (new.P_real * new.CPI / new.P_nom).to_numpy() == pytest.approx([SCALE] * 3)
    pd.testing.assert_frame_equal(
        updated.iloc[: len(base)].drop(columns="Source").reset_index(drop=True),
        base.drop(columns="Recession")[updated.columns.drop("Source")],
    )


def test_end_year_limits_the_appended_sample():
    base = authors()
    updated, _ = splice(base, goyal(base), end_year=1920)
    assert updated.Year.max() == 1920


@pytest.mark.parametrize(
    "column, failing",
    [("e12", "E_nom_WG equals Goyal e12"), ("price", "P_nom equals Goyal price")],
)
def test_overlap_disagreement_stops_the_update(column, failing):
    base = authors()
    source = goyal(base)
    source.loc[3, column] *= 1.001
    updated, checks = splice(base, source, end_year=1922)
    assert updated is None
    assert any(c["check"].startswith(failing) and not c["passed"] for c in checks)


def test_missing_end_year_coverage_stops_the_update():
    base = authors()
    updated, checks = splice(base, goyal(base, extra=1), end_year=1925)
    assert updated is None
    assert not next(c for c in checks if "covers END_DATE" in c["check"])["passed"]


def strip_inputs(months=30, new=6, noise=0.0):
    """Authors-style monthly strips plus a rebuilt series covering later months."""
    from p22.update_data import splice_strips  # noqa: F401  (import check)

    rng = np.random.default_rng(0)
    dates = pd.date_range("2020-01-31", periods=months + new, freq="ME")
    level = 80 + 10 * np.sin(np.arange(months + new) / 4)
    div_m = 1.0 + 0.01 * np.arange(months + new)
    authors = pd.DataFrame(
        {
            "Date": dates[:months],
            "SP_500": 4000.0,
            "Div_strip_12m": level[:months] * 0.7,
            "Div_strip_18m": level[:months],
            "Div_m": div_m[:months],
            "Div_a": pd.Series(div_m).rolling(12, min_periods=1).sum()[:months],
            "SP_ret": 0.01,
            "Div_strip_ret": 0.005,
            "CPI": 100.0,
            "Inflation": 0.002,
        }
    )
    rebuilt = pd.DataFrame(
        {
            "ym": dates.to_period("M").astype(str),
            "date": dates,
            "crsp_date": dates,
            "spindx": 4000.0,
            "div_m": div_m,
            "vwretd": 0.01,
            "p12": level * 0.7,
            "p18": level * (1 + noise * rng.standard_normal(len(level))),
            "strip_ret": 0.005,
        }
    )
    goyal = pd.DataFrame({"ym": dates.to_period("M"), "infl": 0.002})
    return authors, rebuilt, goyal


def test_strip_splice_appends_rebuilt_months_after_authors():
    from p22.update_data import splice_strips

    authors, rebuilt, goyal = strip_inputs()
    out, checks = splice_strips(authors, rebuilt, goyal)
    assert all(c["passed"] for c in checks if c["blocking"])
    assert any(c["status"] == "diagnostic" and c["passed"] is None for c in checks)
    assert len(out) == 36 and (out.Source == "OptionMetrics/CRSP").sum() == 6
    # Trailing dividends continue across the splice.
    assert out.Div_a.iloc[-1] == pytest.approx(out.Div_m.iloc[-12:].sum())


def test_strip_splice_stops_when_rebuild_does_not_track_authors():
    from p22.update_data import splice_strips

    authors, rebuilt, goyal = strip_inputs(noise=0.5)
    out, checks = splice_strips(authors, rebuilt, goyal)
    assert out is None
    assert not checks[0]["passed"]


def test_changed_goyal_hash_is_informational(tmp_path, monkeypatch, capsys):
    from p22 import update_data

    path = tmp_path / "fresh.xlsx"
    path.write_bytes(b"new provider bytes")
    monkeypatch.setattr(update_data, "RAW_GOYAL", path)
    monkeypatch.setattr(update_data, "SOURCE", {"sha256": "old"})
    update_data.fetch()
    assert "Source difference" in capsys.readouterr().out
    assert path.read_bytes() == b"new provider bytes"
