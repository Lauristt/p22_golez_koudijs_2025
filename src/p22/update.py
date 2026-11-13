"""Recompute Tables 4/5 and Figure 1 through END_DATE and compare with the paper sample.

Uses the same estimation code as the replication with the spliced series from
update_data.py. The comparison table states whether the post-1945 result (expected
returns, not dividend growth, explain dividend-price variation) still holds.
"""

import numpy as np
import pandas as pd

from . import figures, history
from .common import CLEAN, OUT, settings, write_json
from .update_data import UPDATED_US

UPDATE_OUT = OUT / "update"
KEY_ROWS = {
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
        "predictable at the 5% level on their own."
    )
    write_json(
        UPDATE_OUT / "summary.json",
        {
            "end_year": end,
            "post_1945_result_holds": held,
            "return_tstat_update": float(t_update),
            "verdict": verdict,
        },
    )
    print(verdict)


def calculate():
    """Run the full update analysis stage."""
    tables()
    figure()
    compare()
