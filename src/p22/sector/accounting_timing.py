"""Rebuild two accounting-timing universes without touching baseline artifacts.

Run ``python -m p22.sector.accounting_timing`` after ``doit sector_clean``.
Licensed security rows remain in DATA/experiments/accounting_timing. Only
portfolio aggregates and diagnostics enter RESULTS/accounting_timing.
"""

import argparse
import copy
import html
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..common import CLEAN, DATA, ROOT, sha256, write_json
from . import annual_portfolios, features, forecast, payout_slope
from .data import RESULTS, cache_dir, config
from .estimate import coefficients, fit, pairs, stationary_indices

CONFIG = ROOT / "config/sector_timing.json"
DIRECTORY = RESULTS / "accounting_timing"
PRIVATE = DATA / "experiments/accounting_timing"
MODES = ("prior_calendar_year", "reporting_availability")
COLUMNS = ["x", "r", "g", "next_dp"]
FEATURE_KEYS = ["industry_id", "portfolio", "origin_year", "target_year"]
LEDGER_KEYS = ["scope_id", "scope_portfolio", *FEATURE_KEYS, "model"]
ARTIFACTS = [
    "coverage.csv",
    "membership.csv",
    "er.csv",
    "er_timing_change.csv",
    "payout_slopes.csv",
    "slope_timing_change.csv",
    "forecast_metrics.csv",
    "forecast_ledger.csv",
    "forecast_audit.csv",
    "manifest.json",
    "index.html",
]
NOTICE = (
    "Exploratory reporting-availability sensitivity using revised accounting histories. "
    "Release-date filtering does not restore historical data vintages. Forecasts are "
    "pseudo out-of-sample. Timing changes portfolio membership and realized return "
    "targets, so cross-mode forecast differences measure construction sensitivity."
)


def year_audit(years, expected=None):
    """Record exact years, including gaps rather than implying a continuous sample."""
    years = sorted(set(map(int, years)))
    expected = (
        set(expected)
        if expected is not None
        else (set(range(years[0], years[-1] + 1)) if years else set())
    )
    return dict(
        n_years=len(years),
        first_year=years[0] if years else None,
        last_year=years[-1] if years else None,
        years=";".join(map(str, years)),
        missing_years=";".join(map(str, sorted(expected - set(years)))),
    )


def calendar_span(years):
    years = sorted(set(map(int, years)))
    return range(years[0], years[-1] + 1) if years else []


def shared_years(frames):
    return sorted(set.intersection(*(set(f.year) for f in frames))) if frames else []


def resample(years, cfg):
    return stationary_indices(
        np.asarray(years, dtype=int),
        cfg["bootstrap_draws"],
        cfg["bootstrap_block_years"],
        np.random.default_rng(cfg["bootstrap_seed"]),
    )


def select_years(frame, years):
    return frame.set_index("year").loc[years].reset_index()


def er_comparisons(annuals, cfg):
    """Main Low-minus-High comparisons with joint paired timing uncertainty."""
    keys = [(i, p) for i in [-1, 0] for p in ["Low", "High"]]
    sets = {}
    for mode, annual in annuals.items():
        sets[mode] = {
            key: pairs(
                annual[(annual.industry_id == key[0]) & (annual.portfolio == key[1])]
            )
            for key in keys
        }
    all_frames = [sets[m][k] for m in MODES for k in keys]
    joint = shared_years(all_frames)
    expected = calendar_span(set().union(*(set(f.year) for f in all_frames)))
    rows, changes, draws_by_mode = [], [], {}
    for mode in MODES:
        own = shared_years(list(sets[mode].values()))
        for sample, years in [
            ("Within-mode common years", own),
            ("Common across timing modes", joint),
        ]:
            sufficient = len(years) >= cfg["minimum_regression_pairs"]
            idx = resample(years, cfg) if sufficient else None
            for industry in [-1, 0]:
                row = dict(
                    mode=mode,
                    sample=sample,
                    industry_id=industry,
                    industry_name="Market-wide"
                    if industry == -1
                    else "Industry-neutral",
                    **year_audit(years, expected),
                    status="ok" if sufficient else "insufficient_observations",
                )
                if sufficient:
                    low, high = [
                        select_years(sets[mode][(industry, p)], years)
                        for p in ["Low", "High"]
                    ]
                    el, eh = fit(low, cfg, indices=idx), fit(high, cfg, indices=idx)
                    delta = (
                        coefficients(low[COLUMNS].to_numpy(float)[idx])[3]
                        - coefficients(high[COLUMNS].to_numpy(float)[idx])[3]
                    )
                    lo, hi, valid = payout_slope.interval(delta)
                    row.update(
                        low_ER=el["ER"],
                        high_ER=eh["ER"],
                        low_minus_high=el["ER"] - eh["ER"],
                        lower=lo,
                        upper=hi,
                        valid_draw_fraction=valid,
                        low_flags=el["quality_flags"],
                        high_flags=eh["quality_flags"],
                    )
                    if sample == "Common across timing modes":
                        draws_by_mode[(mode, industry)] = delta
                rows.append(row)
        # Full samples may differ across the two sides: report points, no unpaired CI.
        for industry in [-1, 0]:
            left, right = [sets[mode][(industry, p)] for p in ["Low", "High"]]
            sufficient = min(len(left), len(right)) >= cfg["minimum_regression_pairs"]
            row = dict(
                mode=mode,
                sample="Own full samples; sides can differ",
                industry_id=industry,
                low_years=year_audit(left.year)["years"],
                high_years=year_audit(right.year)["years"],
                low_n=len(left),
                high_n=len(right),
                status="ok" if sufficient else "insufficient_observations",
            )
            if sufficient:
                el, eh = [
                    coefficients(f[COLUMNS].to_numpy(float))[3] for f in [left, right]
                ]
                row.update(low_ER=el, high_ER=eh, low_minus_high=el - eh)
            rows.append(row)
    for industry in [-1, 0]:
        row = dict(
            industry_id=industry,
            contrast="reporting_availability minus prior_calendar_year",
            **year_audit(joint, expected),
            status="insufficient_observations",
        )
        if all((m, industry) in draws_by_mode for m in MODES):
            delta = (
                draws_by_mode[(MODES[1], industry)]
                - draws_by_mode[(MODES[0], industry)]
            )
            lo, hi, valid = payout_slope.interval(delta)
            points = {
                r["mode"]: r["low_minus_high"]
                for r in rows
                if r["industry_id"] == industry
                and r["sample"] == "Common across timing modes"
            }
            row.update(
                status="ok",
                change=points[MODES[1]] - points[MODES[0]],
                lower=lo,
                upper=hi,
                valid_draw_fraction=valid,
            )
        changes.append(row)
    return pd.DataFrame(rows), pd.DataFrame(changes)


def slope_comparisons(annuals, cfg):
    """Shared industry groups and calendar draws for paired payout-slope changes."""
    sets = {m: payout_slope.groups(a) for m, a in annuals.items()}
    keys = sorted(
        set.intersection(*(set(s) for s in sets.values())),
        key=lambda k: (k[0], ["Low", "High"].index(k[2])),
    )
    joint = shared_years([sets[m][k] for m in MODES for k in keys])
    expected = calendar_span(
        set().union(*(set(f.year) for s in sets.values() for f in s.values()))
    )
    rows, changes, sampled = [], [], {}
    for mode in MODES:
        # Existing own-sample specifications are retained separately.
        _, own = payout_slope.estimate(annuals[mode], cfg)
        for row in own:
            row = dict(row, mode=mode)
            if row["sample"] == "Common years":
                row["sample"] = "Within-mode common years"
                row.update(
                    year_audit(shared_years(list(sets[mode].values())), expected)
                )
            rows.append(row)
        enough = len(keys) >= 4 and len(joint) >= cfg["minimum_regression_pairs"]
        base = dict(
            mode=mode,
            sample="Common across timing modes",
            n_groups=len(keys),
            **year_audit(joint, expected),
            status="ok" if enough else "insufficient_observations",
        )
        if not enough:
            rows.extend(
                dict(base, specification=s)
                for s in ["Across groups", "Within industries"]
            )
            continue
        idx = resample(joint, cfg)
        values = [select_years(sets[mode][k], joint) for k in keys]
        x = np.array([100 * v.payout.mean() for v in values])
        y = np.array([coefficients(v[COLUMNS].to_numpy(float))[3] for v in values])
        xb = np.column_stack(
            [100 * v.payout.to_numpy(float)[idx].mean(axis=1) for v in values]
        )
        yb = np.column_stack(
            [coefficients(v[COLUMNS].to_numpy(float)[idx])[3] for v in values]
        )
        low = np.array([i for i, k in enumerate(keys) if k[2] == "Low"])
        high = np.array([i for i, k in enumerate(keys) if k[2] == "High"])
        within, r2 = payout_slope.within(x[low] - x[high], y[low] - y[high])
        within_b, _ = payout_slope.within(
            xb[:, low] - xb[:, high], yb[:, low] - yb[:, high]
        )
        for spec, point, fit_r2, draws in [
            (
                "Across groups",
                payout_slope.slope(x, y),
                payout_slope.r_squared(x, y),
                payout_slope.slope(xb, yb),
            ),
            ("Within industries", within, r2, within_b),
        ]:
            lo, hi, valid = payout_slope.interval(10 * draws)
            rows.append(
                dict(
                    base,
                    specification=spec,
                    slope_per_10pp=10 * point,
                    r_squared=fit_r2,
                    lower=lo,
                    upper=hi,
                    valid_draw_fraction=valid,
                )
            )
            sampled[(mode, spec)] = 10 * draws
    for spec in ["Across groups", "Within industries"]:
        row = dict(
            specification=spec,
            **year_audit(joint, expected),
            n_groups=len(keys),
            contrast="reporting_availability minus prior_calendar_year",
            status="insufficient_observations",
        )
        if all((m, spec) in sampled for m in MODES):
            lo, hi, valid = payout_slope.interval(
                sampled[(MODES[1], spec)] - sampled[(MODES[0], spec)]
            )
            points = {
                r["mode"]: r["slope_per_10pp"]
                for r in rows
                if r["sample"] == "Common across timing modes"
                and r["specification"] == spec
            }
            row.update(
                status="ok",
                change=points[MODES[1]] - points[MODES[0]],
                lower=lo,
                upper=hi,
                valid_draw_fraction=valid,
            )
        changes.append(row)
    return pd.DataFrame(rows), pd.DataFrame(changes)


def align_features(modes):
    """Intersect observation keys before any model sees training or target values."""
    keys = None
    for frame in modes.values():
        if frame.duplicated(FEATURE_KEYS).any():
            raise ValueError("Duplicate timing forecast feature keys")
        current = frame[FEATURE_KEYS]
        keys = (
            current
            if keys is None
            else keys.merge(current, on=FEATURE_KEYS, validate="one_to_one")
        )
    return {
        m: f.merge(keys, on=FEATURE_KEYS, validate="one_to_one")
        .sort_values(FEATURE_KEYS)
        .reset_index(drop=True)
        for m, f in modes.items()
    }


def run_forecasts(data, cfg):
    """Refit all models together; expose unavailable or singular scope-years."""
    groups = [(k, g, False) for k, g in data.groupby(forecast.KEYS, sort=True)]
    pooled = data[(data.industry_id >= 1) & data.portfolio.isin(["Low", "High"])]
    groups.append(((-99, forecast.POOLED, "Pooled"), pooled, True))
    rows, audit = [], []
    for key, g, is_pooled in groups:
        for year in range(cfg["evaluation_start"], cfg["evaluation_end"] + 1):
            train, test = g[g.target_year < year], g[g.target_year == year]
            if is_pooled:
                known = pd.MultiIndex.from_frame(train[["industry_id", "portfolio"]])
                test = test[
                    pd.MultiIndex.from_frame(test[["industry_id", "portfolio"]]).isin(
                        known
                    )
                ]
            note = dict(
                scope_id=key[0],
                scope=key[1],
                scope_portfolio=key[2],
                target_year=year,
                train_rows=len(train),
                train_years=train.target_year.nunique(),
                test_rows=len(test),
                train_end=int(train.target_year.max()) if len(train) else None,
            )
            reason = ""
            if test.empty:
                reason = "no_target_or_unseen_sleeve"
            elif train.target_year.nunique() < cfg["minimum_training_pairs"]:
                reason = "insufficient_training_years"
            if not reason:
                try:
                    predictions = {
                        model: forecast.fit_predict(train, test, columns, is_pooled)
                        for model, columns in forecast.MODELS.items()
                    }
                    if any(not np.isfinite(p).all() for p in predictions.values()):
                        reason = "nonfinite_prediction"
                except (ValueError, np.linalg.LinAlgError) as exc:
                    reason = (
                        "rank_deficient_training"
                        if "Rank-deficient" in str(exc)
                        else "numerical_failure"
                    )
            audit.append(dict(note, status=reason or "ok"))
            if reason:
                continue
            for model, prediction in predictions.items():
                for (_, row), value in zip(test.iterrows(), prediction):
                    rows.append(
                        dict(
                            scope_id=key[0],
                            scope=key[1],
                            scope_portfolio=key[2],
                            industry_id=int(row.industry_id),
                            portfolio=row.portfolio,
                            model=model,
                            origin_year=int(row.origin_year),
                            target_year=year,
                            train_end=int(train.target_year.max()),
                            train_years=train.target_year.nunique(),
                            actual=float(row.r_next),
                            forecast=float(value),
                            error=float(row.r_next - value),
                        )
                    )
    columns = [
        "scope_id",
        "scope",
        "scope_portfolio",
        *FEATURE_KEYS,
        "model",
        "train_end",
        "train_years",
        "actual",
        "forecast",
        "error",
    ]
    return pd.DataFrame(rows, columns=columns), pd.DataFrame(audit)


def common_ledgers(ledgers):
    """Match individual pooled sleeves and all models, including failed-fit omissions."""
    keys = None
    for frame in ledgers.values():
        current = frame[LEDGER_KEYS]
        if current.duplicated().any():
            raise ValueError("Duplicate forecast evaluation keys")
        keys = (
            current
            if keys is None
            else keys.merge(current, on=LEDGER_KEYS, validate="one_to_one")
        )
    # Require the whole three-model family for every evaluation observation.
    observation = [k for k in LEDGER_KEYS if k != "model"]
    count = keys.groupby(observation).model.transform("nunique")
    keys = keys[count == len(forecast.MODELS)]
    return {
        m: f.merge(keys, on=LEDGER_KEYS, validate="one_to_one")
        for m, f in ledgers.items()
    }


def forecast_comparisons(annuals, cfg):
    full = {m: forecast.features(a) for m, a in annuals.items()}
    shared = align_features(full)
    ledgers, metrics, audits = [], [], []
    for sample, data in [
        ("Own available history", full),
        ("Common training and evaluation keys", shared),
    ]:
        raw = {}
        for mode in MODES:
            raw[mode], audit = run_forecasts(data[mode], cfg)
            audits.append(audit.assign(mode=mode, sample=sample))
        aligned = common_ledgers(raw) if sample.startswith("Common") else raw
        for mode, ledger in aligned.items():
            ledgers.append(ledger.assign(mode=mode, sample=sample))
            if sample.startswith("Common"):
                excluded = (
                    raw[mode]
                    .merge(
                        ledger[LEDGER_KEYS], on=LEDGER_KEYS, how="left", indicator=True
                    )
                    .query('_merge == "left_only"')
                )
                for _, omitted in excluded.groupby(
                    ["scope_id", "scope_portfolio", "target_year"]
                ):
                    audits.append(
                        pd.DataFrame(
                            [
                                dict(
                                    mode=mode,
                                    sample=sample,
                                    scope_id=omitted.scope_id.iloc[0],
                                    scope_portfolio=omitted.scope_portfolio.iloc[0],
                                    target_year=omitted.target_year.iloc[0],
                                    status="excluded_by_cross_mode_evaluation_alignment",
                                    test_rows=len(omitted) // len(forecast.MODELS),
                                )
                            ]
                        )
                    )
            if ledger.empty:
                metrics.append(
                    dict(mode=mode, sample=sample, status="no_estimable_forecasts")
                )
                continue
            score = forecast.score(ledger, cfg)
            for _, row in score.iterrows():
                scope = ledger[
                    (ledger.scope_id == row.scope_id)
                    & (ledger.scope_portfolio == row.portfolio)
                ]
                model = scope[scope.model == row.model]
                benchmark = scope[scope.model == row.benchmark]
                metrics.append(
                    dict(
                        row,
                        mode=mode,
                        sample=sample,
                        status="ok",
                        forecast_mse=float((model.error**2).mean()),
                        benchmark_mse=float((benchmark.error**2).mean()),
                        evaluated_years=year_audit(model.target_year)["years"],
                    )
                )
    return (
        pd.DataFrame(metrics),
        pd.concat(ledgers, ignore_index=True),
        pd.concat(audits, ignore_index=True),
    )


def membership_diagnostics(stocks, cfg):
    """Issuer counts and formation-weight changes; never export issuer identifiers."""
    weights, coverage = {}, []
    for mode, frame in stocks.items():
        january = frame[frame.date.dt.month == 1]
        for year, g in january.groupby(january.date.dt.year):
            eligible = g[g.paper_eligible]
            future = eligible.available_date > eligible.formation_date
            coverage.append(
                dict(
                    mode=mode,
                    year=int(year),
                    securities=len(g),
                    linked_issuers=g.gvkey.nunique(),
                    eligible_issuers=eligible.gvkey.nunique(),
                    eligible_securities=len(eligible),
                    unavailable_eligible_securities=int(future.sum()),
                    unavailable_eligible_fraction=float(future.mean())
                    if len(eligible)
                    else np.nan,
                    missing_signal_securities=int(g.payout.isna().sum()),
                )
            )
            current = {}
            for industry, _, label, members in annual_portfolios.memberships(
                g, cfg["minimum_firms_per_side"]
            ):
                w = members.groupby("gvkey").mthprevcap.sum()
                current[(industry, label)] = w / w.sum()
            for label in ["Low", "High"]:
                if all((i, label) in current for i in range(1, 13)):
                    current[(0, label)] = (
                        pd.concat([current[(i, label)] / 12 for i in range(1, 13)])
                        .groupby(level=0)
                        .sum()
                    )
            weights.update(
                {(mode, int(year), i, p): w for (i, p), w in current.items()}
            )
    rows = []
    all_keys = sorted({k[1:] for k in weights})
    for year, industry, portfolio in all_keys:
        a, b = [
            weights.get((m, year, industry, portfolio), pd.Series(dtype=float))
            for m in MODES
        ]
        both = a.index.intersection(b.index)
        union = a.index.union(b.index)
        row = dict(
            year=year,
            industry_id=industry,
            portfolio=portfolio,
            reference_firms=len(a),
            availability_firms=len(b),
            common_firms=len(both),
            jaccard=len(both) / len(union) if len(union) else np.nan,
            weight_overlap=float(
                np.minimum(
                    a.reindex(union, fill_value=0), b.reindex(union, fill_value=0)
                ).sum()
            ),
            status="both" if len(a) and len(b) else "missing_timing_portfolio",
        )
        for mode, w in zip(MODES, [a, b]):
            previous = weights.get((mode, year - 1, industry, portfolio))
            value = np.nan
            if previous is not None and len(w):
                ids = previous.index.union(w.index)
                value = float(
                    (previous.reindex(ids, fill_value=0) - w.reindex(ids, fill_value=0))
                    .abs()
                    .sum()
                    / 2
                )
            row[mode + "_formation_weight_change"] = value
        rows.append(row)
    return pd.DataFrame(coverage), pd.DataFrame(rows)


def validate_paths(inputs, source, private, output):
    """Reject overlapping outputs before reading or writing any experiment files."""
    inputs, source, private, output = map(
        lambda p: Path(p).resolve(), (inputs, source, private, output)
    )

    def overlaps(a, b):
        return a == b or a in b.parents or b in a.parents

    if overlaps(private, output) or any(
        overlaps(p, s) for p in [private, output] for s in [inputs, source]
    ):
        raise ValueError(
            "Experimental directories must be disjoint from each other and source caches"
        )
    if private == CLEAN.resolve() or overlaps(private, RESULTS.resolve()):
        raise ValueError(
            "Private experimental rows must not overwrite baseline or enter public results"
        )
    if (
        output == RESULTS.resolve()
        or output in RESULTS.resolve().parents
        or output == ROOT.resolve()
    ):
        raise ValueError("Experimental results require their own subdirectory")
    if output.exists() and any(output.iterdir()):
        manifest = output / "manifest.json"
        try:
            owned = (
                json.loads(manifest.read_text()).get("experiment")
                == "accounting_timing"
            )
        except (OSError, ValueError):
            owned = False
        if not owned:
            raise ValueError(
                "Refusing to overwrite a nonempty directory not owned by the accounting-timing experiment"
            )


def required_inputs(inputs, source):
    return [
        inputs / p
        for p in [
            "stocks.parquet",
            "cash_events.parquet",
            "accounts.parquet",
            "links.parquet",
            "metadata.json",
        ]
    ] + [source / p for p in ["accounting.parquet", "cpi.csv", "industry.txt"]]


def render_report(output, tables):
    body = [
        "<!doctype html><html lang='en'><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        "<title>Accounting timing sensitivity</title>",
        "<style>body{font:16px system-ui;max-width:1200px;margin:40px auto;padding:0 20px;color:#173244}table{border-collapse:collapse;font-size:12px}td,th{padding:7px;border:1px solid #ccd6dd;text-align:right}.scroll{overflow:auto}p{line-height:1.6}a{color:#006b78}</style>",
        "<h1>Accounting timing sensitivity</h1><p>" + html.escape(NOTICE) + "</p>",
        "<p>Prior-calendar-year formation selects the final fiscal close in the previous calendar year. Reporting availability selects the latest fiscal period whose entire trailing payout window was released on or before formation, including the configured reporting lag. Both modes use identical payer, industry and return-coverage rules.</p>",
        "<p>The reporting-availability branch also retains its existing 730-day accounting freshness limit. Formation-weight change compares successive January target weights; it is not realized trading turnover. Download the manifest for source hashes and exact settings.</p>",
        "<p><a href='manifest.json'>Manifest</a> | <a href='forecast_ledger.csv'>Aggregate forecast ledger</a> | <a href='forecast_audit.csv'>Forecast omissions</a></p>",
    ]
    for title, filename, frame in tables:
        body.append(
            f"<h2>{html.escape(title)}</h2><p><a href='{filename}'>Download CSV</a></p><div class='scroll'>"
        )
        if len(frame) > 80:
            body.append(
                f"<p>Preview: first 80 of {len(frame)} rows. The CSV contains every observation.</p>"
            )
        body.append(
            frame.head(80).to_html(
                index=False, escape=True, float_format=lambda x: f"{x:.4g}"
            )
        )
        body.append("</div>")
    body.append("</html>")
    (output / "index.html").write_text("\n".join(body))


def section(table, directory=DIRECTORY):
    """Optional dashboard panel: pending computation is never presented as a result."""
    body = (
        '<h2 id="accounting-timing">Accounting timing sensitivity</h2><p>'
        + html.escape(NOTICE)
        + "</p>"
    )
    if not (directory / "manifest.json").exists():
        return (
            body
            + "<p>This experiment has not been computed in this build. It requires the licensed source cache and the sector_timing task; no timing comparison can be inferred from the published baseline aggregates.</p>"
        )
    changes = pd.read_csv(directory / "er_timing_change.csv")
    changes["comparison"] = changes.industry_id.map(
        {-1: "Market-wide", 0: "Industry-neutral"}
    )
    body += table(
        changes.reindex(
            columns=["comparison", "n_years", "change", "lower", "upper", "status"]
        )
    )
    return (
        body
        + '<p><a href="accounting_timing/">Full timing report and downloads</a>. Paired changes use identical calendar-year draws across both timing modes.</p>'
    )


def build(*, inputs=None, source=None, private=None, output=None):
    """Fail before publication if source caches are missing; never substitute data."""
    inputs = Path(inputs) if inputs is not None else CLEAN / "sector_inputs"
    source = Path(source) if source is not None else cache_dir()
    private = Path(private) if private is not None else PRIVATE
    output = Path(output) if output is not None else DIRECTORY
    validate_paths(inputs, source, private, output)
    sources = required_inputs(inputs, source)
    missing = [str(p) for p in sources if not p.is_file()]
    if missing:
        raise FileNotFoundError(
            "Accounting timing requires licensed source caches; run `doit sector_clean` with WRDS access. No empirical results were generated. Missing:\n"
            + "\n".join(missing)
        )
    protocol = json.loads(CONFIG.read_text())
    if (
        protocol["modes"] != list(MODES)
        or protocol["reference_mode"] != MODES[0]
        or protocol["comparison_mode"] != MODES[1]
    ):
        raise ValueError("Unsupported timing experiment modes or contrast")
    cfg = config()
    forecast_cfg = forecast.load_config()
    hashes = {str(p.resolve()): sha256(p) for p in sources}
    annuals, stock_frames = {}, {}
    for mode in MODES:
        variant = copy.deepcopy(cfg)
        variant["accounting_timing"] = mode
        directory = private / mode
        stock = directory / "stock_months.parquet"
        features.build(
            cfg=variant,
            inputs=inputs,
            stock_output=stock,
            results=directory,
            industry_path=source / "industry.txt",
        )
        annual_portfolios.build(
            cfg=variant,
            stock_path=stock,
            accounting_path=source / "accounting.parquet",
            cpi_path=source / "cpi.csv",
            results=directory,
        )
        frame = pd.read_parquet(
            stock,
            columns=[
                "date",
                "gvkey",
                "paper_eligible",
                "available_date",
                "formation_date",
                "payout",
                "mthprevcap",
                "industry_id",
                "industry_name",
            ],
        )
        stock_frames[mode] = frame[frame.date.dt.month == 1].copy()
        annuals[mode] = pd.read_csv(directory / "annual.csv")
    coverage, membership = membership_diagnostics(stock_frames, cfg)
    if coverage.loc[
        coverage["mode"] == MODES[1], "unavailable_eligible_securities"
    ].sum():
        raise AssertionError("Availability-mode formation used unreleased accounting")
    er, er_change = er_comparisons(annuals, cfg)
    slopes, slope_change = slope_comparisons(annuals, cfg)
    metrics, ledger, audit = forecast_comparisons(annuals, forecast_cfg)
    if hashes != {str(p.resolve()): sha256(p) for p in sources}:
        raise RuntimeError(
            "Source caches changed during the experiment; results were not published"
        )
    output.mkdir(parents=True, exist_ok=True)
    tables = [
        ("Formation coverage", "coverage.csv", coverage),
        (
            "Membership overlap and formation-weight changes",
            "membership.csv",
            membership,
        ),
        ("Low-minus-High ER", "er.csv", er),
        (
            "Paired timing change in Low-minus-High ER",
            "er_timing_change.csv",
            er_change,
        ),
        ("Payout slopes", "payout_slopes.csv", slopes),
        (
            "Paired timing change in payout slopes",
            "slope_timing_change.csv",
            slope_change,
        ),
        ("Pseudo out-of-sample forecast scores", "forecast_metrics.csv", metrics),
    ]
    for _, name, frame in tables:
        frame.to_csv(output / name, index=False)
    ledger.to_csv(output / "forecast_ledger.csv", index=False)
    audit.to_csv(output / "forecast_audit.csv", index=False)
    render_report(output, tables)
    write_json(
        output / "manifest.json",
        dict(
            experiment="accounting_timing",
            protocol=protocol,
            notice=NOTICE,
            sector_config=cfg,
            forecast_config=forecast_cfg,
            source_hashes={
                ("tidy/" if p.parent == inputs else "source/") + p.name: hashes[
                    str(p.resolve())
                ]
                for p in sources
            },
            code_hashes={
                str(p.relative_to(ROOT)): sha256(p)
                for p in [
                    Path(__file__),
                    Path(features.__file__),
                    Path(annual_portfolios.__file__),
                ]
            },
            config_hashes={
                str(p.relative_to(ROOT)): sha256(p)
                for p in [CONFIG, ROOT / "config/sector.json", forecast.CONFIG]
            },
            artifacts={
                name: sha256(output / name)
                for name in ARTIFACTS
                if name != "manifest.json"
            },
            source_vintage="Revised histories; no point-in-time vintage claim",
            public_data="Portfolio and coverage aggregates only",
        ),
    )
    return output


def run_task():
    """PyDoit actions must not return a Path result."""
    build()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--inputs", type=Path, help="Existing tidy sector_inputs directory"
    )
    parser.add_argument(
        "--source",
        type=Path,
        help="Existing sector cache with accounting, CPI and SIC map",
    )
    parser.add_argument(
        "--private", type=Path, help="Isolated private experimental intermediates"
    )
    parser.add_argument(
        "--output", type=Path, help="Dedicated public aggregate output directory"
    )
    args = parser.parse_args()
    try:
        print(build(**vars(args)))
    except (FileNotFoundError, ValueError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
