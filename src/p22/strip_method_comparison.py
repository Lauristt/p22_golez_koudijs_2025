"""Separate dividend-strip measurement changes from extending the calendar sample.

The reference market/dividend/inflation series is held fixed. Only strip prices
and strip returns change. Missing months remain missing and no synthetic inputs
are substituted. This experiment is exploratory and leaves baseline tables alone.
"""

import argparse
import json
from html import escape
from pathlib import Path

import numpy as np
import pandas as pd

from .common import CLEAN, OUT, ROOT, sha256, write_json
from .econometrics import Regression, regression

DIRECTORY = OUT / "strip_method_comparison"
CONFIG = ROOT / "config/strip_method_comparison.json"
ARTIFACTS = [
    "estimates.csv",
    "contrasts.csv",
    "coverage.csv",
    "window_audit.csv",
    "agreement.csv",
    "validation.csv",
    "manifest.json",
    "index.html",
    "summary.tex",
    "figures/strip_method_comparison.svg",
    "figures/strip_method_comparison.png",
]
REQUIRED = ["Div_a", "Inflation", "CPI", "Div_m", "Div_strip_18m", "Div_strip_ret"]


def config(path=None):
    """Read committed settings; endpoints come from supplied inputs, not the clock."""
    cfg = json.loads(Path(path or CONFIG).read_text())
    if cfg["horizon_months"] != 12:
        raise ValueError("This experiment preserves the assigned 12-month horizon")
    if cfg["hac_monthly_lags"] != 12 or cfg["hac_nonoverlap_lags"] != 1:
        raise ValueError("The assigned Bartlett lag conventions are 12 and 1")
    return cfg


def monthly(frame, label):
    """Validate unique months and retain calendar gaps as missing rows."""
    f = frame.copy()
    if "ym" in f:
        months = pd.PeriodIndex(f.ym.astype(str), freq="M")
    elif "Date" in f:
        months = pd.DatetimeIndex(pd.to_datetime(f.Date)).to_period("M")
    elif "date" in f:
        months = pd.DatetimeIndex(pd.to_datetime(f.date)).to_period("M")
    else:
        raise ValueError(f"{label}: a Date, date or ym column is required")
    for column in ["Date", "date"]:
        if column in f:
            supplied = pd.DatetimeIndex(pd.to_datetime(f[column])).to_period("M")
            observed = ~supplied.isna()
            if (supplied[observed] != months[observed]).any():
                raise ValueError(f"{label}: conflicting month and {column} fields")
    if months.hasnans or months.has_duplicates:
        raise ValueError(f"{label}: months must be nonmissing and unique")
    if not len(f):
        raise ValueError(f"{label}: empty input")
    f.index = months
    f = f.sort_index()
    f["source_row_present"] = True
    f = f.reindex(pd.period_range(f.index.min(), f.index.max(), freq="M"))
    f["source_row_present"] = f.source_row_present.fillna(False).astype(bool)
    return f


def prepare_sources(authors, rebuilt, reference, cfg):
    """Construct four variants with identical non-strip inputs over shared months.

    ``reference`` is the normal updated strip table. ``rebuilt`` accepts either
    raw ``ym,p18,strip_ret`` output or a complete monthly strip schema. Historical
    reference dividends/inflation must agree with the authors' inputs. This stops
    accidental mixing of vintages from being mislabeled a method comparison.
    """
    a, b, ref = [
        monthly(f, label)
        for f, label in [
            (authors, "authors"),
            (rebuilt, "rebuilt"),
            (reference, "reference"),
        ]
    ]
    b = b.rename(columns={"p18": "Div_strip_18m", "strip_ret": "Div_strip_ret"})
    for label, f, columns in [
        ("authors", a, REQUIRED),
        ("rebuilt", b, REQUIRED[-2:]),
        ("reference", ref, REQUIRED),
    ]:
        absent = set(columns) - set(f)
        if absent:
            raise ValueError(f"{label}: missing columns {sorted(absent)}")
    first, old_end = (
        pd.Period(cfg["first_month"], "M"),
        pd.Period(cfg["paper_last_month"], "M"),
    )
    if ref.index.max() <= old_end:
        raise ValueError(
            "Reference must extend beyond the paper endpoint; no update can be inferred"
            " from baseline data"
        )
    end = ref.index.max()
    if first not in a.index or old_end not in a.index:
        raise ValueError("Authors' data do not cover the configured paper window")
    grid = pd.period_range(first, end, freq="M")
    ref = ref.reindex(grid)
    a, b = a.reindex(grid), b.reindex(grid)
    old = grid <= old_end
    for column in REQUIRED + [c for c in ["SP_500", "SP_ret"] if c in a and c in ref]:
        av, rv = (
            a.loc[old, column].to_numpy(float),
            ref.loc[old, column].to_numpy(float),
        )
        if not np.allclose(
            av,
            rv,
            rtol=cfg["reference_rtol"],
            atol=cfg["reference_atol"],
            equal_nan=True,
        ):
            raise ValueError(
                f"Historical reference differs from authors in {column}; use one"
                " reviewed vintage"
            )
    # Validate inflation against CPI where it is present; this also rejects percent
    # inflation supplied accidentally instead of decimal changes.
    for label, f in [("authors", a), ("reference", ref)]:
        if "CPI" in f:
            expected = f.CPI / f.CPI.shift(1) - 1
            valid = expected.notna() & f.Inflation.notna()
            if valid.any() and not np.allclose(
                expected[valid], f.loc[valid, "Inflation"], rtol=1e-8, atol=1e-8
            ):
                raise ValueError(f"{label}: CPI and decimal monthly inflation disagree")
    # Recompute extension annual dividends only on twelve complete calendar months.
    # Author annual levels at the beginning are authoritative because their earlier
    # monthly history is outside this file. A hole inside observed history cannot
    # be hidden by a precomputed annual-dividend value.
    rolling = ref.Div_m.rolling(12, min_periods=12).sum()
    new = grid > old_end
    comparable = new & rolling.notna() & ref.Div_a.notna()
    if not np.allclose(
        rolling[comparable],
        ref.loc[comparable, "Div_a"],
        rtol=cfg["reference_rtol"],
        atol=cfg["reference_atol"],
    ):
        raise ValueError(
            "Reference extension Div_a is not a calendar-complete trailing 12-month"
            " dividend sum"
        )
    monthly_holes = (
        ~np.isfinite(ref.Div_m) | ~ref.source_row_present.fillna(False)
    ).astype(int)
    affected = monthly_holes.rolling(12, min_periods=1).sum() > 0
    ref.loc[new, "Div_a"] = rolling[new]
    ref.loc[affected, "Div_a"] = np.nan
    full = ref.copy()
    full["Div_strip_18m"] = b.Div_strip_18m
    full["Div_strip_ret"] = b.Div_strip_ret
    full["source_row_present"] = ref.source_row_present.fillna(
        False
    ) & b.source_row_present.fillna(False)
    # The hybrid should already use these rebuilt strips after the paper period.
    # Compare finite overlap only; preserve any missing quotes as missing.
    new = grid > old_end
    for col in ["Div_strip_18m", "Div_strip_ret"]:
        bv, rv = full.loc[new, col], ref.loc[new, col]
        common = bv.notna() & rv.notna()
        if common.any() and not np.allclose(
            bv[common],
            rv[common],
            rtol=cfg["reference_rtol"],
            atol=cfg["reference_atol"],
        ):
            raise ValueError(
                f"Post-paper reference differs from rebuild in {col}; incompatible"
                " construction/vintage"
            )
    return {
        "authors_baseline": ref.loc[old].copy(),
        "rebuilt_baseline": full.loc[old].copy(),
        "hybrid_extended": ref.copy(),
        "rebuilt_extended": full.copy(),
    }


def outcome_ledger(frame, horizon=12):
    """Align dp at origin t with real log outcomes over exactly t+1,...,t+12.

    All 13 dividend levels and all 12 monthly returns/inflation observations must
    be valid. Missing interior levels cannot disappear by telescoping growth.
    Price availability is required at the predictor origin, not arbitrarily at
    every held-strip month (the constant-maturity price is not the held asset).
    """
    f = frame.copy()
    if not isinstance(f.index, pd.PeriodIndex):
        raise ValueError("Monthly PeriodIndex required")
    grid = pd.period_range(f.index.min(), f.index.max(), freq="M")
    f = f.reindex(grid)
    rows = []
    for i in range(max(0, len(f) - horizon)):
        levels = f.Div_a.iloc[i : i + horizon + 1].to_numpy(float)
        returns = f.Div_strip_ret.iloc[i + 1 : i + horizon + 1].to_numpy(float)
        inflation = f.Inflation.iloc[i + 1 : i + horizon + 1].to_numpy(float)
        p = float(f.Div_strip_18m.iloc[i])
        present = (
            f.source_row_present.iloc[i : i + horizon + 1].fillna(False).to_numpy(bool)
        )
        bad_source = not present.all()
        bad_levels = not (np.isfinite(levels).all() and (levels > 0).all())
        bad_return = not (np.isfinite(returns).all() and (returns > -1).all())
        bad_inflation = not (np.isfinite(inflation).all() and (inflation > -1).all())
        bad_price = not (np.isfinite(p) and p > 0)
        valid = not any([bad_source, bad_levels, bad_return, bad_inflation, bad_price])
        predictor = (
            np.log(levels[0] / p) if not bad_levels and not bad_price else np.nan
        )
        real_return = (
            float(np.log1p(returns).sum() - np.log1p(inflation).sum())
            if valid
            else np.nan
        )
        real_growth = (
            float(np.log(levels[-1] / levels[0]) - np.log1p(inflation).sum())
            if valid
            else np.nan
        )
        rows.append(
            dict(
                origin_month=str(grid[i]),
                outcome_month=str(grid[i + horizon]),
                origin_ordinal=grid[i].ordinal,
                eligible=valid,
                predictor=predictor,
                real_return=real_return,
                real_dividend_growth=real_growth,
                missing_source_month=bad_source,
                invalid_dividend_window=bad_levels,
                invalid_return_window=bad_return,
                invalid_inflation_window=bad_inflation,
                invalid_origin_price=bad_price,
            )
        )
    return pd.DataFrame(rows)


def calendar_regression(y, predictor, ordinals, lags, spacing=1):
    """OLS with authors' uncorrected Bartlett HAC using actual calendar distances.

    On uninterrupted monthly data this is exactly econometrics.regression. Gaps
    do not become adjacent rows. For offset regressions spacing=12 means one
    annual lag, not the next surviving observation across a missing year.
    """
    y, p, dates = (
        np.asarray(y, float),
        np.asarray(predictor, float),
        np.asarray(ordinals, int),
    )
    if (
        len(dates) != len(y)
        or len(np.unique(dates)) != len(dates)
        or np.any(np.diff(dates) <= 0)
    ):
        raise ValueError("Regression dates must be aligned, unique and increasing")
    base = regression(y, p, 0)
    x = np.column_stack([np.ones(len(p)), p])
    bread = np.linalg.inv(x.T @ x)
    scores = x * base.residual[:, None]
    meat = scores.T @ scores
    lookup = {int(d): i for i, d in enumerate(dates)}
    for lag in range(1, lags + 1):
        pairs = [
            (i, lookup[int(d - spacing * lag)])
            for i, d in enumerate(dates)
            if int(d - spacing * lag) in lookup
        ]
        if pairs:
            later, earlier = np.asarray(pairs).T
            gamma = scores[later].T @ scores[earlier]
            meat += (1 - lag / (lags + 1)) * (gamma + gamma.T)
    variance = bread @ meat @ bread
    stderr = np.sqrt(np.maximum(np.diag(variance), 0))
    with np.errstate(divide="ignore", invalid="ignore"):
        tstat = base.beta / stderr
    return Regression(base.beta, stderr, tstat, base.r2, base.residual, base.nobs)


def estimate(ledger, cfg):
    """Estimate the Table 2 strip column with explicit insufficient-sample status."""
    f = ledger[ledger.eligible].sort_values("origin_ordinal")
    result = dict(
        n_obs=len(f),
        first_origin=f.origin_month.min() if len(f) else "",
        last_outcome=f.outcome_month.max() if len(f) else "",
        status="ok",
    )
    for name in [
        "ER",
        "EDG",
        "return_slope",
        "return_t",
        "return_r2",
        "growth_slope",
        "growth_t",
        "growth_r2",
        "return_t_nonoverlap",
        "growth_t_nonoverlap",
        "real_return_mean",
        "real_return_sd",
    ]:
        result[name] = np.nan
    if len(f) < cfg["minimum_observations"] or f.predictor.nunique() < 2:
        result["status"] = "insufficient_observations_or_predictor_variation"
        return result
    p, dates = f.predictor.to_numpy(), f.origin_ordinal.to_numpy()
    for label, col in [("return", "real_return"), ("growth", "real_dividend_growth")]:
        y = f[col].to_numpy()
        fit = calendar_regression(y, p, dates, cfg["hac_monthly_lags"])
        result.update(
            {
                f"{label}_slope": fit.beta[1],
                f"{label}_t": fit.tstat[1],
                f"{label}_r2": fit.r2,
            }
        )
        non = []
        for offset in range(12):
            selected = dates % 12 == offset
            if selected.sum() > 2 and np.unique(p[selected]).size > 1:
                value = calendar_regression(
                    y[selected], p[selected], dates[selected], 1, 12
                ).tstat[1]
                if np.isfinite(value):
                    non.append(value)
        result[f"{label}_nonoverlap_offsets"] = len(non)
        # Do not silently average a different number of offsets than the paper.
        result[f"{label}_t_nonoverlap"] = (
            float(np.mean(non)) if len(non) == 12 else np.nan
        )
    result.update(
        ER=result["return_slope"],
        EDG=-result["growth_slope"],
        real_return_mean=f.real_return.mean(),
        real_return_sd=f.real_return.std(ddof=1),
    )
    return result


def compare(sources, cfg):
    """Return own-sample estimates and a nested, common-calendar decomposition."""
    ledgers = {
        name: outcome_ledger(frame, cfg["horizon_months"])
        for name, frame in sources.items()
    }
    eligible = {
        name: set(f.loc[f.eligible, "origin_month"]) for name, f in ledgers.items()
    }
    baseline = eligible["authors_baseline"] & eligible["rebuilt_baseline"]
    extended = eligible["hybrid_extended"] & eligible["rebuilt_extended"]
    baseline &= extended
    endpoint = pd.Period(cfg["paper_last_month"], "M")
    # Keep all post-paper outcome windows, including boundary-crossing windows.
    extended = {
        m for m in extended if m in baseline or pd.Period(m, "M") + 12 > endpoint
    }
    estimates, audits, coverage = [], [], []
    for name, f in ledgers.items():
        own = estimate(f, cfg)
        estimates.append(dict(variant=name, sample="own", **own))
        common = baseline if name.endswith("baseline") else extended
        matched = f[f.origin_month.isin(common)]
        estimates.append(dict(variant=name, sample="common", **estimate(matched, cfg)))
        audit = f.drop(
            columns=["predictor", "real_return", "real_dividend_growth"]
        ).copy()
        audit.insert(0, "variant", name)
        audit["in_common_sample"] = audit.origin_month.isin(common)
        audits.append(audit)
        frame = sources[name]
        coverage.append(
            dict(
                variant=name,
                first_month=str(frame.index.min()),
                last_month=str(frame.index.max()),
                calendar_months=len(frame),
                missing_strip_prices=int(frame.Div_strip_18m.isna().sum()),
                missing_strip_returns=int(frame.Div_strip_ret.iloc[1:].isna().sum()),
                potential_windows=len(f),
                valid_windows=int(f.eligible.sum()),
                common_windows=len(matched),
                omitted_windows=int((~f.eligible).sum()),
            )
        )
    estimates = pd.DataFrame(estimates)
    common = estimates[estimates["sample"] == "common"].set_index("variant")
    contrasts = []
    specs = [
        (
            "measurement_baseline",
            "authors_baseline",
            "rebuilt_baseline",
            "Same historical outcome dates; strip measurement changes",
        ),
        (
            "horizon_fixed_method",
            "rebuilt_baseline",
            "rebuilt_extended",
            "Same strip method; extended sample contains the baseline outcome dates",
        ),
        (
            "measurement_extended",
            "rebuilt_extended",
            "hybrid_extended",
            "Same extended outcome dates; historical strip measurement changes",
        ),
        (
            "combined_change",
            "authors_baseline",
            "hybrid_extended",
            "Both method and sample composition change; not a causal effect",
        ),
    ]
    for label, left, right, meaning in specs:
        for stat in ["ER", "EDG"]:
            x, y = common.loc[left, stat], common.loc[right, stat]
            contrasts.append(
                dict(
                    contrast=label,
                    statistic=stat,
                    left=left,
                    right=right,
                    left_value=x,
                    right_value=y,
                    difference=y - x,
                    left_n=int(common.loc[left, "n_obs"]),
                    right_n=int(common.loc[right, "n_obs"]),
                    meaning=meaning,
                )
            )
    contrasts = pd.DataFrame(contrasts)
    checks = []
    for stat in ["ER", "EDG"]:
        s = contrasts[contrasts.statistic == stat].set_index("contrast").difference
        finite = np.isfinite(s).all()
        gap = (
            float(abs(s.iloc[:3].sum() - s.loc["combined_change"]))
            if finite
            else np.nan
        )
        checks.append(
            dict(
                check=f"{stat} telescoping identity",
                passed=bool(finite and gap < 1e-10),
                value=gap,
            )
        )
    checks += [
        dict(
            check="baseline outcome dates nested in extended dates",
            passed=baseline <= extended,
            value=len(baseline),
        ),
        dict(
            check="sufficient common baseline observations",
            passed=len(baseline) >= cfg["minimum_observations"],
            value=len(baseline),
        ),
        dict(
            check="extension adds outcome dates",
            passed=len(extended - baseline) > 0,
            value=len(extended - baseline),
        ),
    ]
    return (
        estimates,
        contrasts,
        pd.DataFrame(coverage),
        pd.concat(audits, ignore_index=True),
        pd.DataFrame(checks),
    )


def agreement(sources):
    """Describe measurement agreement on observed overlap without tuned gates."""
    rows = []
    for period, left, right in [
        ("baseline", "authors_baseline", "rebuilt_baseline"),
        ("extended", "hybrid_extended", "rebuilt_extended"),
    ]:
        for name, column in [
            ("18-month price", "Div_strip_18m"),
            ("monthly simple return", "Div_strip_ret"),
        ]:
            f = (
                pd.concat(
                    [
                        sources[left][column].rename("left"),
                        sources[right][column].rename("right"),
                    ],
                    axis=1,
                )
                .replace([np.inf, -np.inf], np.nan)
                .dropna()
            )
            corr = (
                f.left.corr(f.right)
                if len(f) > 2 and f.left.std() > 0 and f.right.std() > 0
                else np.nan
            )
            nonzero = f.left != 0
            rows.append(
                dict(
                    period=period,
                    variable=name,
                    n_months=len(f),
                    correlation=corr,
                    rmse=float(np.sqrt(((f.right - f.left) ** 2).mean())),
                    median_absolute_difference=float((f.right - f.left).abs().median()),
                    median_relative_price_gap=(
                        float(
                            (f.loc[nonzero, "right"] / f.loc[nonzero, "left"] - 1)
                            .abs()
                            .median()
                        )
                        if name == "18-month price"
                        else np.nan
                    ),
                )
            )
    return pd.DataFrame(rows)


def caption(estimates):
    """Describe observed estimates without claiming a causal attribution."""
    s = estimates[estimates["sample"] == "common"].set_index("variant")
    if len(s) != 4 or not np.isfinite(s.ER).all():
        return (
            "Common-calendar strip estimates are unavailable; no"
            " measurement-versus-horizon conclusion is reported."
        )
    a, b, h, r = (
        s.loc[n]
        for n in [
            "authors_baseline",
            "rebuilt_baseline",
            "hybrid_extended",
            "rebuilt_extended",
        ]
    )
    return (
        f"On {int(a.n_obs)} matched historical 12-month windows, strip ER is"
        f" {a.ER:.3f} using author quotes and {b.ER:.3f} using the rebuild. Using the"
        f" rebuild throughout, ER changes from {b.ER:.3f} to {r.ER:.3f} over"
        f" {int(r.n_obs)} extended matched windows. The hybrid series gives"
        f" {h.ER:.3f} on those same extended windows. These are descriptive contrasts,"
        " not causal effects or independently selected validation thresholds."
        " Calendar-aware HAC preserves actual gaps; estimates on common windows need"
        " not equal the original own-sample tables."
    )


def render(directory, estimates, contrasts, coverage, agreement_frame):
    """Write a self-contained aggregate review page, LaTeX fragment and figure."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    directory = Path(directory)
    figures = directory / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    matched = estimates[estimates["sample"] == "common"].set_index("variant")
    names = [
        "authors_baseline",
        "rebuilt_baseline",
        "rebuilt_extended",
        "hybrid_extended",
    ]
    labels = [
        f"{label}\nthrough {matched.loc[name, 'last_outcome']}"
        for label, name in zip(["Author", "Rebuilt", "Rebuilt", "Hybrid"], names)
    ]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    for ax, stat in zip(axes, ["ER", "EDG"]):
        ax.bar(
            np.arange(4),
            matched.loc[names, stat],
            color=["#55758b", "#258477", "#258477", "#ad8047"],
        )
        ax.axhline(0, color="#666666", linewidth=0.8)
        ax.set_xticks(np.arange(4), labels, fontsize=8)
        ax.set_title(stat)
        ax.set_ylabel("Estimated contribution")
    fig.suptitle("Strip measurement and sample horizon: matched outcome windows")
    fig.tight_layout()
    for ext in ["svg", "png"]:
        fig.savefig(
            figures / f"strip_method_comparison.{ext}",
            dpi=160,
            bbox_inches="tight",
            metadata={"Date": None} if ext == "svg" else None,
        )
    plt.close(fig)
    narrative = caption(estimates)
    links = " · ".join(
        f'<a href="{name}">{name}</a>'
        for name in ARTIFACTS
        if name.endswith((".csv", ".json", ".tex"))
    )
    parts = [
        (
            '<!doctype html><html><head><meta charset="utf-8"><title>Dividend strip'
            " method comparison</title><style>body{font:16px"
            " system-ui;max-width:1100px;margin:2rem"
            " auto;padding:1rem;line-height:1.5}"
            "table{border-collapse:collapse;font-size:13px}"
            "td,th{padding:.4rem;border-bottom:1px"
            " solid #ddd}.scroll{overflow:auto}img{max-width:100%}</style></head><body>"
        ),
        "<h1>Dividend strips: measurement versus sample horizon</h1>",
        (
            "<p>Exploratory sensitivity analysis. The common reference dividend and"
            " inflation series is fixed; only strip prices and returns change. No"
            " licensed option quotes are published.</p>"
        ),
        f"<p>{escape(narrative)}</p><p>{links}</p>",
        (
            '<img src="figures/strip_method_comparison.svg" alt="Strip ER and EDG under'
            ' four source and horizon variants">'
        ),
    ]
    for title, frame in [
        ("Estimates: own and matched samples", estimates),
        ("Descriptive contrasts", contrasts),
        ("Calendar coverage", coverage),
        ("Observed measurement agreement", agreement_frame),
    ]:
        parts += [
            f'<h2>{title}</h2><div class="scroll">',
            frame.to_html(index=False, float_format=lambda x: f"{x:.4f}", border=0),
            "</div>",
        ]
    parts += [
        "<p>All finite observations are retained. Missing months, prices and returns"
        " remain missing. Earlier construction thresholds were exploratory; this"
        " analysis does not turn them into preregistered choices. No significance claim"
        " is based on comparing individual t-statistics.</p></body></html>"
    ]
    (directory / "index.html").write_text("\n".join(parts))
    safe = narrative.replace("_", r"\_").replace("%", r"\%")
    columns = ["variant", "sample", "n_obs", "ER", "EDG", "return_t", "growth_t"]
    table = estimates[columns].rename(
        columns={
            "variant": "Variant",
            "sample": "Sample",
            "n_obs": "N",
            "return_t": "Return t",
            "growth_t": "Growth t",
        }
    )
    (directory / "summary.tex").write_text(
        safe + "\n\n" + table.to_latex(index=False, escape=True, float_format="%.3f")
    )


def read_input(path):
    """Read a supplied aggregate monthly input without automatic retrieval."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(
            f"Required strip input is absent: {path}. Run the licensed update pipeline"
            " or supply --authors, --rebuilt and --reference from the same reviewed"
            " cache."
        )
    if path.suffix == ".parquet":
        return pd.read_parquet(path)
    if path.suffix == ".csv":
        return pd.read_csv(path)
    if path.suffix in [".xls", ".xlsx"]:
        return pd.read_excel(path)
    raise ValueError(f"Unsupported monthly input: {path.suffix}")


def build(
    authors_path=None,
    rebuilt_path=None,
    reference_path=None,
    directory=None,
    config_path=None,
):
    """Run the experiment using one reviewed set of aggregate monthly inputs."""
    cfg = config(config_path)
    paths = dict(
        authors=Path(authors_path or CLEAN / "strips.parquet"),
        rebuilt=Path(rebuilt_path or CLEAN / "strips_rebuilt.parquet"),
        reference=Path(reference_path or CLEAN / "strips_updated.parquet"),
    )
    frames = {name: read_input(path) for name, path in paths.items()}
    sources = prepare_sources(**frames, cfg=cfg)
    estimates, contrasts, coverage, audit, checks = compare(sources, cfg)
    target = Path(directory or DIRECTORY)
    target.mkdir(parents=True, exist_ok=True)
    for name in ["manifest.json", "index.html", "summary.tex"]:
        (target / name).unlink(missing_ok=True)
    outputs = {
        "estimates.csv": estimates,
        "contrasts.csv": contrasts,
        "coverage.csv": coverage,
        "window_audit.csv": audit,
        "agreement.csv": agreement(sources),
        "validation.csv": checks,
    }
    for name, frame in outputs.items():
        frame.to_csv(target / name, index=False)
    if not checks.passed.all():
        raise ValueError(
            "Strip comparison validation failed; see validation.csv. No report is"
            " presented as a completed empirical comparison."
        )
    render(target, estimates, contrasts, coverage, outputs["agreement.csv"])
    write_json(
        target / "manifest.json",
        dict(
            experiment="Exploratory strip measurement versus horizon sensitivity",
            settings=cfg,
            input_hashes={name: sha256(path) for name, path in paths.items()},
            endpoints={
                name: {"first": str(f.index.min()), "last": str(f.index.max())}
                for name, f in sources.items()
            },
            estimation=(
                "12-month real log return and dividend growth on origin log D/P;"
                " uncorrected Bartlett HAC at 12 actual month lags and 1 actual year"
                " for each calendar offset"
            ),
            missing_data=(
                "No imputation. Every outcome requires its complete calendar window."
                " Paired contrasts share origin/outcome dates; horizon comparison uses"
                " nested dates."
            ),
            interpretation=(
                "Point-estimate contrasts are descriptive. Common-window estimates are"
                " not an exact copy of own-sample published tables. Construction"
                " thresholds remain exploratory."
            ),
            publication=(
                "Only derived aggregate estimates, coverage and window-validity"
                " indicators are published. Input monthly levels and option quotes are"
                " not staged."
            ),
        ),
    )
    return estimates


def build_task():
    """Run the default experiment as a doit action with no result return value."""
    build()


def main():
    """Run from prepared monthly inputs without pulling or altering WRDS data."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--authors", type=Path)
    parser.add_argument("--rebuilt", type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--config", type=Path)
    args = parser.parse_args()
    build(args.authors, args.rebuilt, args.reference, args.output, args.config)


if __name__ == "__main__":
    main()
