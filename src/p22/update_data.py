"""Fetch Goyal annual data and splice it onto the authors U.S. series (cleaning)."""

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
    """Download the pinned file when missing and refuse an unreviewed vintage."""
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
        raise ValueError(
            f"{RAW_GOYAL.name} hash {digest} differs from the reviewed pin; "
            "inspect the new vintage before updating config/update_sources.json"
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
