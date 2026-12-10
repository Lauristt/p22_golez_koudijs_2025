"""Fetch split-adjustment factors for actual cash events; restricted caches stay local."""

from contextlib import closing

import pandas as pd

from .data import cache_dir, config, connection, read_cache


def targets():
    """Annual supplemental files share the reviewed source vintage."""
    cfg = config()
    return [
        cache_dir() / f"cash_adjustments_{y}.parquet"
        for y in range(cfg["first_stock_year"], int(cfg["stock_end_month"][:4]) + 1)
    ]


def fetch():
    """Attach daily share factors and the preceding month's factor to USD cash dividends."""
    if all(p.exists() for p in targets()):
        return
    end = pd.Period(config()["stock_end_month"], freq="M").end_time.date()
    with closing(connection()) as db:
        for path in targets():
            year = int(path.stem.rsplit("_", 1)[1])
            read_cache(
                path,
                db,
                """
                select d.permno,d.disexdt,d.disseqnbr,d.disdivamt,
                       f.dlycumfacshr, m.mthcumfacshr as previous_share_factor,
                       m.mthprc as previous_price
                from crspm.stkdistributions d
                left join crspm.stkdlycumulativeadjfactor f on f.permno=d.permno and f.dlycaldt=d.disexdt
                left join crspm.msf_v2 m on m.permno=d.permno
                  and m.yyyymm=cast(to_char(d.disexdt-interval '1 month','YYYYMM') as integer)
                where d.disexdt between %s and %s
                  and d.distype='CD' and d.dispaymenttype='USD'
                order by d.permno,d.disexdt,d.disseqnbr
                """,
                (f"{year}-01-01", min(end, pd.Timestamp(f"{year}-12-31").date())),
            )


if __name__ == "__main__":
    fetch()
