"""Audit provider coverage separately from the last usable analytical observation."""

from contextlib import closing

from .common import OUT, write_json
from .sector.data import connection, sql


def audit():
    """Read only aggregate latest-date metadata; no raw records or credentials are exported."""
    rows = []
    queries = {
        "CRSP monthly stocks": "select max(mthcaldt) as latest from crspm.msf_v2",
        "CRSP S&P 500": "select max(caldt) as latest from crsp.msp500_v2",
        "OptionMetrics SPX 2025": "select max(date) as latest from optionm.opprcd2025 where secid=108105",
        "OptionMetrics SPX 2026": "select max(date) as latest from optionm.opprcd2026 where secid=108105",
    }
    with closing(connection()) as db:
        for source, query in queries.items():
            try:
                latest = sql(db, query).iloc[0, 0]
                rows.append(dict(source=source, status="available", latest=str(latest)))
            except Exception as error:
                # SQLSTATE is sufficient; do not serialize connection details or credentials.
                rows.append(
                    dict(
                        source=source,
                        status="unavailable",
                        sqlstate=getattr(error, "pgcode", None),
                    )
                )
    write_json(OUT.parent / "availability.json", rows)
    print(rows)


if __name__ == "__main__":
    audit()
