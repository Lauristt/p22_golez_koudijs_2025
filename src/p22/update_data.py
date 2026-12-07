"""Fetch Goyal annual data and splice it onto the authors' U.S. series (cleaning).

The update extends Tables 4/5 and Figure 1 beyond the paper's 2022 sample end.
The authors' 1871-2022 U.S. file is Goyal's annual price, d12 and e12, so new
years are appended from the same source. Goyal provides inflation but not a CPI
level, so CPI after 2022 is chained from the authors' 2022 level. Real values use
the authors' fixed CPI scale. Overlap checks write a report and stop the build
when the sources disagree; nothing here estimates a model.
"""

import hashlib
import json
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd

from .common import CLEAN, DATA, OUT, ROOT, settings, write_json

SOURCE = json.loads((ROOT / "config/update_sources.json").read_text())["goyal"]
RAW_GOYAL = DATA / "goyal" / SOURCE["file"]
UPDATED_US = CLEAN / "us_updated.parquet"
CHECKS = OUT / "update" / "source_checks.json"
EXACT = 1e-12  # Fixed before comparing: the overlap should be the identical source.


def fetch():
    """Download when missing and report changed bytes; validation runs separately."""
    if not RAW_GOYAL.exists():
        RAW_GOYAL.parent.mkdir(parents=True, exist_ok=True)
        request = Request(
            SOURCE["download_url"], headers={"User-Agent": "p22-replication/0.1"}
        )
        with urlopen(request, timeout=90) as response:
            payload = response.read()
        temporary = RAW_GOYAL.with_suffix(".part")
        temporary.write_bytes(payload)
        temporary.replace(RAW_GOYAL)
    digest = hashlib.sha256(RAW_GOYAL.read_bytes()).hexdigest()
    if digest != SOURCE["sha256"]:
        print(
            f"Source difference: {RAW_GOYAL.name} SHA-256 {digest} differs "
            f"from baseline {SOURCE["sha256"]}; continuing with downloaded data."
        )


def read_goyal():
    """Tidy the annual sheet to the columns the update uses."""
    raw = pd.read_excel(RAW_GOYAL, sheet_name=SOURCE["sheet"])
    frame = raw.rename(columns={"yyyy": "Year"})[
        ["Year", "price", "d12", "e12", "infl"]
    ]
    frame["Year"] = frame.Year.astype(int)
    return frame


def splice(authors, goyal, end_year):
    """Return the updated U.S. series and the overlap checks that justify it."""
    checks = []

    def add(name, passed, detail):
        checks.append({"check": name, "passed": bool(passed), "detail": detail})

    years = goyal.Year.to_numpy()
    add(
        "Goyal years unique and contiguous",
        len(set(years)) == len(years) and np.all(np.diff(years) == 1),
        f"{years.min()}-{years.max()}",
    )
    add(
        f"Goyal covers END_DATE year {end_year}",
        years.max() >= end_year,
        f"last year {years.max()}",
    )
    overlap = authors.merge(goyal, on="Year", how="inner")
    add(
        "Overlap covers the authors' full U.S. sample",
        len(overlap) == len(authors),
        f"{len(overlap)} of {len(authors)} years",
    )
    for ours, theirs in [("P_nom", "price"), ("D_nom_WG", "d12"), ("E_nom_WG", "e12")]:
        gap = float(np.max(np.abs(overlap[theirs] / overlap[ours] - 1)))
        add(
            f"{ours} equals Goyal {theirs}, {overlap.Year.min()}-{overlap.Year.max()}",
            gap <= EXACT,
            f"max relative difference {gap:.2e} (tolerance {EXACT:g})",
        )
    cpi_growth = overlap.CPI.pct_change()
    usable = overlap.infl.notna() & cpi_growth.notna()
    gap = float(np.max(np.abs(overlap.infl[usable] - cpi_growth[usable])))
    add(
        "Authors' CPI growth equals Goyal infl",
        gap <= EXACT,
        f"{int(usable.sum())} years from {overlap.Year[usable].min()}; "
        f"max absolute difference {gap:.2e}",
    )
    scale = float(np.median(authors.P_real * authors.CPI / authors.P_nom))

    new = goyal[(goyal.Year > authors.Year.max()) & (goyal.Year <= end_year)]
    add(
        "New years have complete positive inputs",
        bool(new[["price", "d12", "e12", "infl"]].notna().all().all())
        and bool((new[["price", "d12"]] > 0).all().all()),
        f"{len(new)} new years",
    )
    if not all(c["passed"] for c in checks):
        return None, checks

    cpi = authors.CPI.iloc[-1] * np.cumprod(1 + new.infl.to_numpy())
    appended = pd.DataFrame(
        {
            "Year": new.Year.to_numpy(),
            "P_nom": new.price.to_numpy(),
            "D_nom": new.d12.to_numpy(),
            "CPI": cpi,
            "D_nom_WG": new.d12.to_numpy(),
            "E_nom_WG": new.e12.to_numpy(),
        }
    )
    appended["P_real"] = appended.P_nom * scale / appended.CPI
    appended["D_real"] = appended.D_nom * scale / appended.CPI
    appended["Source"] = "Goyal " + SOURCE["file"]
    base = authors.drop(columns=["Recession"], errors="ignore").assign(
        Source="Authors Data_US_1871_2022.xls"
    )
    updated = pd.concat([base, appended[base.columns]], ignore_index=True)
    return updated, checks


def build():
    """Write the cleaned updated series; fail loudly if the overlap checks fail."""
    fetch()
    authors = pd.read_parquet(CLEAN / "Data_US_1871_2022.parquet")
    updated, checks = splice(authors, read_goyal(), settings()["update_end_year"])
    write_json(CHECKS, checks)
    if updated is None:
        raise ValueError(f"Update source checks failed; see {CHECKS}")
    updated.to_parquet(UPDATED_US, index=False)


# ---------------------------------------------------------------------------
# Tables 1/2: dividend strips (authors 1996-2022 + OptionMetrics rebuild after)
# ---------------------------------------------------------------------------

REBUILT_STRIPS = CLEAN / "strips_rebuilt.parquet"
UPDATED_STRIPS = CLEAN / "strips_updated.parquet"
STRIP_CHECKS = OUT / "update" / "strip_source_checks.json"
# Tolerances for the rebuilt-vs-authors overlap. They were chosen while comparing
# the 1996-2022 rebuild with the authors' series (not fixed blind); they guard
# against a broken pull or construction, not against end-of-day quote noise.
MIN_PRICE_CORR = 0.95
MAX_MEDIAN_PRICE_GAP = 0.05
MAX_INDEX_GAP = 1e-4
MAX_MEDIAN_DIVIDEND_GAP = 0.05


def rebuild_strips():
    """Construct monthly strip prices/returns and CRSP market series, 1996 on."""
    from .pull_wrds import FIRST_OPTION_YEAR, index_path, option_path
    from .strip_construction import (
        constant_maturity,
        strategy_returns,
        strip_prices,
    )

    end = settings()["update_end_year"]
    options = pd.concat(
        [pd.read_parquet(option_path(y)) for y in range(FIRST_OPTION_YEAR, end + 1)]
    )
    crsp = pd.read_parquet(index_path()).rename(columns={"caldt": "crsp_date"})
    crsp["div_m"] = crsp.spindx.shift(1) * (crsp.vwretd - crsp.vwretx)
    crsp["ym"] = crsp.crsp_date.dt.to_period("M")
    dates = options[["date"]].drop_duplicates()
    dates["ym"] = dates.date.dt.to_period("M")
    index = dates.merge(crsp, on="ym")
    prices = strip_prices(options, index)
    rebuilt = (
        index.merge(
            constant_maturity(prices, 1.5).rename(columns={"strip": "p18"}),
            on="date",
            how="left",
        )
        .merge(
            constant_maturity(prices, 1.0).rename(columns={"strip": "p12"}),
            on="date",
            how="left",
        )
        .merge(
            strategy_returns(prices, index[["date", "div_m"]]), on="date", how="left"
        )
    )
    # Market months after the last option month still come from CRSP.
    market = crsp[crsp.ym > rebuilt.ym.max()]
    rebuilt = pd.concat([rebuilt, market], ignore_index=True)
    rebuilt["ym"] = rebuilt.ym.astype(str)
    return rebuilt.drop(columns=["held_exdate"]).sort_values("ym")


def splice_strips(authors, rebuilt, goyal_monthly):
    """Append rebuilt months after 2022 to the authors' file and check the overlap."""
    checks = []

    def add(name, passed, detail):
        checks.append(
            {
                "check": name,
                "passed": None if passed is None else bool(passed),
                "blocking": passed is not None,
                "status": (
                    "diagnostic" if passed is None else ("pass" if passed else "fail")
                ),
                "detail": detail,
            }
        )

    a = authors.assign(ym=authors.Date.dt.to_period("M").astype(str))
    m = a.merge(rebuilt, on="ym", how="left")
    both = m[["Div_strip_18m", "p18"]].dropna()
    corr = float(np.corrcoef(both.Div_strip_18m, both.p18)[0, 1])
    gap = float((both.p18 / both.Div_strip_18m - 1).abs().median())
    add(
        "Rebuilt 18-month strip price tracks the authors' series, 1996-2022",
        corr >= MIN_PRICE_CORR and gap <= MAX_MEDIAN_PRICE_GAP,
        f"{len(both)} months; correlation {corr:.3f} (min {MIN_PRICE_CORR}); "
        f"median relative gap {gap:.3f} (max {MAX_MEDIAN_PRICE_GAP})",
    )
    both = m[["Div_strip_ret", "strip_ret"]].dropna().iloc[1:]
    add(
        "Rebuilt strip return correlation with the authors' (reported only)",
        None,
        f"{len(both)} months; correlation "
        f"{np.corrcoef(both.Div_strip_ret, both.strip_ret)[0, 1]:.3f}",
    )
    idx = float((m.spindx / m.SP_500 - 1).abs().max())
    add(
        "CRSP S&P 500 level equals the authors' index",
        idx <= MAX_INDEX_GAP,
        f"max relative gap {idx:.2e} (max {MAX_INDEX_GAP:g})",
    )
    dgap = float((m.div_m / m.Div_m - 1).abs().iloc[1:].median())
    add(
        "CRSP-implied monthly dividends match the authors'",
        dgap <= MAX_MEDIAN_DIVIDEND_GAP,
        f"median relative gap {dgap:.3f} (max {MAX_MEDIAN_DIVIDEND_GAP})",
    )
    g = goyal_monthly.assign(ym=goyal_monthly.ym.astype(str))
    infl = a.merge(g, on="ym")
    igap = float((infl.Inflation - infl.infl).abs().median())
    add(
        "Authors' monthly inflation equals Goyal infl (median)",
        igap <= EXACT,
        f"median absolute gap {igap:.1e}; "
        f"max {float((infl.Inflation - infl.infl).abs().max()):.1e}",
    )

    new = rebuilt[rebuilt.ym > a.ym.max()].merge(g, on="ym", how="left")
    new = new[new.p18.notna() & new.strip_ret.notna()]
    add(
        "Rebuilt months after 2022 have prices, returns and inflation",
        len(new) > 0 and new[["p12", "p18", "infl", "div_m"]].notna().all().all(),
        f"{len(new)} months, {new.ym.min()} to {new.ym.max()}",
    )
    periods = pd.PeriodIndex(new.ym, freq="M").astype("int64")
    add(
        "Post-paper monthly outcomes are contiguous",
        bool(len(periods) and np.all(np.diff(periods) == 1)),
        "Missing months must not be compressed into consecutive monthly observations.",
    )
    if not all(c["passed"] for c in checks if c["blocking"]):
        return None, checks

    cpi = a.CPI.iloc[-1] * np.cumprod(1 + new.infl.to_numpy())
    appended = pd.DataFrame(
        {
            "Date": new.date.fillna(new.crsp_date).to_numpy(),
            "SP_500": new.spindx.to_numpy(),
            "Div_strip_12m": new.p12.to_numpy(),
            "Div_strip_18m": new.p18.to_numpy(),
            "Div_m": new.div_m.to_numpy(),
            "SP_ret": new.vwretd.to_numpy(),
            "Div_strip_ret": new.strip_ret.to_numpy(),
            "CPI": cpi,
            "Inflation": new.infl.to_numpy(),
        }
    )
    out = pd.concat([authors, appended], ignore_index=True)
    # Trailing 12-month dividends continue from the authors' monthly dividends.
    out["Div_a"] = out.Div_a.where(
        out.index < len(authors), out.Div_m.rolling(12).sum()
    )
    out["Source"] = ["Authors"] * len(authors) + ["OptionMetrics/CRSP"] * len(appended)
    return out[[*authors.columns, "Source"]], checks


def build_strips():
    """Pull (if needed), rebuild and splice the monthly strip file."""
    from .pull_wrds import pull

    pull()
    rebuilt = rebuild_strips()
    rebuilt.to_parquet(REBUILT_STRIPS, index=False)
    goyal = pd.read_excel(RAW_GOYAL, sheet_name="Monthly")[["yyyymm", "infl"]]
    goyal["ym"] = pd.PeriodIndex(goyal.yyyymm.astype(str), freq="M")
    authors = pd.read_parquet(CLEAN / "strips.parquet")
    updated, checks = splice_strips(authors, rebuilt, goyal[["ym", "infl"]])
    write_json(STRIP_CHECKS, checks)
    if updated is None:
        raise ValueError(f"Strip update checks failed; see {STRIP_CHECKS}")
    updated.to_parquet(UPDATED_STRIPS, index=False)
