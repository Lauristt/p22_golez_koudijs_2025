"""Normalize source stock, accounting and cash-event tables without research features."""

import re

import numpy as np
import pandas as pd

from ..common import CLEAN, write_json
from .data import cache_dir, config


def industry_map(text):
    """Parse Ken French's Siccodes12 text into a SIC-to-industry lookup.

    Returns an array indexed by four-digit SIC code holding the Fama-French 12
    industry number, plus a number-to-label dict. Codes outside every listed range
    fall into industry 12, "Other".
    """
    lookup = np.full(10000, 12, dtype=int)
    labels = {12: "Other"}
    current = None
    for line in text.splitlines():
        header = re.match(r"\s*(\d{1,2})\s+(\w+)\s+", line)
        bounds = re.match(r"\s*(\d{4})-(\d{4})", line)
        if header:
            current = int(header[1])
            labels[current] = header[2]
        elif bounds:
            lookup[int(bounds[1]) : int(bounds[2]) + 1] = current
    return lookup, labels


def tidy_accounts(frame, cfg):
    """Normalize fiscal records and exclude ambiguous issuer-year source rows."""
    f = frame.copy()
    for c in ["datadate", "pdate", "fdate"]:
        f[c] = pd.to_datetime(f[c])
    f = f[f.datadate <= pd.Timestamp(cfg["retrieval_cutoff"])]
    duplicates = f.duplicated(["gvkey", "fyear"], keep=False)
    f = f[~duplicates].sort_values(["gvkey", "fyear"]).copy()
    for col in ["ni", "dvc"]:
        f[col] = pd.to_numeric(f[col], errors="coerce")
    return f, int(duplicates.sum())


def build():
    """Write typed source tables without rolling signals or universe selection."""
    base = cache_dir()
    target = CLEAN / "sector_inputs"
    target.mkdir(parents=True, exist_ok=True)
    stocks = pd.concat(
        [pd.read_parquet(p) for p in sorted(base.glob("stocks_*.parquet"))],
        ignore_index=True,
    )
    stocks["date"] = pd.to_datetime(stocks.mthcaldt) + pd.offsets.MonthEnd(0)
    if stocks.duplicated(["permno", "date"]).any():
        raise ValueError("Duplicate stock-month keys")
    for col in ["mthret", "mthretx", "mthprevcap", "mthcap", "mthprc", "mthprevprc"]:
        stocks[col] = pd.to_numeric(stocks[col], errors="coerce")
    events = pd.concat(
        [pd.read_parquet(p) for p in sorted(base.glob("cash_adjustments_*.parquet"))],
        ignore_index=True,
    )
    accounts, duplicates = tidy_accounts(
        pd.read_parquet(base / "accounting.parquet"), config()
    )
    links = pd.read_parquet(base / "links.parquet")
    for name, frame in [
        ("stocks", stocks),
        ("cash_events", events),
        ("accounts", accounts),
        ("links", links),
    ]:
        frame.to_parquet(target / f"{name}.parquet", index=False)
    write_json(
        target / "metadata.json", {"duplicate_issuer_fiscal_rows_excluded": duplicates}
    )
