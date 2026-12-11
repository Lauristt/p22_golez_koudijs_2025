# ER uncertainty and conditional power

This extension asks why the tracker's Low-minus-High ER intervals are wide and
how the same estimator behaves in controlled finite samples. The analysis is
exploratory: its design was specified after inspecting the original wide
intervals. It preserves the original estimator, point estimates and bootstrap
procedure. It does not add a claim of a significant payout effect.

## Run it

The analysis only needs the aggregate annual portfolios already published by the
project. It does not require a WRDS account or individual stock/accounting rows:

```sh
curl --fail --location \
  https://lauristt.github.io/p22-equity-duration-site/sector/annual.csv \
  --output /tmp/p22-annual.csv
uv run python -m p22.sector.er_uncertainty \
  --annual /tmp/p22-annual.csv \
  --output _output/sector/er_uncertainty \
  --source-url https://lauristt.github.io/p22-equity-duration-site/sector/annual.csv
```

The normal pipeline uses `uv run doit sector_er_uncertainty`, after
`sector_construct`. `doit sector`, the generated report, publication staging and
the site release manifest include the new summaries and figures. The standalone
HTML at `_output/sector/er_uncertainty/index.html` can be reviewed without building
the complete licensed-data submission.

The protocol lives in `config/er_uncertainty.json`. A full run has 500 diagnostic
draws and 27 Monte Carlo scenarios, each with 500 trials and 499 bootstrap draws.
Seeds, calibration, input/config/code/output hashes, exact outcome years and
software versions are saved in `manifest.json`. Numeric results are seeded;
environment versions remain relevant to exact rendering and floating-point bytes.

## Observed-data diagnostics

ER is the ratio `beta_return / (1 - rho * beta_dp)`, where rho is computed from
the sample mean of log dividend yield. A denominator near zero can magnify modest
changes in fitted slopes. The new summaries expose the numerator, persistence,
rho, denominator, ER, EDG and bootstrap flags for each portfolio.

The four Industry-neutral and Market-wide Low/High portfolios use the exact
intersection of valid outcome years used by the existing `comparison.csv`.
Each observation pairs a predictor with the following consecutive calendar year
inside the same construction segment. A missing year is never treated as an
adjacent observation. All portfolios and equations use the same calendar-aware
stationary bootstrap indices, with mean block length five years.

`bootstrap_draws.csv` retains every draw. The near-zero threshold `abs(denominator)
< 0.05` and the terminal condition `abs(rho * beta_dp) >= 1` are diagnostics, not
exclusion rules. Every finite ratio remains in the percentile intervals. Only
undefined ratios are omitted from quantiles, and their frequency is reported.
Symmetric-log axes show the complete finite range without clipping tails.

## Controlled simulation

Only the Industry-neutral Low/High portfolios calibrate the simulation. Separate
OLS regressions of next year's log dividend yield and return on this year's log
dividend yield supply residual innovations. Their joint covariance is estimated
in the order `(u_L, u_H, e_L, e_H)`, retaining cross-portfolio and cross-equation
correlation. The estimated empirical persistence is recorded, not silently
clipped or treated as the true structural parameter.

For centered log yield `z`, each portfolio follows:

```text
z_next = phi * z + u
r = mean_return + beta_r * z + e
g = mean_growth + beta_g * z + e + rho * u
rho = 1 / (1 + exp(mean_dp))
beta_r = theta * (1 - rho * phi)
beta_g = beta_r + rho * phi - 1
```

This imposes population ER `theta` and EDG `1 - theta`, and the centered linear
present-value identity holds observation by observation. The common average ER
is 0.5, so the imposed Low/High shares are `0.5 +/- difference / 2`. Changing the
mean ER or the covariance would be a different experiment.

The declared persistence grid is 0.80, 0.90 and 0.95, with true Low-minus-High ER
differences 0, 0.10 and 0.30. Each scenario uses a stationary joint initial state
and Gaussian innovations with the calibrated constant covariance. Three designs
compare the actual missing-year mask with the same number of contiguous outcome
pairs and 60 contiguous outcome pairs. A complete calendar state path is simulated
before applying the mask, preserving evolution through unobserved years.

Every trial re-estimates all regressions and rho, then applies the same paired
calendar bootstrap. No structural parameters are handed to the estimator.
`simulation_trials.csv` retains every trial and its flags. The summary reports
zero-effect rejection (type I error), alternative-effect rejection (power), true
effect coverage, undefined interval frequency, interval width, bias and RMSE.
Rate standard errors are `sqrt(p * (1-p) / N)`; rejection and coverage use defined
intervals, with their denominator shown explicitly. Undefined-interval Monte
Carlo errors use all trials. Error bars are 1.96 Monte Carlo standard errors,
not a separate economic confidence interval.

The null scenarios check calibration of the existing percentile procedure. A
high alternative rejection rate is not adequate evidence of a reliable test if
null rejection is also high or coverage is poor. The experiment is conditional
on its Gaussian AR(1) design and observed residual covariance. It excludes
portfolio reformation uncertainty, parameter uncertainty in calibration,
heteroskedasticity, structural breaks and historical accounting vintages. It
cannot establish that the real payout effect is zero or equals a simulated value.

## Validation

Independent tests check the present-value identity, exact full-path/masked-path
agreement, covariance calibration against matrix OLS, known population slopes,
common-year matching, paired sign reversal, retention of flagged finite draws,
undefined interval denominators, Monte Carlo standard errors, seeded trial
reproducibility and an end-to-end build with a synthetic annual-data fixture.

The original published point estimates and interval endpoints are checked against
the public aggregate snapshot in the run note below. This public-data check does
not certify the original stock-level construction or resolve the project's
historical Table 4 smoothing and accounting-vintage limitations.

## Public-snapshot run

The run uses the public deployment's aggregate `sector/annual.csv`, downloaded on
December 11, 2026. The deployment identifies source revision `95ac553`; the current
analysis branch starts from upstream revision `9d72052`. Thus the run documents
the published aggregate input rather than claiming to regenerate it from current
WRDS data. Input SHA-256 and a complete machine-readable output inventory are in
the generated manifest.

The common sample has 31 outcome pairs over 1973 through 2025, with five
consecutive runs of lengths 11, 15, 1, 2 and 2. The original paired comparisons
are reproduced to floating-point precision:

| Portfolio comparison | Low ER | High ER | Low minus High | Paired 95% interval |
| --- | ---: | ---: | ---: | --- |
| Industry-neutral | 0.5584 | 0.4692 | 0.0892 | [-4.0098, 2.8688] |
| Market-wide | 0.2873 | 0.2936 | -0.0064 | [-7.7105, 8.9724] |

| Portfolio | Near-zero denominator draws | Terminal-condition failures |
| --- | ---: | ---: |
| Industry-neutral Low | 6.4% | 1.4% |
| Industry-neutral High | 18.6% | 3.4% |
| Market-wide Low | 44.4% | 12.4% |
| Market-wide High | 36.2% | 8.8% |

All 500 draws per portfolio are finite and retained. The diagnostics show that
ratio instability occurs in these bootstrap resamples; they do not establish a
causal explanation for the underlying economic relationship.

The complete 27-scenario experiment ran 13,500 trials. Null rejection ranges
from 4.0% to 7.6%; detection ranges from 4.0% to 21.8% for a true difference of
0.10, and from 8.6% to 78.2% for a difference of 0.30. All simulated intervals
are defined. Under the observed missing-year mask:

| Declared persistence | Null rejection | Power, difference 0.10 | Power, difference 0.30 | Coverage, difference 0.30 |
| --- | ---: | ---: | ---: | ---: |
| 0.80 | 4.0% | 11.8% | 41.8% | 84.6% |
| 0.90 | 4.8% | 5.8% | 18.8% | 81.2% |
| 0.95 | 4.4% | 4.0% | 8.6% | 82.4% |

Monte Carlo standard errors across the full grid are at most 2.24 percentage
points for rejection and 1.93 points for coverage. Coverage ranges from 75.2%
to 96.0%, so nominal 95% percentile intervals can materially under-cover in this
controlled setting. Longer samples improve detection in the imposed alternatives,
but do not automatically repair coverage. The result supports caution about both
low detection and interval calibration; it does not turn the empirical interval
into evidence for a particular economic effect.

The run used Python 3.12.7, NumPy 1.26.4 and pandas 2.2.2. The annual input SHA-256
is `b1ddba16c4269dc953931da08126591306ca8171b57ed2d6f05c342092548e44`.
The public baseline comparison and this run differ by at most `7.3e-12` across
the two point differences and all interval endpoints.
