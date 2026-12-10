"""Pull the WRDS inputs for the Table 1/2 update (requires a WRDS account).

* CRSP monthly S&P 500 index file (crsp.msp500_v2): index level, price return and
  total return, 1995-12 to END_DATE. The rubric allows CRSP's S&P 500 in place of
  the paper's Datastream series.
* OptionMetrics SPX (secid 108105) end-of-day quotes on the last trading day of
  each month, 60-1100 days to expiry, positive bid, 1996 to END_DATE.

Credentials come from WRDS_USERNAME in .env and the user's ~/.pgpass; nothing is
stored in the repository. Each year is cached under DATA_DIR/wrds and only
missing files are pulled, so a rebuild without WRDS access reuses local copies.
"""

from .common import DATA, settings

WRDS = DATA / "wrds"
SPX_SECID = 108105
FIRST_OPTION_YEAR = 1996


def option_path(year):
    return WRDS / f"spx_options_{year}.parquet"


def index_path():
    return WRDS / f"crsp_msp500_{settings()['update_end_year']}.parquet"


def targets():
    end = settings()["update_end_year"]
    return [index_path(), *[option_path(y) for y in range(FIRST_OPTION_YEAR, end + 1)]]


def pull():
    """Download any missing cached file; skip the connection when all exist."""
    missing = [t for t in targets() if not t.exists()]
    if not missing:
        return
    import pandas as pd

    from .sector.data import connection, sql

    WRDS.mkdir(parents=True, exist_ok=True)
    end = settings()["update_end_year"]
    db = connection()

    def read(query, date_cols):
        frame = sql(db, query)
        for col in date_cols:
            frame[col] = pd.to_datetime(frame[col])
        for col in frame.columns:
            if col not in date_cols and col != "cp_flag":
                frame[col] = pd.to_numeric(frame[col], errors="raise")
        return frame

    try:
        if not index_path().exists():
            frame = read(
                "select caldt, spindx, sprtrn, vwretd, vwretx from crsp.msp500_v2 "
                f"where caldt between '1995-12-01' and '{end}-12-31' order by caldt",
                date_cols=["caldt"],
            )
            frame.to_parquet(index_path(), index=False)
        for year in range(FIRST_OPTION_YEAR, end + 1):
            if option_path(year).exists():
                continue
            query = f"""
                with month_end as (
                    select max(date) as date from optionm.opprcd{year}
                    where secid = {SPX_SECID} group by date_trunc('month', date))
                select o.date, o.exdate, o.cp_flag, o.strike_price / 1000.0 as strike,
                       o.best_bid, o.best_offer, o.volume, o.open_interest,
                       o.am_settlement
                from optionm.opprcd{year} o join month_end m on o.date = m.date
                where o.secid = {SPX_SECID} and o.best_bid > 0
                  and o.exdate - o.date between 60 and 1100"""
            frame = read(query, date_cols=["date", "exdate"])
            frame.to_parquet(option_path(year), index=False)
    finally:
        db.close()
