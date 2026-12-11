"""Read-only WRDS extraction with explicit dates, annual caches and source hashes."""

import io
import json
import os
import re
from contextlib import closing
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile

import pandas as pd

from ..common import DATA, OUT, ROOT, sha256, write_json

CONFIG = ROOT / "config/sector.json"
CACHE = DATA / "sector"
RESULTS = OUT.parent / "sector"


def config():
    """Load config/sector.json and derive the last complete annual outcome year.

    The annual end year comes from the committed END_DATE: the same year if END_DATE
    is December 31, otherwise the previous year. It must not run past the last
    complete calendar year covered by the committed stock_end_month.
    """
    from settings import config as setting

    cfg = json.loads(CONFIG.read_text())
    endpoint = setting("END_DATE")
    # Annual outcomes require complete calendar years; monthly retrieval can extend
    # beyond this horizon for an explicitly recorded availability audit.
    cfg["annual_end_year"] = (
        endpoint.year
        if (endpoint.month, endpoint.day) == (12, 31)
        else endpoint.year - 1
    )
    last_month = pd.Period(cfg["stock_end_month"], freq="M")
    last_complete_year = (
        last_month.year if last_month.month == 12 else last_month.year - 1
    )
    if cfg["annual_end_year"] > last_complete_year:
        raise ValueError(
            "END_DATE exceeds the committed stock-source coverage; refresh sources explicitly"
        )
    return cfg


def connection():
    """Use libpq's password file, never copy or print the password."""
    import psycopg2

    from settings import config as setting

    user = os.environ.get("PGUSER") or setting("WRDS_USERNAME", default="", cast=str)
    host = os.environ.get("PGHOST", "wrds-pgdata.wharton.upenn.edu")
    port = os.environ.get("PGPORT", "9737")
    database = os.environ.get("PGDATABASE", "wrds")
    if not user:
        password_file = Path(os.environ.get("PGPASSFILE", Path.home() / ".pgpass"))
        if password_file.exists():
            for line in password_file.read_text().splitlines():
                if line.startswith("#"):
                    continue
                parts = re.split(r"(?<!\\):", line)
                if (
                    len(parts) == 5
                    and parts[0] in (host, "*")
                    and parts[1] in (port, "*")
                    and parts[2] in (database, "*")
                ):
                    user = parts[3]
                    break
    if not user:
        raise RuntimeError(
            "Set WRDS_USERNAME and configure your WRDS password file; no credentials are committed."
        )
    db = psycopg2.connect(
        host=host,
        port=port,
        dbname=database,
        user=user,
        connect_timeout=20,
        sslmode="require",
        options="-c default_transaction_read_only=on -c statement_timeout=180000",
    )
    db.autocommit = True
    return db


def sql(db, query, params=None):
    """Run a parameterized query and return the rows as a DataFrame."""
    with db.cursor() as cursor:
        cursor.execute(query, params)
        return pd.DataFrame(
            cursor.fetchall(), columns=[c.name for c in cursor.description]
        )


def read_cache(path, db, query, params=None):
    """Query WRDS only when ``path`` is missing, then cache the rows as Parquet.

    Decimal columns become numeric, rows are sorted so repeated pulls give the same
    bytes, and the file is written to a temporary name first so an interrupted
    download never leaves a partial cache behind.
    """
    if not path.exists():
        frame = sql(db, query, params)
        # Convert decimal fields to numeric without changing identifiers.
        for col in frame.columns:
            if frame[col].dtype == object and frame[col].notna().any():
                from decimal import Decimal

                if isinstance(frame.loc[frame[col].notna(), col].iloc[0], Decimal):
                    frame[col] = pd.to_numeric(frame[col])
        # Resolve query tie order deterministically across repeated vendor pulls.
        frame = frame.sort_values(
            list(frame.columns), kind="stable", na_position="last"
        ).reset_index(drop=True)
        temporary = path.with_suffix(".part.parquet")
        frame.to_parquet(temporary, index=False)
        temporary.replace(path)
        print(f"Cached {path.name}: {len(frame):,} rows", flush=True)
    return path


def cache_dir():
    """Return the cache folder for the configured retrieval cutoff.

    A new reviewed cutoff creates a new vintage rather than silently mixing sources.
    """
    return CACHE / config()["retrieval_cutoff"]


def targets():
    """List every cached file that sector_fetch must produce for this vintage."""
    cfg = config()
    base = cache_dir()
    years = range(cfg["first_stock_year"], int(cfg["stock_end_month"][:4]) + 1)
    return [
        *[base / f"stocks_{y}.parquet" for y in years],
        *[base / f"cash_{y}.parquet" for y in years],
        base / "accounting.parquet",
        base / "links.parquet",
        base / "industry.txt",
        base / "cpi.csv",
        base / "sources.json",
    ]


def fetch():
    """Download any missing cached inputs for the configured vintage.

    Refuses to run if the stock endpoint is after the retrieval cutoff or if the
    extraction settings differ from those already recorded for this cache folder.
    """
    cfg = config()
    base = cache_dir()
    base.mkdir(parents=True, exist_ok=True)
    end = pd.Period(cfg["stock_end_month"], freq="M").end_time.date()
    if end > pd.Timestamp(cfg["retrieval_cutoff"]).date():
        raise ValueError("Stock endpoint is after retrieval cutoff")
    request_keys = [
        "first_stock_year",
        "first_accounting_year",
        "stock_end_month",
        "retrieval_cutoff",
    ]
    request = {key: cfg[key] for key in request_keys}
    request_path = base / "request.json"
    if request_path.exists() and json.loads(request_path.read_text()) != request:
        raise ValueError(
            "Extraction settings changed within a cache vintage. Choose a new retrieval_cutoff or archive that cache before rebuilding."
        )
    if not request_path.exists() and (base / "sources.json").exists():
        previous = json.loads((base / "sources.json").read_text())["config"]
        if any(previous[key] != cfg[key] for key in request_keys):
            raise ValueError(
                "Existing source snapshot uses different extraction settings"
            )
    write_json(request_path, request)
    missing = [p for p in targets() if not p.exists()]
    if not missing:
        return
    with closing(connection()) as db:
        coverage = sql(
            db,
            "select min(mthcaldt) as first_date,max(mthcaldt) as last_date from crspm.msf_v2",
        )
        if pd.Timestamp(coverage.last_date.iloc[0]).date() < end:
            raise ValueError("Requested monthly endpoint is unavailable on WRDS")
        for year in range(cfg["first_stock_year"], end.year + 1):
            stop = min(pd.Timestamp(f"{year}-12-31").date(), end)
            read_cache(
                base / f"stocks_{year}.parquet",
                db,
                """
                select permno,permco,mthcaldt,mthprcdt,mthret,mthretx,mthprc,
                       mthprevcap,mthcap,mthprevprc,shrout,siccd,mthdelflg,
                       securitytype,securitysubtype,sharetype,usincflg,issuertype,primaryexch
                from crspm.msf_v2 where mthcaldt between %s and %s
                and securitytype='EQTY' and securitysubtype='COM'
                and sharetype='NS' and usincflg='Y' and issuertype in ('ACOR','CORP')
                and primaryexch in ('N','A','Q') order by permno,mthcaldt
                """,
                (f"{year}-01-01", stop),
            )
            read_cache(
                base / f"cash_{year}.parquet",
                db,
                """
                select permno,disexdt,disordinaryflg,distype,dispaymenttype,
                       disdivamt,disfacpr,disfacshr from crspm.stkdistributions
                where disexdt between %s and %s order by permno,disexdt
                """,
                (f"{year}-01-01", stop),
            )
        read_cache(
            base / "accounting.parquet",
            db,
            """
            select gvkey,datadate,fyear,curcd,ni,dvc,dvt,sich,pdate,fdate
            from comp.funda where indfmt='INDL' and datafmt='STD' and popsrc='D'
            and consol='C' and curcd='USD' and datadate between %s and %s
            order by gvkey,datadate
            """,
            (f"{cfg['first_accounting_year']}-01-01", cfg["retrieval_cutoff"]),
        )
        read_cache(
            base / "links.parquet",
            db,
            """
            select gvkey,lpermno,lpermco,linkdt,linkenddt,linktype,linkprim
            from crsp.ccmxpf_linktable where linktype in ('LC','LU') and linkprim in ('P','C')
            order by gvkey,lpermno,lpermco,linkdt,linkenddt,linktype,linkprim
            """,
        )
    mapping_url = (
        "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/Siccodes12.zip"
    )
    if not (base / "industry.txt").exists():
        with urlopen(
            Request(mapping_url, headers={"User-Agent": "p22-research/0.1"}), timeout=60
        ) as response:
            with ZipFile(io.BytesIO(response.read())) as archive:
                (base / "industry.txt").write_bytes(archive.read(archive.namelist()[0]))
    cpi_url = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCSL"
    if not (base / "cpi.csv").exists():
        with urlopen(cpi_url, timeout=60) as response:
            (base / "cpi.csv").write_bytes(response.read())
    write_json(
        base / "sources.json",
        {
            "config": cfg,
            "crsp_live_coverage": coverage.astype(str).to_dict("records"),
            "mapping_url": mapping_url,
            "cpi_url": cpi_url,
            "hashes": {
                p.name: sha256(p)
                for p in targets()
                if p.exists() and p.name != "sources.json"
            },
            "note": "Current revised WRDS snapshot; retrieval_cutoff is not a historical-vintage guarantee. Refresh by changing the reviewed cutoff.",
        },
    )


if __name__ == "__main__":
    fetch()
