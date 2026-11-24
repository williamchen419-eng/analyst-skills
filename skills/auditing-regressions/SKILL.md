---
name: auditing-regressions
description: Use when running, choosing, or sanity-checking a regression — there's a dataset and a question, an estimator to pick, or a causal claim to defend or doubt before trusting it. Symptoms include "is this causal?", omitted-variable / reverse-causality / selection worries, robust vs clustered SEs, parallel trends, weak instruments, bad controls, reading regression output. Routes to the right approach for OLS, logit/probit, Poisson, IV/2SLS, FE/TWFE, DiD/event study, RDD, matching, synthetic control, ARIMA.
---

# Auditing Regressions

## Overview

The mistake a regression makes is almost never in the arithmetic — it's in the **identification**. Two rules carry this whole skill:

1. **Identification before estimation.** Decide *where the credible counterfactual comes from* before fitting anything. If you can't name a believable comparison group, the honest output is "descriptive, not causal": say so and make no causal claims (the descriptive result can still be reported).
2. **Robust SEs fix your error bars, not your bias.** HC1 / clustered standard errors help *inference* (with enough clusters); they do nothing about omitted-variable bias, reverse causality, selection, or measurement error. "I used HC1" is not a defense of a causal claim.

Estimand before estimator. Analysis, not summary.

## When to use

- You have data + a question and need to pick the right model.
- Someone (you, a paper, a sell-side note) makes a causal claim from a regression and you need to know if it holds.
- You ran something and want it pressure-tested before you trust or publish it.

Don't force the causal apparatus onto a task that is genuinely descriptive or predictive — but **say which of the three you're doing, out loud.**

## The workflow — don't skip a step

### 0. Frame before fitting
- **Estimand:** ATE / ATT / LATE / CATE — or honestly "descriptive / predictive."
- **Identifying assumption, in one sentence.** ("Conditional on X, treatment is as-good-as-random." / "Parallel trends." / "Z affects Y only through D.")
- **Say the comparison group out loud — "compared to what?"** Can't name it? You don't have a causal design yet.

### 1. Route to the design — where's the counterfactual? (see Design router)
This step is what stops everything collapsing into "just run OLS." Look at the whole catalog before defaulting.

### 2. Pick the mechanics
Outcome type × the design's estimator (see tables).

### 3. Stress-test the ONE load-bearing assumption (80/20)
Each design rests on one untestable-or-barely-testable bet. Attack *that*, not the twenty things that won't move the answer (see Design router, "load-bearing assumption" column). Always, for any OLS-flavored design:
- **Sign the OVB by hand:** bias ≈ (effect of omitted on Y) × (slope of omitted on the included X, given the other controls). Direction first, then worry about size.
- **Check for bad controls.** Never condition on a variable that is itself an *outcome* of treatment (a mechanism / collider) — it throws away part of the effect or opens a spurious (collider) path.

### 4. Try to break it
- **Placebo / falsification** — a "treatment" or outcome that should show no effect.
- **Alternative control group; alternative estimator** (TWFE vs Callaway-Sant'Anna).
- **Sample sensitivity; outlier battery** — with p = number of estimated coefficients including the intercept: Cook's D > 4/n, |DFFITS| > 2√(p/n), leverage > 2p/n, |studentized| > 2 (or 3). Report with and without; never trim to taste.
- **Confounder sensitivity** — how big would an unobserved confounder have to be to flip this? (Oster's δ; `sensemakr` for OLS; E-value, which lives on the risk-ratio scale.)
- "What would change my mind?" If the answer is "nothing," you're not doing inference.

### 5. Write it up honestly
One paragraph: the estimand, the identifying assumption, the estimate, **what would have to be true for it to be wrong**, and whether it survived the placebo. Re-stating the coefficient is summary; explaining why the comparison is or isn't causal is analysis.

## Design router — where does the counterfactual come from?

| You have… | Design | Load-bearing assumption | R |
|---|---|---|---|
| Random assignment | Experiment / diff-in-means | randomization (watch non-compliance, spillovers / SUTVA) | `lm_robust(y ~ z)` |
| Selection on observables only | Regression adjustment / matching | unconfoundedness + overlap; no bad controls | `lm_robust(y ~ d + X)` / PS matching (`MatchIt::matchit()`; with heterogeneous effects plain OLS is a variance-weighted average, so for the ATE consider `estimatr::lm_lin()` or weighting) |
| Endogenous treatment + a valid instrument | IV / 2SLS (gives a LATE) | relevance + exclusion + as-good-as-random Z (+ monotonicity for the LATE reading) | `feols(y ~ X \| d ~ z)` |
| Panel, one treatment date | DiD / TWFE | parallel trends | `feols(y ~ treat:post \| unit + time, cluster = ~unit)` |
| Panel, staggered timing | Event study + Callaway-Sant'Anna; Goodman-Bacon as diagnostic | parallel trends vs never- or not-yet-treated, no anticipation, absorbing treatment, overlap | `did::att_gt()`, `did::aggte()`, `bacondecomp::bacon()` (Sun–Abraham: `fixest::sunab()`) |
| Treatment assigned by a cutoff | RDD (sharp / fuzzy) | continuity at cutoff; no manipulation | `rdrobust()`, `rddensity()` |
| One treated unit, many donors | Synthetic control | no spillovers to donors, no donor-specific shocks, treated unit inside the donors' convex hull (pre-period fit is a diagnostic) | `Synth::synth()`, `tidysynth::synthetic_control()`, `augsynth::augsynth()` (GitHub: ebenmichael/augsynth); placebo-in-space inference |
| One series over time | ARIMA / forecast-as-counterfactual | nothing else changed at the intervention date, and pre-period dynamics would have continued (stationarity and white-noise residuals are diagnostics, not identification) | `forecast::auto.arima()`, ACF / PACF |

## Estimator by outcome type

| Outcome | Model | R | Note |
|---|---|---|---|
| Continuous | OLS | `lm_robust(y ~ ., se_type="HC1")` | log for skew / percent scale. If zeros: Poisson/PPML (`fixest::fepois`) or model the zero and positive margins separately; don't read `log1p` or `asinh` coefficients as percent effects (Chen & Roth 2024) |
| Binary | Logit / probit | `glm(y ~ ., family=binomial)` + `marginaleffects::avg_slopes()` (or `margins`) | report **average marginal effects**, not raw log-odds |
| Count | Poisson / negative binomial | `glm(..., family=poisson)` / `MASS::glm.nb` | Poisson + robust SEs stays consistent under overdispersion; NB is optional |
| Panel / FE / IV / DiD | — | `fixest::feols` | cluster at the level treatment is assigned, or at which units were sampled (Abadie et al. 2023; often the unit): `cluster = ~unit`; with few clusters (under about 30–50) use a wild cluster bootstrap (Cameron, Gelbach & Miller 2008; MacKinnon, Nielsen & Webb 2023); with very few *treated* clusters even that can fail, so consider randomization inference |

*Markdown note: a `\|` inside a code span in the tables above is an escaped pipe; type a plain `|` in R code.*

## Cross-sectional OLS workflow

A short sequence of nested specs (baseline → full controls), chosen in advance, with HC1, then diagnostics on the final model (refit with `lm()` for the diagnostics; same point estimates; packages: `estimatr`, `car`, `lmtest`, `modelsummary`):
- `lm_robust(y ~ x, se_type="HC1")`, add controls one at a time in the pre-chosen order, table via `modelsummary(..., stars=TRUE, statistic="std.error")`.
- Diagnostics: residuals-vs-fitted (non-linearity), `vif()` (>5 flag), `bptest()` (heteroskedasticity → already handled by HC1), the outlier battery above.
- **But:** none of that touches identification. After diagnostics pass, you still owe Step 3. Robust SEs are not a causal defense.

If you keep R code or notes for the chosen estimator, use them for the mechanics; this skill decides *which* method and *what to doubt*, not how to type it.

## Common mistakes

| Mistake | Reality |
|---|---|
| "Robust / clustered SEs, so it's solid." | SEs fix inference, not bias. Identification is a separate question. |
| Control for everything to "be safe." | Conditioning on a post-treatment variable (mechanism / collider) injects bias. More controls ≠ less bias. |
| Report raw logit coefficients. | They're log-odds. Report average marginal effects. |
| TWFE on staggered treatment, no check. | Forbidden comparisons can flip the sign. Run Goodman-Bacon + Callaway-Sant'Anna. |
| Weak instrument waved through. | Report the effective first-stage F (Montiel Olea–Pflueger; equals the Kleibergen–Paap F with one instrument), not the conventional (non-robust) first-stage F when errors are heteroskedastic, serially correlated or clustered. If it isn't large, use weak-IV-robust inference (Anderson–Rubin CI or tF; Lee et al. 2022 show a valid 5% t-test can need F near 100). A weak IV can be worse than OLS, especially if exclusion is even slightly violated. |
| Regress two trending series. | Spurious correlation. Test for unit roots first: detrend if trend-stationary, difference if I(1) and not cointegrated; if they are cointegrated (Engle–Granger with its own critical values, or Johansen), the levels coefficient is consistent, but conventional t-stats are not valid: use DOLS/FMOLS or an error-correction model for inference. |
| "Parallel trends looks fine." | Show the event-study pre-trends, but they have low power: use Callaway–Sant'Anna or Sun–Abraham leads under staggered timing and add a sensitivity analysis (HonestDiD, Rambachan & Roth 2023). |

## Red flags — stop and rethink

- You fit the model before you could name the comparison group.
- Your only defense of causality is a small p-value or robust SEs.
- You added a control because it raised R² or made the result significant.
- You can't say what evidence would change your mind.

## Notes

- Python equivalents: `statsmodels`, `linearmodels` (IV, panel), `pyfixest` (fixest-style), `differences` / `csdid` (staggered DiD), `rdrobust`.
- Key sources: Goodman-Bacon 2021 (TWFE decomposition); Callaway & Sant'Anna 2021; Sun & Abraham 2021; Oster 2019; VanderWeele & Ding 2017 (E-value); Cinelli & Hazlett 2020 (`sensemakr`); Chen & Roth 2024 (logs with zeros); Lee, McCrary, Moreira & Porter 2022 (weak-IV t-ratios); Abadie, Athey, Imbens & Wooldridge 2023 (clustering); Rambachan & Roth 2023 (HonestDiD); Roth 2022 (low power of pre-trend tests); Montiel Olea & Pflueger 2013 (effective F); Cameron, Gelbach & Miller 2008 and MacKinnon, Nielsen & Webb 2023 (guide to cluster-robust inference, incl. the wild cluster bootstrap); de Chaisemartin & D'Haultfœuille 2020 (TWFE sign flips).
