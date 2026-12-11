"""Explain wide ER intervals and run a conditional finite-sample power experiment.

The diagnostic uses the tracker's exact four-portfolio common calendar and
bootstrap seed. It exposes unstable finite ratios instead of trimming them.
The simulation is separately labeled and never substitutes for observed results.
The standalone CLI accepts the public aggregate annual.csv without raw WRDS data.
"""

import argparse
import json
import platform
from html import escape
from pathlib import Path

import numpy as np
import pandas as pd

from ..common import ROOT, sha256, write_json
from .data import RESULTS
from .er_power import experiment
from .estimate import coefficients, pairs, stationary_indices

DIRECTORY = RESULTS / "er_uncertainty"
CONFIG = ROOT / "config/er_uncertainty.json"
COLUMNS = ["x", "r", "g", "next_dp"]
KEYS = [(industry, side) for industry in [0, -1] for side in ["Low", "High"]]
ARTIFACTS = [
    "diagnostics.csv",
    "comparisons.csv",
    "bootstrap_draws.csv",
    "sample_years.csv",
    "simulation_metrics.csv",
    "simulation_trials.csv",
    "manifest.json",
    "index.html",
    "summary.tex",
    "figures/er_uncertainty.svg",
    "figures/er_uncertainty.png",
    "figures/er_power.svg",
    "figures/er_power.png",
]
METHOD_NOTE = (
    "Exploratory diagnostics condition on the constructed portfolios and revised "
    "accounts. All finite unstable bootstrap draws are retained; only undefined "
    "ratios are excluded from percentile calculations, with their frequency shown. "
    "The Monte Carlo experiment is conditional on a declared Gaussian AR(1) model, "
    "calibrated shock covariance and imposed effect sizes. It is not evidence that "
    "the true economic effect equals any simulated value."
)


def configuration(path=CONFIG):
    """Read and validate the committed experimental protocol."""
    cfg = json.loads(Path(path).read_text())
    for key in ["diagnostic_draws", "monte_carlo_trials", "simulation_bootstrap_draws"]:
        if not isinstance(cfg[key], int) or cfg[key] < 2:
            raise ValueError(f"{key} must be an integer of at least two")
    if not 0 < cfg["confidence_level"] < 1 or cfg["bootstrap_block_years"] < 1:
        raise ValueError("Invalid confidence level or block length")
    if cfg["denominator_warning"] <= 0 or cfg["long_sample_pairs"] < 8:
        raise ValueError("Invalid denominator threshold or simulation sample size")
    if not cfg["persistence_grid"] or any(abs(x) >= 1 for x in cfg["persistence_grid"]):
        raise ValueError("Simulation persistence must be strictly stationary")
    if 0 not in cfg["true_er_differences"]:
        raise ValueError("Include a zero-effect scenario to evaluate type I error")
    return cfg


def aligned_pairs(annual):
    """Match the four portfolios and calendar used by estimate.build comparison.csv."""
    required = {
        "industry_id",
        "portfolio",
        "year",
        "segment",
        "dp",
        "r",
        "real_distribution_unit",
    }
    if not required.issubset(annual):
        raise ValueError(
            f"Annual data missing columns: {sorted(required - set(annual))}"
        )
    sets = {}
    for key in KEYS:
        industry, side = key
        group = annual[(annual.industry_id == industry) & (annual.portfolio == side)]
        if group.empty or group.year.duplicated().any():
            raise ValueError(f"Missing or duplicate annual observations for {key}")
        sets[key] = pairs(group).set_index("year")
    common = sorted(set.intersection(*(set(frame.index) for frame in sets.values())))
    if len(common) < 8:
        raise ValueError("Fewer than eight common consecutive-year outcome pairs")
    years = np.asarray(common, dtype=int)
    values = np.stack([sets[key].loc[years, COLUMNS].to_numpy(float) for key in KEYS])
    inventory = []
    union = sorted(set.union(*(set(frame.index) for frame in sets.values())))
    for year in union:
        row = {"outcome_year": int(year), "in_common_sample": year in common}
        row.update(
            {f"{i}_{side}_available": year in sets[(i, side)].index for i, side in KEYS}
        )
        inventory.append(row)
    return years, values, pd.DataFrame(inventory)


def contiguous_lengths(years):
    """Lengths of actual consecutive calendar runs, without bridging missing years."""
    years = np.asarray(years, dtype=int)
    return [
        len(run) for run in np.split(years, np.flatnonzero(np.diff(years) != 1) + 1)
    ]


def quantiles(values, level):
    """Percentile limits and finite fraction; do not filter instability flags."""
    values = np.asarray(values, dtype=float)
    finite = np.isfinite(values)
    alpha = (1 - level) / 2
    if not finite.any():
        return np.nan, np.nan, 0.0
    low, high = np.quantile(values[finite], [alpha, 1 - alpha])
    return float(low), float(high), float(finite.mean())


def diagnostics(years, values, cfg):
    """Return observed summaries and the entire paired bootstrap ledger."""
    indices = stationary_indices(
        years,
        cfg["diagnostic_draws"],
        cfg["bootstrap_block_years"],
        np.random.default_rng(cfg["diagnostic_seed"]),
    )
    b, rho, den, er, edg = coefficients(values)
    bb, rr, dd, ee, gg = coefficients(values[:, indices, :])
    rows, draws, comparisons = [], [], []
    lengths = contiguous_lengths(years)
    for j, (industry, side) in enumerate(KEYS):
        low, high, finite = quantiles(ee[j], cfg["confidence_level"])
        terminal = abs(rr[j] * bb[j, :, 2]) >= 1
        near = abs(dd[j]) < cfg["denominator_warning"]
        rows.append(
            {
                "industry_id": industry,
                "portfolio": side,
                "comparison": "Industry-neutral" if industry == 0 else "Market-wide",
                "n_pairs": len(years),
                "first_year": int(years[0]),
                "last_year": int(years[-1]),
                "calendar_span": int(years[-1] - years[0] + 1),
                "consecutive_runs": len(lengths),
                "longest_run": max(lengths),
                "beta_return": b[j, 0],
                "beta_dp": b[j, 2],
                "rho": rho[j],
                "denominator": den[j],
                "ER": er[j],
                "EDG": edg[j],
                "lower": low,
                "upper": high,
                "interval_width": high - low,
                "finite_draw_fraction": finite,
                "near_zero_fraction": near.mean(),
                "terminal_failure_fraction": terminal.mean(),
                "unstable_fraction": (near | terminal).mean(),
            }
        )
        draws.append(
            pd.DataFrame(
                {
                    "industry_id": industry,
                    "portfolio": side,
                    "draw": np.arange(len(indices)),
                    "beta_return": bb[j, :, 0],
                    "beta_dp": bb[j, :, 2],
                    "rho": rr[j],
                    "denominator": dd[j],
                    "ER": ee[j],
                    "EDG": gg[j],
                    "near_zero": near,
                    "terminal_failure": terminal,
                    "finite_ER": np.isfinite(ee[j]),
                }
            )
        )
    for j, industry in [(0, 0), (2, -1)]:
        low, high, finite = quantiles(ee[j] - ee[j + 1], cfg["confidence_level"])
        comparisons.append(
            {
                "industry_id": industry,
                "comparison": "Industry-neutral" if industry == 0 else "Market-wide",
                "n_obs": len(years),
                "confidence_level": cfg["confidence_level"],
                "start": int(years[0]),
                "end": int(years[-1]),
                "low_ER": er[j],
                "high_ER": er[j + 1],
                "low_minus_high_ER": er[j] - er[j + 1],
                "lower": low,
                "upper": high,
                "finite_draw_fraction": finite,
            }
        )
    return (
        pd.DataFrame(rows),
        pd.DataFrame(comparisons),
        pd.concat(draws, ignore_index=True),
    )


def empirical_caption(summary, comparison):
    """Describe actual outputs without attributing uncertainty to an untested cause."""
    row = comparison[comparison.industry_id == 0].iloc[0]
    sides = summary[summary.industry_id == 0].set_index("portfolio")
    low, high = sides.loc["Low"], sides.loc["High"]
    return (
        f"Industry-neutral Low-minus-High ER is {row.low_minus_high_ER:.3f}, with a "
        f"{100 * row.confidence_level:g} percent paired interval "
        f"[{row.lower:.3f}, {row.upper:.3f}] from {int(row.n_obs)} common annual "
        "outcomes. The Low/High near-zero-denominator frequencies are "
        f"{low.near_zero_fraction:.1%}/{high.near_zero_fraction:.1%}; "
        "terminal-condition failures occur in "
        f"{low.terminal_failure_fraction:.1%}/{high.terminal_failure_fraction:.1%} "
        "of draws. Finite flagged draws remain in the interval. These diagnostics "
        "locate instability; they do not establish whether the underlying "
        "economic relationship is zero."
    )


def power_caption(metrics):
    """Summarize the complete simulation grid and its conditional interpretation."""
    null = metrics[metrics.true_difference == 0]
    alternatives = metrics[metrics.true_difference != 0]
    return (
        "Conditional simulation, not observed market evidence. Across the grid, "
        f"zero-effect rejection rates range from {null.rejection_rate.min():.1%} to "
        f"{null.rejection_rate.max():.1%}; alternative-effect detection rates "
        f"range from {alternatives.rejection_rate.min():.1%} to "
        f"{alternatives.rejection_rate.max():.1%}. Coverage ranges from "
        f"{metrics.coverage.min():.1%} to {metrics.coverage.max():.1%}. "
        "Rates are conditional on defined intervals; undefined frequencies and "
        "Monte Carlo standard errors are supplied separately. The null scenarios "
        "diagnose the size of the existing percentile interval procedure rather "
        "than assuming it is calibrated."
    )


def plots(draws, metrics, directory):
    """Plot all finite draws and the full simulation grid without tail truncation."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from ..figures import theme

    theme()
    matplotlib.rcParams["svg.hashsalt"] = "p22-er-uncertainty"
    directory = Path(directory) / "figures"
    directory.mkdir(parents=True, exist_ok=True)
    f = draws[draws.industry_id == 0]
    fig, axes = plt.subplots(2, 2, figsize=(9, 6), layout="constrained")
    colors = {"Low": "#1F6F5F", "High": "#B36A39"}
    for side, group in f.groupby("portfolio"):
        color = colors[side]
        axes[0, 0].hist(group.beta_return, bins=30, alpha=0.45, color=color, label=side)
        axes[0, 1].hist(group.denominator, bins=30, alpha=0.45, color=color)
        finite = np.isfinite(group.ER)
        axes[1, 0].scatter(
            group.loc[finite, "denominator"],
            group.loc[finite, "ER"],
            s=9,
            alpha=0.4,
            color=color,
        )
    axes[0, 0].legend()
    axes[0, 0].set(xlabel="Return slope (numerator)", ylabel="Bootstrap draws")
    axes[0, 1].axvline(0, color="black", lw=0.8)
    axes[0, 1].set(xlabel="1 - rho x dp slope (denominator)", ylabel="Bootstrap draws")
    axes[1, 0].axvline(0, color="black", lw=0.8)
    axes[1, 0].set(
        xlabel="Denominator", ylabel="ER, symmetric log scale", yscale="symlog"
    )
    wide = f.pivot(index="draw", columns="portfolio", values="ER")
    diff = (wide.Low - wide.High).to_numpy()
    diff = diff[np.isfinite(diff)]
    bins = np.sinh(np.linspace(np.arcsinh(diff.min()), np.arcsinh(diff.max()), 41))
    if np.unique(bins).size > 1:
        axes[1, 1].hist(diff, bins=bins, color="#455A64", alpha=0.8)
    axes[1, 1].set(
        xlabel="Low-minus-High ER, symmetric log scale",
        ylabel="Bootstrap draws",
        xscale="symlog",
    )
    fig.suptitle("Industry-neutral ER: numerator, denominator and paired uncertainty")
    for extension in ["svg", "png"]:
        fig.savefig(
            directory / f"er_uncertainty.{extension}",
            dpi=180,
            metadata={"Date": None} if extension == "svg" else None,
        )
    plt.close(fig)
    effects = sorted(metrics.true_difference.unique())
    nominal = metrics.confidence_level.iloc[0]
    labels = {
        "observed_calendar": "Observed calendar",
        "contiguous_same_n": "Contiguous, same count",
        "contiguous_long": "Contiguous, longer sample",
    }
    fig, axes = plt.subplots(
        2,
        len(effects),
        figsize=(11, 6),
        sharey="row",
        layout="constrained",
        squeeze=False,
    )
    for j, effect in enumerate(effects):
        subset = metrics[metrics.true_difference == effect]
        for design, group in subset.groupby("sample_design", sort=False):
            group = group.sort_values("persistence")
            axes[0, j].errorbar(
                group.persistence,
                group.rejection_rate,
                yerr=1.96 * group.rejection_mc_se,
                marker="o",
                label=labels[design],
            )
            axes[1, j].errorbar(
                group.persistence,
                group.coverage,
                yerr=1.96 * group.coverage_mc_se,
                marker="o",
            )
        axes[0, j].set_title(f"True ER difference = {effect:g}")
        axes[0, j].axhline(1 - nominal, color="grey", linestyle=":")
        axes[1, j].axhline(nominal, color="grey", linestyle=":")
        axes[1, j].set_xlabel("Declared dp persistence")
    axes[0, 0].set_ylabel("Rejection rate")
    axes[1, 0].set_ylabel("Coverage of true difference")
    for ax in axes.flat:
        ax.set_ylim(-0.02, 1.02)
    axes[0, 0].legend(fontsize=7)
    fig.suptitle("Conditional AR(1) simulation; bars are Monte Carlo uncertainty")
    for extension in ["svg", "png"]:
        fig.savefig(
            directory / f"er_power.{extension}",
            dpi=180,
            metadata={"Date": None} if extension == "svg" else None,
        )
    plt.close(fig)


def section(table, directory=DIRECTORY):
    """Render an explicit observed-data / simulated-data dashboard distinction."""
    directory = Path(directory)
    summary = pd.read_csv(directory / "diagnostics.csv")
    comparison = pd.read_csv(directory / "comparisons.csv")
    metrics = pd.read_csv(directory / "simulation_metrics.csv")
    shown = summary[
        [
            "comparison",
            "portfolio",
            "n_pairs",
            "denominator",
            "lower",
            "upper",
            "near_zero_fraction",
            "terminal_failure_fraction",
        ]
    ]
    links = "".join(
        f'<li><a href="er_uncertainty/{name}">{escape(name)}</a></li>'
        for name in ARTIFACTS
        if name.endswith((".csv", ".json"))
    )
    return (
        '<h2 id="er-uncertainty">Why are the ER intervals wide?</h2>'
        f"<p>{escape(empirical_caption(summary, comparison))}</p>{table(shown)}"
        '<img src="er_uncertainty/figures/er_uncertainty.svg" '
        'alt="ER ratio instability diagnostics">'
        "<h3>Conditional power and coverage experiment</h3>"
        f"<p>{escape(power_caption(metrics))}</p>"
        '<img src="er_uncertainty/figures/er_power.svg" '
        'alt="Simulation size, power and interval coverage">'
        f"<p>{escape(METHOD_NOTE)}</p><details><summary>Download evidence</summary>"
        f"<ul>{links}</ul></details>"
    )


def build(
    annual_path=None,
    output_dir=None,
    config_path=CONFIG,
    progress=print,
    source_url=None,
):
    """Build reproducible observed diagnostics and a fully labeled simulation ledger."""
    annual_path = (
        Path(annual_path) if annual_path is not None else RESULTS / "annual.csv"
    )
    directory = Path(output_dir) if output_dir is not None else DIRECTORY
    cfg = configuration(config_path)
    annual = pd.read_csv(annual_path)
    years, values, inventory = aligned_pairs(annual)
    summary, comparison, draws = diagnostics(years, values, cfg)
    metrics, trials, calibration = experiment(values[:2], years, cfg, progress)
    directory.mkdir(parents=True, exist_ok=True)
    for name, frame in [
        ("diagnostics", summary),
        ("comparisons", comparison),
        ("bootstrap_draws", draws),
        ("sample_years", inventory),
        ("simulation_metrics", metrics),
        ("simulation_trials", trials),
    ]:
        frame.to_csv(directory / f"{name}.csv", index=False)
    plots(draws, metrics, directory)

    def table(frame):
        return (
            '<div style="overflow:auto">'
            + frame.to_html(index=False, float_format=lambda x: f"{x:.4f}")
            + "</div>"
        )

    body = (
        section(table, directory)
        .replace('href="er_uncertainty/', 'href="')
        .replace('src="er_uncertainty/', 'src="')
    )
    (directory / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        "<title>ER uncertainty and power</title>"
        "<style>body{font:16px system-ui;max-width:1100px;margin:3rem auto;"
        "padding:0 1rem;color:#24312c}img{max-width:100%}"
        "td,th{padding:.4rem;border-bottom:1px solid #ddd}"
        "p{line-height:1.6}</style>"
        "<h1>ER uncertainty and conditional power</h1>" + body + "</html>"
    )
    from ..submission import tex_escape

    prose = (
        empirical_caption(summary, comparison)
        + " "
        + power_caption(metrics)
        + " "
        + METHOD_NOTE
    )
    (directory / "summary.tex").write_text(tex_escape(prose) + "\n")
    write_json(
        directory / "manifest.json",
        {
            "analysis": "ER uncertainty and conditional finite-sample experiment",
            "protocol": cfg,
            "input_sha256": sha256(annual_path),
            "input_source_url": source_url,
            "software": {
                "python": platform.python_version(),
                "numpy": np.__version__,
                "pandas": pd.__version__,
            },
            "calibration": calibration,
            "common_outcome_years": years.tolist(),
            "calendar_run_lengths": contiguous_lengths(years),
            "simulation_assumptions": [
                "Joint Gaussian innovations with constant observed residual covariance",
                "Declared stationary AR(1), not fitted structural persistence",
                "Known population ER differences; linearized present-value identity",
                "Full calendar paths simulated before the observed missing-year mask",
                "Regressions and rho refitted in each dataset and bootstrap draw",
                "Rates conditional on defined intervals; undefined rates shown",
                "Exploratory design after the original intervals were inspected",
            ],
            "note": METHOD_NOTE,
            "code_sha256": {
                p.name: sha256(p)
                for p in [
                    Path(__file__),
                    Path(__file__).with_name("er_power.py"),
                    Path(__file__).with_name("estimate.py"),
                ]
            },
            "config_sha256": sha256(config_path),
            "output_sha256": {
                name: sha256(directory / name)
                for name in ARTIFACTS
                if name != "manifest.json"
            },
        },
    )
    return summary, comparison, metrics


def main():
    """Run from public aggregate annual data or the normal configured output root."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--annual", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--source-url", help="Optional provenance URL of the supplied aggregate CSV"
    )
    parser.add_argument("--config", type=Path, default=CONFIG)
    args = parser.parse_args()
    build(args.annual, args.output, args.config, source_url=args.source_url)


if __name__ == "__main__":
    main()
