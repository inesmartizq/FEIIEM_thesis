"""
tf_bootstrap.py — The new model, step 12 (step 13 on the page): the block wild bootstrap (the "tf_bootstrap" step of
main.py).

The model of step 12 is that of step 11 (tf_step_1.py, THE STEPS OF THE MODEL): stages 1 to 6 run it unchanged. This
file adds what step 12 is about, failure 5: uncertainty measured without assuming errors of a similar size.

WHY (failure 5; Choosing the model, section 11)
    The standard errors of stage 4 and the F-tests of stage 6 and of the segments (step 9) assume prediction errors of
    a similar size in every hour. The spreads have extreme hours, and the model keeps them: they are the balancing
    costs the question is about. The errors of ID-BAL keep an excess kurtosis of about 70 to 90, and the top 1 % of the
    hours carry more than half of their squared size. With such errors the standard errors can be too small and the F
    distribution is not the right yardstick. The bootstrap measures the uncertainty from the errors themselves.

THE BLOCK WILD BOOTSTRAP (one draw)
    1. The prediction errors eps_t of the fitted model (t = START .. N-1) are cut into blocks of one week (168 hours,
       counted from hour START).
    2. Each block is multiplied by +1 or -1, at random with probability 1/2 each (Rademacher weights):
       eps*_t = w_block(t) eps_t. Every hour keeps the size of its own error, extreme or not, and an extreme week
       stays together, so the draws keep both the errors of very different sizes and their clustering in time.
    3. A new spread is built from the model: the same mean (c plus the response to the wind error), and noise made
       from eps*_t by the noise model, N*_t = eps*_t + phi_1 N*_(t-l1) + phi_2 N*_(t-l2) + ... The hours before START
       keep their noise, as the past of the later hours. The wind error stays as observed.
    4. The model is estimated again on the new spread, by the same prediction error method as stage 4.
    Over DRAWS draws, the spread of the estimates is their uncertainty: the bootstrap standard error (the standard
    deviation of the draws) and the 95 % band (the 2.5 % and 97.5 % quantiles).

THE QUESTIONS (for DK1 and DK2, DA-ID and ID-BAL; the chosen model of each step from 12 on)
    1. The response. The chosen model is the data generator. The bootstrap standard error and band of every response
       coefficient (omega, delta, the lead), of h_k (k = -2 .. 24) and of H(1), next to those of stages 4 and 6.
    2. The F-test of stage 6 (Madsen eq. 6.100), the same statistic, with its p-value from the bootstrap instead of the
       F table. The draws are made under H0: the model without the wind error (spread_t = c + N_t, the same noise lags)
       is the data generator, and every draw estimates both models and computes F*. The p-value is the share of draws
       with F* at least the F of the data, (1 + #{F* >= F}) / (DRAWS + 1).
    3. The segment F-tests of step 9 (tf_step_4.py, section 7), now on the model of step 12: the lead of ID-BAL is part
       of the response of each group, shared or not as the rest of it. For each comparison (A = B = C, A = B, B = C)
       the restricted fit is the data generator, with the noise model of each segment, and every draw estimates the
       restricted and the separate model, weighted by the sigma_g of the data as in step 9, and computes F*; the
       p-value as in 2. The F-tests are the same as in step 9; only the yardstick changes.

    The bootstrap does not remove the large-sample problem (Choosing the model, section 10): with about 8,400 hours a
    small effect is still significant. The reading stays on the size of the response, now with bands that allow for
    the extreme hours.

    4. From step 14 on (step 15 on the page): the cross-correlation tests of stages 2 and 5, with the same yardstick.
       The chosen model is the data generator, as in 1: it holds no link with the wind error beyond the lags the model
       has, so its draws show how large the tests and the correlations come out by chance alone, with these errors.
       In every draw the model is estimated again, and the tests are computed exactly as stages 2 and 5 compute them:
         stage 5, before   Q = N sum r_ae(k)^2, k = -24 .. -1, the errors and the new part of the wind error alpha_t
         stage 5, after    the same for k = 0 .. 24
         stage 2, before   Q = N sum r_ab(k)^2 of alpha_t and the pre-whitened spread beta_t, k = -24 .. -1, or beyond
                           the lead where the model has it (k = -24 .. -2 with one hour of lead)
       Each p-value is the share of draws at least as large as the data, as in 2. The band of each lag k is the 95 %
       quantile of |r_ae(k)| over the draws, in place of +-2/sqrt(N). The check of the links left out (stage 4,
       section 5) is made again with the lags whose correlation lies outside that band, and each response coefficient's
       change is measured in its bootstrap standard error, the standard error read from step 12 on. The tests and the
       rules are the same; only the yardstick changes, as for the F-tests.

RUNNING TIME
    Every draw estimates a model again, starting from the estimates of the data. The model is almost linear in its
    parameters, so each estimate takes a few evaluations and reaches the same optimum as a much tighter search (checked
    on 50 draws of ID-BAL: estimates within 0.2 %, sums of squares within 1e-11). The work is shared by WORKERS
    processes (one task per zone, spread and question: five per pair, six from step 14 on), and the step takes minutes,
    not hours. A task whose model an earlier step already had is copied from it (task_key in run).

OUTPUT (plots/<name>/tf_bootstrap/; every row starts with its step, 12)
    coefficients.csv  per zone, spread and response coefficient: the estimate, the standard error of stage 4 (and with
                      the memory left), the bootstrap standard error, its ratio to the standard error with the memory
                      left, the 95 % band, and the draws whose estimation did not converge
    response.csv      per zone, spread and hour k: h_k (per 100 MW), its standard error of stage 6, the bootstrap standard
                      error and band; k = "total" is H(1)
    ftest.csv         per zone and spread: F of stage 6, its degrees of freedom, the p-value of the F table and of the
                      bootstrap, the draws
    segment_tests.csv per zone, spread and comparison: F, its degrees of freedom, the p-value of the F table and of the
                      bootstrap, the draws
    cross_tests.csv   from step 14 on, per zone, spread and test (stage 2 before, stage 5 before, stage 5 after): the
                      lags, Q, its degrees of freedom, the p-value of the chi-square table and of the bootstrap, the draws
    cross_band.csv    from step 14 on, per zone, spread and lag k = -24 .. 24: r_ae(k) of the data, the band +-2/sqrt(N)
                      and the bootstrap band
    links.csv         from step 14 on, per zone, spread and parameter, the columns of sensitivity.csv of stage 4: the
                      model with the links outside the bootstrap band (their lags in "links"; with none, the chosen
                      model itself), each response coefficient's change in its bootstrap standard error (base_se), and
                      the links themselves
"""

import os
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.optimize import least_squares
from scipy.signal import lfilter
from scipy.stats import chi2
from scipy.stats import f as f_distribution

from models import tf_step_4 as stage4
from models import tf_step_6 as stage6

# main.py deletes these folders under plots/<name>/ before the step runs, so no old result is left behind
FOLDERS = ["tf_bootstrap"]

# ---------------------------------------------------------------------------
# SETTINGS OF THE BOOTSTRAP
# ---------------------------------------------------------------------------
FIRST_STEP = 12             # the first step of the model it belongs to (step 13 on the page); the model from stage 4
# Every step from it on gets its bootstrap; a step whose chosen models are those of the step before (the same
# parameters and estimates) gets the same draws, copied rather than computed again (the same data, model and seeds
# would give the same numbers)
BOOT_STEPS = [step for step in stage4.STEPS if step >= FIRST_STEP]
WIND, SPREADS, ZONES = stage4.WIND, stage4.SPREADS, stage4.ZONES       # as in stages 1 to 6
LOCAL, YEAR, CALENDAR, START = stage4.LOCAL, stage4.YEAR, stage4.CALENDAR, stage4.START
BLOCK = 168                 # the blocks of the wild bootstrap: one week of hours, from hour START on
DRAWS = 999                 # draws for the response and the F-test of stage 6
SEGMENT_DRAWS = 999         # draws for each segment comparison
SEED = 20261201             # the random signs are drawn from this seed, so a run can be repeated exactly
WORKERS = 6                 # processes working at the same time (the machine has more cores; the rest stay free)
PER = 100.0                 # h_k and H(1) per 100 MW of wind error, as in stage 6
COMPARISONS = {"A = B = C": "shared", "A = B": "A = B", "B = C": "B = C"}   # the segment tests: restricted fit
CROSS_FROM = 14             # from this step on: question 4, the cross-correlation tests of stages 2 and 5
CROSS_LAGS = 24             # ... at k = -24 .. 24, as in stage 5
BAND_LEVEL = 0.95           # the bootstrap band of a lag: this quantile of |r| over the draws, as +-2/sqrt(N) is ~95 %


def cross_correlation(a: np.ndarray, b: np.ndarray, ks) -> np.ndarray:
    """r(k) = corr(a_t, b_(t+k)) for each k (k < 0: b before a), exactly as stages 2 and 5 compute it."""
    da, db, n = a - a.mean(), b - b.mean(), len(a)
    scale = n * da.std() * db.std()
    return np.array([((da[:n - k] * db[k:]).sum() if k >= 0 else (da[-k:] * db[:n + k]).sum()) / scale for k in ks])


def prewhitened(series: np.ndarray, lags: list, coefficients: list) -> np.ndarray:
    """pi(B) series from the first hour with a complete past, without the constant, as in stage 2."""
    first = max(lags)
    out = series[first:].copy()
    for lag, a in zip(lags, coefficients):
        out -= a * series[first - lag:len(series) - lag]
    return out


def signs(n_errors: int, rng: np.random.Generator) -> np.ndarray:
    """One Rademacher weight (+1 or -1, probability 1/2 each) per block of BLOCK hours, repeated over its hours."""
    n_blocks = -(-n_errors // BLOCK)
    return np.repeat(rng.choice([-1.0, 1.0], n_blocks), BLOCK)[:n_errors]


def ar_polynomial(noise_lags: list, phi: np.ndarray) -> np.ndarray:
    """The coefficients of phi(B) = 1 - phi_1 B^l1 - phi_2 B^l2 - ...: eps_t = phi(B) N_t, as in stage 4."""
    a = np.zeros(max(noise_lags, default=0) + 1)
    a[0] = 1.0
    for coefficient, lag in zip(phi, noise_lags):
        a[lag] -= coefficient
    return a


def new_spread(mean: np.ndarray, eps: np.ndarray, a: np.ndarray, w: np.ndarray) -> np.ndarray:
    """One draw: the model's mean plus noise made from the errors with random signs from hour START on. eps holds the
    errors of every hour 0 .. N-1; N*_t solves phi(B) N*_t = eps*_t (lfilter with the noise model as denominator), so
    the hours before START get their own noise back exactly."""
    e = eps.copy()
    e[START:] *= w
    return mean + lfilter([1.0], a, e)


def new_segment_spread(mean: np.ndarray, eps: np.ndarray, segment: np.ndarray, noise_lags: list, phi: np.ndarray,
                       w: np.ndarray) -> np.ndarray:
    """As new_spread for the model with segments, whose noise model differs by segment: N*_t = eps*_t +
    sum_j phi_(g(t), j) N*_(t - l_j), g(t) the segment of hour t (the inverse of segment_errors in stage 4)."""
    e = eps.copy()
    e[START:] *= w
    noise = np.zeros_like(e)
    for t in range(len(e)):
        value = e[t]
        for j, lag in enumerate(noise_lags):
            if t >= lag:
                value += phi[segment[t], j] * noise[t - lag]
        noise[t] = value
    return mean + noise


def response_of(theta: np.ndarray, model: dict) -> tuple:
    """h_k for k = -lead .. 24 and H(1), per 100 MW, of the parameters theta (the layout of stage 4)."""
    b, r, s, day, lead = model["b"], model["r"], model["s"], model["day"], model["lead"]
    n_omega = s + 1 + int(day)
    omega, delta = theta[1:1 + n_omega], theta[1 + n_omega:1 + n_omega + r]
    leads = theta[len(theta) - lead:] if lead else np.array([])
    h = PER * stage6.impulse_response(stage4.numerator(omega, b, day), delta, b)        # k = 0 .. 24
    total = PER * (omega.sum() / (1 + delta.sum()) + leads.sum())
    return np.concatenate([PER * leads[::-1], h]), total                                # k = -lead .. 24


def band(values: np.ndarray) -> tuple:
    """The bootstrap standard error and 95 % band of draws (rows) of one or more quantities (columns)."""
    return values.std(axis=0, ddof=1), np.quantile(values, 0.025, axis=0), np.quantile(values, 0.975, axis=0)


# ---------------------------------------------------------------------------
# THE TASKS (each runs in its own process; data and model come as arguments)
# ---------------------------------------------------------------------------
def response_task(pair: dict, draws: int) -> dict:
    """Question 1: the chosen model as data generator, draws (DRAWS) draws, the estimates again for each."""
    m = pair["model"]
    theta, extra = m["theta"], stage4.lead_lags(m["lead"])
    args = (m["b"], m["r"], m["s"], m["noise_lags"], m["day"], extra)
    mean, _, eps = stage4.prediction_errors(theta, pair["x"], pair["y"], *args, parts=True)
    a = ar_polynomial(m["noise_lags"], theta[m["phi_at"]])
    rng = np.random.default_rng([SEED, pair["index"], 1])
    estimates, failed = [], 0
    for _ in range(draws):
        y_star = new_spread(mean, eps, a, signs(len(eps) - START, rng))
        fit = least_squares(stage4.prediction_errors, theta, args=(pair["x"], y_star, *args), method="lm",
                            x_scale="jac")
        failed += int(fit.status <= 0)
        estimates.append(fit.x)
    estimates = np.array(estimates)
    responses = np.array([np.concatenate([h, [total]]) for h, total in (response_of(t, m) for t in estimates)])
    return {"kind": "response", "pair": pair["key"], "estimates": estimates, "responses": responses, "failed": failed}


def ftest_task(pair: dict, draws: int) -> dict:
    """Question 2: the F-test of stage 6 with its p-value from draws (DRAWS) draws under H0 (no wind error)."""
    m = pair["model"]
    theta, extra = m["theta"], stage4.lead_lags(m["lead"])
    args = (m["b"], m["r"], m["s"], m["noise_lags"], m["day"], extra)
    x, y, lags = pair["x"], pair["y"], m["noise_lags"]
    q = m["n_response"]                                 # the response coefficients dropped under H0
    # The data: F of stage 6, with the model without the wind error estimated as there
    without = least_squares(stage6.errors_without, np.concatenate([[theta[0]], theta[m["phi_at"]]]),
                            args=(y, lags), method="lm", x_scale="jac")
    eps1 = stage4.prediction_errors(theta, x, y, *args)
    n_hours, n_params = len(eps1), len(theta)

    def f_of(ssr0: float, ssr1: float) -> float:
        return ((ssr0 - ssr1) / q) / (ssr1 / (n_hours - n_params))

    f_data = f_of(float(without.fun @ without.fun), float(eps1 @ eps1))
    # H0 as data generator: spread_t = c + N_t, with the noise model of the fit without the wind error
    noise0 = y - without.x[0]
    a0 = ar_polynomial(lags, without.x[1:])
    eps0 = lfilter(a0, [1.0], noise0)                   # its errors, every hour
    rng = np.random.default_rng([SEED, pair["index"], 2])
    f_draws, failed = [], 0
    for _ in range(draws):
        y_star = new_spread(np.full_like(y, without.x[0]), eps0, a0, signs(len(y) - START, rng))
        fit0 = least_squares(stage6.errors_without, without.x, args=(y_star, lags), method="lm", x_scale="jac")
        fit1 = least_squares(stage4.prediction_errors, theta, args=(x, y_star, *args), method="lm", x_scale="jac")
        failed += int(fit0.status <= 0) + int(fit1.status <= 0)
        f_draws.append(f_of(float(fit0.fun @ fit0.fun), float(fit1.fun @ fit1.fun)))
    f_draws = np.array(f_draws)
    return {"kind": "ftest", "pair": pair["key"], "row": {
        "F": f_data, "df1": q, "df2": n_hours - n_params,
        "p_table": float(f_distribution.sf(f_data, q, n_hours - n_params)),
        "p_bootstrap": float((1 + (f_draws >= f_data).sum()) / (draws + 1)), "draws": draws, "failed": failed}}


def segment_task(pair: dict, draws: int, comparison: str) -> dict:
    """Question 3: one segment comparison, with its p-value from draws (SEGMENT_DRAWS) draws under its H0."""
    m = pair["model"]
    xs, ys, segment = pair["xs"], pair["ys"], pair["segment"]
    lags, n_seg = m["noise_lags"], len(stage4.SEGMENTS)
    theta = m["theta"]
    response_start = np.concatenate([theta[1:1 + m["n_response"] - m["lead"]],          # omega, delta
                                     theta[len(theta) - m["lead"]:] if m["lead"] else []])   # the lead
    phi_start = theta[m["phi_at"]]

    def start(groups: list) -> np.ndarray:            # as section 7 of stage 4: every segment from the chosen model
        return np.concatenate([np.full(n_seg, theta[0]), np.tile(response_start, max(groups) + 1),
                               np.tile(phi_start, n_seg)])

    def fit(groups: list, sigma: np.ndarray, y: np.ndarray, from_theta: np.ndarray):
        return least_squares(stage4.segment_errors, from_theta, method="lm", x_scale="jac",
                             args=(xs, y, segment, groups, m["b"], m["r"], m["s"], m["day"], lags, sigma, (),
                                   m["lead"]))

    separate_groups, restricted_groups = stage4.SEGMENT_FITS["separate"], stage4.SEGMENT_FITS[COMPARISONS[comparison]]
    # The data, as in step 9: sigma_g from the unweighted separate fit, then both fits weighted by 1/sigma_g
    unweighted = fit(separate_groups, np.ones(n_seg), ys, start(separate_groups))
    kept = segment[START:]
    sigma = np.array([unweighted.fun[kept == g].std() for g in range(n_seg)])
    separate = fit(separate_groups, sigma, ys, start(separate_groups))
    restricted = fit(restricted_groups, sigma, ys, start(restricted_groups))
    n_obs, n_separate = len(separate.fun), len(separate.x)
    q = n_separate - len(restricted.x)

    def f_of(s_restricted: float, s_separate: float) -> float:
        return ((s_restricted - s_separate) / q) / (s_separate / (n_obs - n_separate))

    f_data = f_of(float(restricted.fun @ restricted.fun), float(separate.fun @ separate.fun))
    # H0 as data generator: the restricted fit, with the noise model of each segment
    mean, _, eps = stage4.segment_errors(restricted.x, xs, ys, segment, restricted_groups, m["b"], m["r"], m["s"],
                                         m["day"], lags, sigma, (), m["lead"], parts=True)
    at = n_seg + (max(restricted_groups) + 1) * m["n_response"]
    phi = restricted.x[at:at + n_seg * len(lags)].reshape(n_seg, len(lags))
    rng = np.random.default_rng([SEED, pair["index"], 3, list(COMPARISONS).index(comparison)])
    f_draws, failed = [], 0
    for _ in range(draws):
        y_star = new_segment_spread(mean, eps, segment, lags, phi, signs(len(ys) - START, rng))
        fit_r = fit(restricted_groups, sigma, y_star, restricted.x)
        fit_s = fit(separate_groups, sigma, y_star, separate.x)
        failed += int(fit_r.status <= 0) + int(fit_s.status <= 0)
        f_draws.append(f_of(float(fit_r.fun @ fit_r.fun), float(fit_s.fun @ fit_s.fun)))
    f_draws = np.array(f_draws)
    return {"kind": "segments", "pair": pair["key"], "row": {
        "comparison": comparison, "F": f_data, "df1": q, "df2": n_obs - n_separate,
        "p_table": float(f_distribution.sf(f_data, q, n_obs - n_separate)),
        "p_bootstrap": float((1 + (f_draws >= f_data).sum()) / (draws + 1)), "draws": draws, "failed": failed}}


def cross_task(pair: dict, draws: int) -> dict:
    """Question 4 (step 14 on): the cross-correlation tests of stages 2 and 5 and the band of each lag, from draws of
    the chosen model; then the check of the links left out with the lags outside the bootstrap band."""
    m = pair["model"]
    theta, extra = m["theta"], stage4.lead_lags(m["lead"])
    args = (m["b"], m["r"], m["s"], m["noise_lags"], m["day"], extra)
    x, y = pair["x"], pair["y"]
    filter_lags, filter_coefficients = pair["filter"]
    # alpha_t as stage 5 has it (the filter of stage 1 on every hour, read from START) and as stage 2 has it (from the
    # first hour with a complete past); the wind error is the same in every draw, so alpha_t is too
    alpha = x.copy()
    for lag, a in zip(filter_lags, filter_coefficients):
        alpha[lag:] -= a * x[:-lag]
    alpha5, alpha2 = alpha[START:], prewhitened(x, filter_lags, filter_coefficients)
    ks5 = list(range(-CROSS_LAGS, CROSS_LAGS + 1))
    ks2 = list(range(-CROSS_LAGS, -m["lead"]))   # stage 2 before the wind error, beyond the lead where there is one

    def statistics(spread: np.ndarray, errors: np.ndarray) -> tuple:
        return (cross_correlation(alpha5, errors, ks5),
                cross_correlation(alpha2, prewhitened(spread, filter_lags, filter_coefficients), ks2))

    mean, _, eps = stage4.prediction_errors(theta, x, y, *args, parts=True)
    data5, data2 = statistics(y, eps[START:])
    a_poly = ar_polynomial(m["noise_lags"], theta[m["phi_at"]])
    rng = np.random.default_rng([SEED, pair["index"], 4])
    r5_draws, r2_draws, thetas, failed = [], [], [], 0
    for _ in range(draws):
        y_star = new_spread(mean, eps, a_poly, signs(len(eps) - START, rng))
        fit = least_squares(stage4.prediction_errors, theta, args=(x, y_star, *args), method="lm", x_scale="jac")
        failed += int(fit.status <= 0)
        r5, r2 = statistics(y_star, fit.fun)
        r5_draws.append(r5)
        r2_draws.append(r2)
        thetas.append(fit.x)
    r5_draws, r2_draws, thetas = np.array(r5_draws), np.array(r2_draws), np.array(thetas)

    # the tests: Q of the data against Q of the draws, with the degrees of freedom of stages 2 and 5 for the table
    n5, n2, n_omega = len(alpha5), len(alpha2), m["s"] + 1 + int(m["day"])
    before5 = [i for i, k in enumerate(ks5) if k < 0]
    after5 = [i for i, k in enumerate(ks5) if k >= 0]
    tests = [("stage 2, before", n2, data2, r2_draws, list(range(len(ks2))), len(ks2), f"{ks2[0]}..{ks2[-1]}"),
             ("stage 5, before", n5, data5, r5_draws, before5, CROSS_LAGS - m["lead"], f"-{CROSS_LAGS}..-1"),
             ("stage 5, after", n5, data5, r5_draws, after5, CROSS_LAGS + 1 - (n_omega + m["r"]), f"0..{CROSS_LAGS}")]
    test_rows = []
    for name, n, data, draw_r, at, df_q, lags in tests:
        q = float(n * (data[at] ** 2).sum())
        q_draws = n * (draw_r[:, at] ** 2).sum(axis=1)
        test_rows.append({"test": name, "lags": lags, "Q": q, "df": df_q, "p_table": float(chi2.sf(q, df_q)),
                          "p_bootstrap": float((1 + (q_draws >= q).sum()) / (draws + 1)), "draws": draws,
                          "failed": failed})
    # the band of each lag, and the links: the lags outside their band that the model does not already have
    band = np.quantile(np.abs(r5_draws), BAND_LEVEL, axis=0)
    band_rows = [{"k": k, "r": float(data5[i]), "band": 2 / np.sqrt(n5), "band_bootstrap": float(band[i])}
                 for i, k in enumerate(ks5)]
    modelled = set(range(m["b"], m["b"] + m["s"] + 1)) | ({stage4.DAY} if m["day"] else set()) | set(extra)
    links = [k for i, k in enumerate(ks5) if abs(data5[i]) > band[i] and k not in modelled]
    # the chosen model with the links added, as stage 4, section 5 (the same columns as its sensitivity.csv, version
    # "links"); the yardstick base_se is now the bootstrap standard error of each coefficient
    se_boot = thetas.std(axis=0, ddof=1)
    response_at = [i for i, p in enumerate(m["names"]) if p.startswith(("omega_", "delta_", "lead_"))]
    links_text = ", ".join(str(k) for k in links) or "none"
    alt = least_squares(stage4.prediction_errors, np.concatenate([theta, np.zeros(len(links))]),
                        args=(x, y, m["b"], m["r"], m["s"], m["noise_lags"], m["day"], (*extra, *links)),
                        method="lm", x_scale="jac")
    n_alt = len(alt.fun)
    cov = float(alt.fun @ alt.fun) / (n_alt - len(alt.x)) * np.linalg.inv(alt.jac.T @ alt.jac)
    link_rows = []
    for j in response_at:                           # the response coefficients: moved how far, in bootstrap se?
        link_rows.append({"parameter": m["names"][j], "estimate": float(alt.x[j]), "se": float(np.sqrt(cov[j, j])),
                          "base_estimate": float(theta[j]), "base_se": float(se_boot[j]),
                          "change_in_se": float(alt.x[j] - theta[j]) / se_boot[j], "hours": n_alt,
                          "links": links_text})
    for i, k in enumerate(links):                   # the links themselves
        j = len(theta) + i
        link_rows.append({"parameter": f"gamma_{f'lead_{-k}' if k < 0 else k}", "estimate": float(alt.x[j]),
                          "se": float(np.sqrt(cov[j, j])), "base_estimate": np.nan, "base_se": np.nan,
                          "change_in_se": np.nan, "hours": n_alt, "links": links_text})
    return {"kind": "cross", "pair": pair["key"], "tests": test_rows, "band": band_rows, "links": link_rows}


TASKS = {"response": response_task, "ftest": ftest_task, "segments": segment_task, "cross": cross_task}
OUTPUTS = ["coefficients", "response", "ftest", "segment_tests", "cross_tests", "cross_band", "links"]   # the tables


def run_task(task: tuple) -> dict:
    """One task in a worker process: (kind, pair, draws[, comparison])."""
    kind, pair, draws, *rest = task
    result = TASKS[kind](pair, draws, *rest)
    print(f"  [bootstrap] {pair['key'][0]} {pair['key'][1]}: {kind}{' ' + rest[0] if rest else ''} done", flush=True)
    return result


def prepare_pairs(df: pd.DataFrame, estimates: pd.DataFrame, filters: pd.DataFrame, step: int = FIRST_STEP) -> list:
    """Section 1 of run: for every zone and spread, the data (as in stages 4 to 6: the same hours, the hour and month
    means taken out; for the segments the means of each segment, as in section 7 of stage 4), the chosen model of
    the step (stage 4, estimates.csv) and the filter of stage 1 for the zone (filter.csv, without its constant)."""
    pairs = []
    for zone in ZONES:
        f = filters[(filters["step"] == step) & (filters["zone"] == zone) & (filters["lag"] > 0)]
        zone_filter = (f["lag"].astype(int).tolist(), f["coefficient"].astype(float).tolist())
        hours = df[df["bidding_zone"] == zone].sort_values("datetime_utc").reset_index(drop=True)
        hours = hours[["datetime_utc", WIND, *SPREADS, *CALENDAR]].copy()
        hours[[WIND, *SPREADS]] = hours[[WIND, *SPREADS]].interpolate(method="linear", limit_area="inside")
        hours = hours.dropna().reset_index(drop=True)
        local = hours["datetime_utc"].dt.tz_convert(LOCAL)
        inside = (local >= pd.Timestamp(YEAR[0], tz=LOCAL)) & (local < pd.Timestamp(YEAR[1], tz=LOCAL))
        hours = hours[inside].reset_index(drop=True)
        raw = {col: hours[col].to_numpy(float).copy() for col in [WIND, *SPREADS]}
        dummies = pd.concat([pd.get_dummies(hours[col].astype(int), prefix=col, drop_first=True, dtype=float)
                             for col in CALENDAR], axis=1)
        regressors = sm.add_constant(dummies.to_numpy())
        for col in [WIND, *SPREADS]:
            hours[col] = np.asarray(sm.OLS(hours[col].to_numpy(float), regressors).fit().resid)
        segment_of, by_segment = stage4.segment_series(hours, raw)
        for spread in SPREADS:
            chosen = estimates[(estimates["step"] == step) & (estimates["zone"] == zone)
                               & (estimates["spread"] == spread)]
            names = chosen["parameter"].tolist()
            b, r, s = int(chosen["b"].iloc[0]), int(chosen["r"].iloc[0]), int(chosen["s"].iloc[0])
            day, lead = bool(chosen["day"].iloc[0]), int(chosen["lead"].iloc[0])
            model = {"b": b, "r": r, "s": s, "day": day, "lead": lead, "names": names,
                     "theta": chosen["estimate"].to_numpy(float),
                     "noise_lags": [int(p.removeprefix("phi_")) for p in names if p.startswith("phi_")],
                     "phi_at": [i for i, p in enumerate(names) if p.startswith("phi_")],
                     "n_response": s + 1 + int(day) + r + lead}
            pairs.append({"key": (zone, spread), "index": len(pairs), "model": model,
                          "x": hours[WIND].to_numpy(float), "y": hours[spread].to_numpy(float),
                          "xs": by_segment[WIND], "ys": by_segment[spread], "segment": segment_of,
                          "filter": zone_filter})
    return pairs


def task_key(task: tuple) -> tuple:
    """What a task's draws depend on: the question (and comparison), the pair, its chosen model and, for question 4, the
    filter. Two steps with the same key get the same numbers (the same data, model and seeds), so they are copied."""
    kind, pair, draws, *rest = task
    m = pair["model"]
    return (kind, *rest, pair["key"], draws, tuple(m["names"]), m["theta"].tobytes(),
            str(pair["filter"]) if kind == "cross" else "")


def tables(step: int, pairs: list, results: list, estimates: pd.DataFrame, responses: pd.DataFrame,
           effects: pd.DataFrame) -> dict:
    """Section 3 of run: the rows of the output tables for one step, from the results of its draws."""
    rows = {kind: [] for kind in OUTPUTS}
    by_key = {pair["key"]: pair for pair in pairs}
    for result in results:
        zone, spread = result["pair"]
        m = by_key[result["pair"]]["model"]
        head = {"step": step, "zone": zone, "spread": spread}
        if result["kind"] == "response":
            se, low, high = band(result["estimates"])
            stage = estimates[(estimates["step"] == step) & (estimates["zone"] == zone)
                              & (estimates["spread"] == spread)].set_index("parameter")
            for i, name in enumerate(m["names"]):
                if not name.startswith(("omega_", "delta_", "lead_")):
                    continue                                    # the constant and the noise are not the response
                scale = 1.0 if name.startswith("delta_") else PER
                se_memory = stage.loc[name, "se_memory"] if pd.notna(stage.loc[name, "se_memory"]) \
                    else stage.loc[name, "se"]
                rows["coefficients"].append({**head, "parameter": name, "estimate": scale * m["theta"][i],
                                             "se": scale * stage.loc[name, "se"], "se_memory": scale * se_memory,
                                             "se_bootstrap": scale * se[i], "ratio": se[i] / se_memory,
                                             "low": scale * low[i], "high": scale * high[i],
                                             "draws": len(result["estimates"]), "failed": result["failed"]})
            h, total = response_of(m["theta"], m)
            se, low, high = band(result["responses"])
            stage6_rows = responses[(responses["step"] == step) & (responses["zone"] == zone)
                                    & (responses["spread"] == spread)].set_index("k")
            ks = list(range(-m["lead"], len(h) - m["lead"]))
            for j, k in enumerate(ks):
                rows["response"].append({**head, "k": str(k), "h": h[j], "se": stage6_rows.loc[k, "se"],
                                         "se_bootstrap": se[j], "low": low[j], "high": high[j]})
            effect = effects[(effects["step"] == step) & (effects["zone"] == zone) & (effects["spread"] == spread)]
            rows["response"].append({**head, "k": "total", "h": total, "se": float(effect["total_se"].iloc[0]),
                                     "se_bootstrap": se[-1], "low": low[-1], "high": high[-1]})
        elif result["kind"] == "ftest":
            rows["ftest"].append({**head, **result["row"]})
        elif result["kind"] == "segments":
            rows["segment_tests"].append({**head, **result["row"]})
        else:
            rows["cross_tests"] += [{**head, **row} for row in result["tests"]]
            rows["cross_band"] += [{**head, **row} for row in result["band"]]
            rows["links"] += [{**head, **row} for row in result["links"]]
    return rows


def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """The bootstrap of every step from FIRST_STEP on, DK1 and DK2. The arguments are those of tf_step_1.run; the chosen
    model is read from tf_step_4 (estimates.csv), the standard errors to compare with from tf_step_4 and tf_step_6."""
    if dataframe:
        from dataframe import building
        df = building.load_dataframe(dataframe, spec)
    estimates = pd.read_csv(plot_dir / "tf_step_4" / "estimates.csv")
    responses = pd.read_csv(plot_dir / "tf_step_6" / "response.csv")
    effects = pd.read_csv(plot_dir / "tf_step_6" / "effects.csv")
    filters = pd.read_csv(plot_dir / "tf_step_1" / "filter.csv")
    os.environ.setdefault("OMP_NUM_THREADS", "1")     # one thread per process: the processes are the parallel part

    rows = {kind: [] for kind in OUTPUTS}
    done_before = {}                                  # task_key -> (result, step): the draws already made
    for step in BOOT_STEPS:
        # -------------------------------------------------------------------
        # 1. DATA AND MODELS (prepare_pairs)
        # -------------------------------------------------------------------
        pairs = prepare_pairs(df, estimates, filters, step)

        # -------------------------------------------------------------------
        # 2. THE DRAWS: every question for every pair, shared by WORKERS processes; a task whose draws an earlier step
        #    already made (the same model: task_key) is copied
        # -------------------------------------------------------------------
        tasks = [(kind, pair, DRAWS) for pair in pairs for kind in ("response", "ftest")]
        tasks += [("segments", pair, SEGMENT_DRAWS, comparison) for pair in pairs for comparison in COMPARISONS]
        if step >= CROSS_FROM:
            tasks += [("cross", pair, DRAWS) for pair in pairs]
        new = [task for task in tasks if task_key(task) not in done_before]
        copied = sorted({done_before[task_key(task)][1] for task in tasks if task_key(task) in done_before})
        print(f"  [bootstrap] step {step}: {len(tasks)} tasks, {len(tasks) - len(new)} copied (the same models as "
              f"step {', '.join(map(str, copied)) or '-'}), {len(new)} on {WORKERS} processes", flush=True)
        if new:
            with ProcessPoolExecutor(max_workers=WORKERS) as pool:
                futures = {pool.submit(run_task, task): task_key(task) for task in new}
                for done in as_completed(futures):
                    done_before[futures[done]] = (done.result(), step)
        results = [done_before[task_key(task)][0] for task in tasks]

        # -------------------------------------------------------------------
        # 3. THE TABLES (tables)
        # -------------------------------------------------------------------
        for kind, part in tables(step, pairs, results, estimates, responses, effects).items():
            rows[kind] += part

    # -----------------------------------------------------------------------
    # 4. SAVING
    # -----------------------------------------------------------------------
    out = plot_dir / "tf_bootstrap"
    out.mkdir(parents=True, exist_ok=True)
    order = ["step", "zone", "spread"]
    pd.DataFrame(rows["coefficients"]).sort_values(order, kind="stable").to_csv(out / "coefficients.csv", index=False)
    pd.DataFrame(rows["response"]).sort_values(order, kind="stable").to_csv(out / "response.csv", index=False)
    pd.DataFrame(rows["ftest"]).sort_values(order).to_csv(out / "ftest.csv", index=False)
    pd.DataFrame(rows["segment_tests"]).sort_values([*order, "comparison"]).to_csv(out / "segment_tests.csv",
                                                                                   index=False)
    for kind in ("cross_tests", "cross_band", "links"):             # question 4, from step CROSS_FROM on
        pd.DataFrame(rows[kind]).sort_values(order, kind="stable").to_csv(out / f"{kind}.csv", index=False)
    for row in rows["cross_tests"]:
        print(f"  [bootstrap] step {row['step']}, {row['zone']} {row['spread']} {row['test']} ({row['lags']}): Q = "
              f"{row['Q']:.1f}, p table {row['p_table']:.3g}, bootstrap {row['p_bootstrap']:.3g}")
    for row in rows["links"]:
        if not pd.isna(row["change_in_se"]):
            print(f"  [bootstrap] step {row['step']}, {row['zone']} {row['spread']}: links {row['links']}; "
                  f"{row['parameter']} moves {row['change_in_se']:+.2f} bootstrap se")
    for row in rows["ftest"]:
        print(f"  [bootstrap] step {row['step']}, {row['zone']} {row['spread']}: F = {row['F']:.1f}, p table "
              f"{row['p_table']:.2g}, bootstrap {row['p_bootstrap']:.3g}")
    for row in rows["segment_tests"]:
        print(f"  [bootstrap] step {row['step']}, {row['zone']} {row['spread']} {row['comparison']}: F = "
              f"{row['F']:.2f}, p table {row['p_table']:.3g}, bootstrap {row['p_bootstrap']:.3g}")
