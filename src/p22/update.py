"""Recompute Tables 1, 2, 4, 5 and Figure 1 through END_DATE beside the paper sample.

Uses the same estimation code as the replication with the spliced series from
update_data.py. The comparison states whether the paper's results still hold: the
post-1945 market is dominated by expected returns (Tables 4/5), and dividend strips,
the short-duration claim, have a smaller expected-return share than the market
(Tables 1/2). Tables 1/2 are also rebuilt for 1996-2022 from OptionMetrics strips
as a validation of the strip construction used for the months after 2022.
"""

import numpy as np
import pandas as pd

from . import figures, history, strips
from .common import CLEAN, OUT, settings, write_json
from .update_data import REBUILT_STRIPS, UPDATED_STRIPS, UPDATED_US

UPDATE_OUT = OUT / "update"
STRIP_REBUILD_OUT = UPDATE_OUT / "strip_rebuild_1996_2022"
KEY_ROWS = {
    1: ["Return mean (%)", "Dividend-price mean (%)"],
    2: ["Return slope", "Dividend growth slope", "ER", "EDG"],
    5: ["Return slope", "Dividend growth slope", "Dividend-price slope", "ER", "EDG"],
    4: ["Payout (%)", "Return mean (%)", "Dividend-price mean (%)"],
}


def payout_series(updated):
    """Extend the authors' payout series with the same 10-year trailing ratio."""
    original = pd.read_parquet(CLEAN / "Dividends_Earnings.parquet")
    h = settings()["rolling_years"]
    ratio = updated.D_nom_WG.rolling(h).sum() / updated.E_nom_WG.rolling(h).sum()
    new = pd.DataFrame({"Year": updated.Year, "DE": ratio})
    new = new[new.Year > original.Year.max()]
    return pd.concat([original, new], ignore_index=True)


def tables():
    """Write updated Tables 4/5 under the update directory."""
    cfg = settings()
    end = cfg["update_end_year"]
    updated = pd.read_parquet(UPDATED_US)
    supplied = cfg["table4_smoothing_source_constants"]
    history.calculate(
        us=UPDATED_US.stem,
        end=end,
        payout=payout_series(updated),
        directory=UPDATE_OUT,
        # Only the 1629-1945 constant still describes its (unchanged) sample.
        smoothing=[np.nan, supplied[1], np.nan],
        note=f"Update through {end}: U.S. data after 2022 from Goyal (Data2025.xlsx); "
        "smoothing is blank where the sample changed.",
    )


def strip_tables():
    """Updated Tables 1/2, plus the 1996-2022 rebuild check against the paper."""
    data = pd.read_parquet(UPDATED_STRIPS)
    last = data.Date.max().strftime("%B %Y")
    strips.calculate(
        data.drop(columns="Source"),
        UPDATE_OUT,
        f"Update through {last} (last OptionMetrics month): months after 2022 use "
        "strips rebuilt from end-of-day SPX put-call parity and CRSP S&P 500 data.",
    )
    authors = pd.read_parquet(CLEAN / "strips.parquet")
    authors = authors[authors.Date.dt.year <= settings()["baseline_end_year"]]
    rebuilt = pd.read_parquet(REBUILT_STRIPS)
    frame = authors.assign(ym=authors.Date.dt.to_period("M").astype(str)).merge(
        rebuilt[["ym", "p18", "strip_ret"]], on="ym", how="left"
    )
    # Same market data as the paper; only the strip price and return are rebuilt.
    frame["Div_strip_18m"] = frame.p18
    frame["Div_strip_ret"] = frame.strip_ret
    strips.calculate(
        frame[authors.columns],
        STRIP_REBUILD_OUT,
        "Validation: paper sample with strip prices and returns rebuilt from "
        f"OptionMetrics; {int(frame.p18.isna().sum())} missing 18-month prices "
        "retained as missing; only complete calendar windows enter the estimates. Missing returns are not replaced with zero.",
    )


def figure():
    """Write the updated Figure 1 under the update directory."""
    end = settings()["update_end_year"]
    figures.payout(
        source=UPDATED_US.stem,
        end=end,
        directory=UPDATE_OUT,
        label=f"Figure 1 (update) • Author data 1871–2022 spliced with Goyal data "
        f"through {end}.\nPanel A uses nominal dividend/earnings sums; "
        "panel B averages annual D/P.",
    )


def compare():
    """Put the paper-sample and updated estimates side by side and state the verdict."""
    end = settings()["update_end_year"]
    rows = []
    for number, keys in KEY_ROWS.items():
        paper = pd.read_csv(OUT / f"tables/table_{number}.csv", index_col=0)
        update = pd.read_csv(UPDATE_OUT / f"tables/table_{number}.csv", index_col=0)
        if number in (1, 2):
            paper.columns = [f"{c} 1996–2022" for c in paper.columns]
            last = pd.read_parquet(UPDATED_STRIPS).Date.max().strftime("%Y-%m")
            update.columns = [f"{c} 1996–{last}" for c in update.columns]
        for key in keys:
            for p_col, u_col in zip(paper.columns, update.columns):
                rows.append(
                    {
                        "table": number,
                        "statistic": key,
                        "paper_sample": p_col,
                        "paper_value": paper.loc[key, p_col],
                        "update_sample": u_col,
                        "update_value": update.loc[key, u_col],
                    }
                )
    frame = pd.DataFrame(rows)
    frame["change"] = frame.update_value - frame.paper_value
    UPDATE_OUT.mkdir(parents=True, exist_ok=True)
    frame.to_csv(UPDATE_OUT / "comparison.csv", index=False, float_format="%.6g")

    t2 = frame[(frame.table == 2) & (frame.statistic == "ER")].set_index("paper_sample")
    market_er, strip_er = t2.update_value.iloc[0], t2.update_value.iloc[1]
    strips_held = bool(strip_er < market_er)
    post = frame[(frame.table == 5) & (frame.paper_sample == "1945–2022")]
    er = post.set_index("statistic").loc["ER"]
    edg = post.set_index("statistic").loc["EDG"]
    paper5 = pd.read_csv(OUT / "tables/table_5.csv", index_col=0)
    update5 = pd.read_csv(UPDATE_OUT / "tables/table_5.csv", index_col=0)
    t_paper = paper5.loc["Return t-stat (NW)"].iloc[0]
    t_update = update5.loc["Return t-stat (NW)"].iloc[0]
    held = bool(er.update_value > 0.5 > edg.update_value)
    verdict = (
        f"Post-1945 result {'holds' if held else 'does not hold'} through {end}: "
        f"the expected-return share is {er.update_value:.2f} "
        f"(paper sample {er.paper_value:.2f}) and the dividend-growth share is "
        f"{edg.update_value:.2f} (paper sample {edg.paper_value:.2f}). "
        f"The return-predictability t-statistic is {t_update:.2f} "
        f"(paper sample {t_paper:.2f}), so returns are "
        f"{'still' if abs(t_update) >= 1.96 else 'no longer'} significantly "
        "predictable at the 5% level on their own. "
        f"Strips {'still' if strips_held else 'no longer'} have a smaller "
        f"expected-return share than the market ({strip_er:.2f} vs {market_er:.2f}; "
        f"paper {t2.paper_value.iloc[1]:.2f} vs {t2.paper_value.iloc[0]:.2f})."
    )
    write_json(
        UPDATE_OUT / "summary.json",
        {
            "end_year": end,
            "post_1945_result_holds": held,
            "return_tstat_update": float(t_update),
            "strip_er_below_market_er": strips_held,
            "verdict": verdict,
        },
    )
    print(verdict)


def calculate():
    """Run the full update analysis stage."""
    tables()
    strip_tables()
    figure()
    compare()
