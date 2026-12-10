"""Comparable industry reference means and accessible magnitude labels for ER tables."""

from html import escape

import numpy as np
import pandas as pd

from .estimate import pairs

CSS = """<style>
.er-table{width:100%;font-variant-numeric:tabular-nums;border-collapse:collapse}
.er-table th,.er-table td{padding:12px 10px;border:0;border-bottom:1px solid #e4e7e5;vertical-align:top}
.er-table th{text-align:left;color:#5e6462;font-weight:600}
.er-table .num{text-align:right;white-space:nowrap}.er-table small{display:block;color:#5e6462;font-size:.85em}
.er-delta{display:inline-block;padding:3px 7px;border-radius:3px;background:#f0f1f0;color:#404040}
.er-delta.above{background:#dde9e5;color:#1f6f5f}.er-delta.below{background:#eceeed;color:#404040}
.er-reference{color:#404040;max-width:85ch}.er-status{max-width:22ch;font-size:.85em}
</style>"""


def comparisons(estimates, annual):
    """Reference only finite All-industry ERs with identical actual regression years.

    Use the largest shared-year group; excluded windows retain values but no delta.
    This is a descriptive cross-industry mean, not an aggregate-market estimate.
    """
    f = estimates.copy()
    signatures = {}
    for (industry, portfolio), group in annual.groupby(["industry_id", "portfolio"]):
        signatures[(industry, portfolio)] = pairs(group).year.astype(int).tolist()
    keys = []
    for row in f.itertuples():
        years = signatures.get((row.industry_id, row.portfolio), [])
        keys.append(tuple(y for y in years if row.window_start <= y <= row.window_end))
    f["_years"] = keys
    f["reference_mean"] = np.nan
    f["reference_median"] = np.nan
    f["reference_count"] = 0
    f["ER_minus_mean"] = np.nan
    f["reference_start"] = np.nan
    f["reference_end"] = np.nan
    for window, group in f.groupby("window", sort=False):
        eligible = group[
            group.industry_id.between(1, 12)
            & group.portfolio.eq("All")
            & np.isfinite(group.ER)
        ]
        counts = eligible.groupby("_years").size()
        counts = counts[[bool(x) for x in counts.index]]
        if counts.empty:
            continue
        signature = sorted(counts.index, key=lambda x: (-counts[x], x))[0]
        peers = eligible[eligible["_years"].map(lambda x: x == signature)]
        if len(peers) < 2:
            continue
        mean, median = peers.ER.mean(), peers.ER.median()
        f.loc[
            group.index,
            [
                "reference_mean",
                "reference_median",
                "reference_count",
                "reference_start",
                "reference_end",
            ],
        ] = [mean, median, len(peers), min(signature), max(signature)]
        same = (
            group["_years"].map(lambda x: x == signature)
            & group.portfolio.eq("All")
            & np.isfinite(group.ER)
        )
        f.loc[group.index[same], "ER_minus_mean"] = group.loc[same, "ER"] - mean
    return f.drop(columns="_years")


def number(value, signed=False):
    return (
        (f"{value:+.3f}" if signed else f"{value:.3f}")
        if pd.notna(value) and np.isfinite(value)
        else "—"
    )


def render(frame, names):
    """Keep actual estimates and intervals primary; color is redundant with signed labels."""
    ref = frame.iloc[0]
    text = "No comparable industry reference is available."
    if ref.reference_count:
        text = (
            f"Reference: equal-weight mean {ref.reference_mean:.3f}; median {ref.reference_median:.3f} "
            f"across {int(ref.reference_count)} All-industry portfolios with identical regression years "
            f"({int(ref.reference_start)}–{int(ref.reference_end)})."
        )
    out = [
        f'<p class="er-reference">{text} Aggregate checks never enter the mean. '
        "Above/below denotes magnitude, not significance or investment merit. A dash means the row is not comparable or lacks an estimate.</p>",
        '<div class="scroll"><table class="er-table"><thead><tr><th>Industry / group</th><th>Years · pairs</th><th>ER<br><small>95% interval</small></th><th>ER − industry mean</th><th>EDG<br><small>95% interval</small></th><th>Reliability</th></tr></thead><tbody>',
    ]
    for row in frame.itertuples():
        title = names.get(row.industry_name, row.industry_name)
        period = (
            f"{int(row.window_start)}–{int(row.window_end)}"
            if pd.notna(row.window_start)
            else "Unavailable"
        )
        if (
            pd.isna(row.window_start)
            and str(row.window) != "full"
            and pd.notna(getattr(row, "estimate_asof", np.nan))
        ):
            end = int(row.estimate_asof)
            period = f"{end - int(row.window) + 1}–{end}"
        flag = str(row.quality_flags)
        status = "Conditional estimate"
        if "insufficient" in flag:
            status = "Insufficient history"
        elif any(
            x in flag
            for x in [
                "near_zero",
                "terminal_condition",
                "singular",
                "unstable_bootstrap",
            ]
        ):
            status = "Unstable estimate; inspect detail"
        delta = number(row.ER_minus_mean, True)
        cls = "above" if row.ER_minus_mean > 0 else "below"
        direction = (
            "Above"
            if row.ER_minus_mean > 0
            else "Below"
            if row.ER_minus_mean < 0
            else "At mean"
        )
        badge = (
            f'<span class="er-delta {cls}">{delta} · {direction}</span>'
            if pd.notna(row.ER_minus_mean)
            else "—"
        )
        er = (
            number(row.ER)
            if pd.notna(row.ER)
            else ("Insufficient history" if "insufficient" in flag else "Unavailable")
        )
        out.append(
            f'<tr><td>{escape(title)}<small>{escape(row.portfolio)}</small></td><td class="num">{period}<small>{int(row.n_obs)} pairs</small></td>'
            f'<td class="num">{er}<small>[{number(row.ER_lower)}, {number(row.ER_upper)}]</small></td><td class="num">{badge}</td>'
            f'<td class="num">{number(row.EDG)}<small>[{number(row.EDG_lower)}, {number(row.EDG_upper)}]</small></td>'
            f'<td class="er-status">{status}</td></tr>'
        )
    return "\n".join(out) + "</tbody></table></div>"
