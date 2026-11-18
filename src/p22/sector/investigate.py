"""Controlled direction audit using cached sources; never changes the sector report.

Run: PYTHONPATH=src uv run python -m p22.sector.investigate
Outputs: OUTPUT_DIR/sector_investigation. No network access or production edits.
The dividend-history screen uses Compustat fiscal-year common dividends, so this
is an approximation to the paper's calendar-year payer screen, not its exact reconstruction.
"""


def main():
    import pandas as pd, numpy as np
    from p22.common import CLEAN
    from p22.sector.data import RESULTS, config, cache_dir
    from p22.sector.estimate import coefficients, pairs, block_indices
    from p22.sector.construct import (
        accounting_features,
        attach_accounting,
        portfolio_month,
        annualize,
    )

    out = RESULTS.parent / "sector_investigation"
    out.mkdir(parents=True, exist_ok=True)
    cfg = config()
    base = cache_dir()
    records = []

    def record(name, p, lo, hi):
        f = p[(p.year >= lo) & (p.year <= hi)]
        b, r, d, er, eg = coefficients(f[["x", "r", "g", "next_dp"]].to_numpy(float))
        records.append(
            dict(
                name=name,
                start=lo,
                end=hi,
                n=len(f),
                ER=er,
                EDG=eg,
                beta_r=b[0],
                beta_dp=b[2],
                denominator=d,
            )
        )

    a = pd.read_parquet(CLEAN / "portfolios.parquet")
    for label, g in a.groupby("portfolio"):
        p = pd.DataFrame(
            dict(
                year=g.year.iloc[1:].to_numpy(),
                x=g.dp.iloc[:-1].to_numpy(),
                r=g.ret.iloc[1:].to_numpy(),
                g=g.dg.iloc[1:].to_numpy(),
                next_dp=g.dp.iloc[1:].to_numpy(),
            )
        )
        for start in [1946, 1962, 1975]:
            record("Authors " + label, p, start, 2022)
    a = pd.read_csv(RESULTS / "annual.csv")
    for label, g in a[a.industry_id == -1].groupby("portfolio"):
        for start, end in [(1962, 2022), (1975, 2022), (1975, 2025)]:
            record("Prototype " + label, pairs(g), start, end)
    pd.DataFrame(records).to_csv(out / "benchmark.csv", index=False)
    print(pd.DataFrame(records).to_string(index=False), flush=True)
    stocks = pd.concat(
        [pd.read_parquet(p) for p in sorted(base.glob("stocks_*.parquet"))],
        ignore_index=True,
    )
    stocks["date"] = pd.to_datetime(stocks.mthcaldt) + pd.offsets.MonthEnd(0)
    stocks = stocks.sort_values(["permno", "date"])
    month = stocks.date.dt.year * 12 + stocks.date.dt.month
    sic = stocks.groupby("permno").siccd.shift()
    stocks = stocks[
        (month - month.groupby(stocks.permno).shift() == 1)
        & sic.between(1, 9999)
        & (stocks.mthprevcap > 0)
    ]
    ac, _ = accounting_features(pd.read_parquet(base / "accounting.parquet"), cfg)
    ac["payer_count"] = ac.groupby("gvkey").dvc.transform(
        lambda s: s.gt(0).rolling(10, min_periods=10).sum()
    )
    # Match each as-of accounting observation to its 10-year dividend history.
    s, _ = attach_accounting(stocks, ac, pd.read_parquet(base / "links.parquet"))
    s = s.merge(
        ac[["gvkey", "datadate", "payer_count"]], on=["gvkey", "datadate"], how="left"
    )
    s = s[s.payout.notna() & s.gvkey.notna()]
    s.to_parquet(out / "eligible_stock_months.parquet", index=False)
    print("Joined eligible stock-months", len(s), flush=True)
    cpi_frame = pd.read_csv(base / "cpi.csv")
    cpi = pd.Series(
        pd.to_numeric(cpi_frame.iloc[:, 1], errors="coerce").values,
        index=pd.to_datetime(cpi_frame.iloc[:, 0]),
    )
    for minimum in [0, 5, 10]:
        for buckets in [2, 3]:
            monthly = []
            for date, g in s[s.payer_count >= minimum].groupby("date"):
                issuers = g.sort_values("mthprevcap").drop_duplicates(
                    "gvkey", keep="last"
                )
                low, high = issuers.payout.quantile([1 / buckets, 1 - 1 / buckets])
                for label, mask in [
                    ("Low", issuers.payout <= low),
                    ("High", issuers.payout > high),
                ]:
                    block = g[g.gvkey.isin(issuers.loc[mask, "gvkey"])]
                    if len(block) < 5:
                        continue
                    row = portfolio_month(block, 0.95)
                    row.update(
                        date=date,
                        industry_id=-1,
                        industry_name="Market",
                        portfolio=label,
                        accounting_cap_coverage=np.nan,
                        payout_ratio=np.nan,
                    )
                    monthly.append(row)
            annual = annualize(pd.DataFrame(monthly), cpi, cfg)
            name = f"payer{minimum}_buckets{buckets}"
            annual.to_csv(out / (name + ".csv"), index=False)
            for label, g in annual.groupby("portfolio"):
                for start, end in [(1962, 2022), (1975, 2022), (1975, 2025)]:
                    record(name + " " + label, pairs(g), start, end)
            pd.DataFrame(records).to_csv(out / "benchmark.csv", index=False)
            print(
                name, [(x["name"], round(x["ER"], 3)) for x in records[-6:]], flush=True
            )

    comparisons = []
    for variant in ["payer0_buckets2", "payer10_buckets2", "payer10_buckets3"]:
        annual = pd.read_csv(out / (variant + ".csv"))
        panels = {
            label: pairs(g).query("year >= 1975 and year <= 2025")
            for label, g in annual.groupby("portfolio")
        }
        years = np.array(sorted(set(panels["Low"].year) & set(panels["High"].year)))
        indices = block_indices(
            years,
            cfg["bootstrap_draws"],
            cfg["bootstrap_block_years"],
            np.random.default_rng(cfg["bootstrap_seed"]),
        )
        points = []
        bootstraps = []
        for label in ["Low", "High"]:
            values = (
                panels[label]
                .set_index("year")
                .loc[years][["x", "r", "g", "next_dp"]]
                .to_numpy()
            )
            points.append(coefficients(values)[3])
            bootstraps.append(coefficients(values[indices])[3])
        delta = bootstraps[0] - bootstraps[1]
        valid = delta[np.isfinite(delta)]
        comparisons.append(
            dict(
                variant=variant,
                n=len(years),
                low=points[0],
                high=points[1],
                difference=points[0] - points[1],
                lower=np.quantile(valid, 0.025),
                upper=np.quantile(valid, 0.975),
            )
        )
    pd.DataFrame(comparisons).to_csv(out / "controlled_comparisons.csv", index=False)


if __name__ == "__main__":
    main()
