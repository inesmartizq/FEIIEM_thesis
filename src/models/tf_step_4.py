"""
tf_step_4.py — The new model, stage 4: estimation of the candidates, and the choice of r and s (the "tf_step_4" step of
main.py).

Stages 2 and 3 identified the model piece by piece: the shape of the response (b, s) from the pre-whitened
cross-correlation, and the noise model from the residuals of a preliminary fit. This stage estimates all the parameters
together, for a few candidate shapes, and lets BIC choose (Madsen 2008, sections 8.6.3 and 6.5.3).

The steps of the model (see tf_step_1.py, THE STEPS OF THE MODEL) all run through this file: step 0 with the series
as they are, step 1 after their hour and month means (section 2 below, as in stages 1 to 3). In step 1 the means are
estimated first and then held fixed: the model below is the model of what is left. Estimating them together with the
rest would give almost the same numbers, because the means of a filtered series are the filtered means; doing it
first keeps this stage the same in every step.

THE MODEL (Madsen eq. 8.37, one input)

    spread_t = c + [omega(B) / delta(B)] wind_(t-b) + N_t,        N_t = phi_1 N_(t-l1) + phi_2 N_(t-l2) + ... + eps_t

    c          a constant (EUR/MWh)
    omega(B)   omega_0 + omega_1 B + ... + omega_s B^s: the direct response, in the hour b and the s hours after it
               (EUR/MWh per MW of wind error)
    delta(B)   1 + delta_1 B (r = 1) or 1 (r = 0): with r = 1 the response fades by the factor -delta_1 every hour
               after that; with r = 0 it stops
    b          the delay, from stage 2 (0 when stage 2 saw no response: the market sets the price of the hour itself)
    phi_l      the noise model of stage 3: the same lags, now estimated again together with the rest
    eps_t      the one-hour-ahead prediction error: what the model could not predict from the past and the wind error

THE PREDICTION ERROR METHOD (Madsen 8.6.3)
    For given parameters, the prediction errors eps_t are computed hour by hour:
        1. the response:  u_t = [omega(B)/delta(B)] wind_(t-b), i.e. u_t = omega_0 wind_(t-b) + ... + omega_s
                          wind_(t-b-s) - delta_1 u_(t-1)
        2. the noise:     N_t = spread_t - c - u_t
        3. the errors:    eps_t = N_t - phi_1 N_(t-l1) - phi_2 N_(t-l2) - ...
    The parameters are those that make the sum of squared prediction errors, sum_t eps_t^2, as small as possible
    (non-linear least squares; scipy.optimize.least_squares). The first START hours are only used as the past of the
    later hours, so every candidate is judged on the same hours.

THE CANDIDATES AND THE CHOICE
    r = 0 or 1, and s = 0, 1, 2 or 3: eight candidates per zone and spread, all with the delay b of stage 2 and the
    noise lags of stage 3. They are compared by BIC = N ln(sigma^2) + n ln(N) (Madsen eq. 6.103), with sigma^2 =
    sum eps_t^2 / N and n the number of parameters. The lowest BIC wins.

ONE DAY LATER: LAG 24 (step 4)
    In steps 0 to 3 the prediction errors of ID-BAL in DK2 were still linked to the wind error 24 hours before them
    (stage 5, the test at k = 0 .. 24: p = 0.004, largest 0.04 at k = 24), and the pre-whitened cross-correlation of
    stage 2 had a significant lag at 24 for ID-BAL in DK1. The shapes above cannot hold an effect one day later: they
    stop at b + s, at most 3 hours after b. So from step 4 on every candidate comes twice, as before and with one more
    response coefficient at lag 24:

        omega(B) = omega_0 + omega_1 B + ... + omega_s B^s + omega_24 B^(24 - b)

    omega_24 is how much the spread moves 24 hours after a wind error (b = 0 for every pair here, so it sits at B^24).
    With r = 1 the term one day later fades too, like the rest of the response. Sixteen candidates per zone and spread;
    BIC still chooses, so the shape of step 3 is kept where omega_24 does not earn its parameter. The noise lags of
    stage 3 stay as they are. For every candidate with omega_24 its estimate and standard error are saved, so that
    the page can show what BIC turned down.

DO THE STANDARD ERRORS ALLOW FOR THE MEMORY LEFT? (step 5; Madsen Theorem 9.6, as in stage 2)
    The standard errors below assume white prediction errors. What the noise model leaves, eps_t, still fails the
    whiteness test of stage 5 for some pairs. Whether that matters for the standard error of a response coefficient
    theta_j (omega_0 ... omega_s, delta_1) is the same question stage 2 asked for its band. Near the optimum

        theta_j - true value  =  - sum_t g_t eps_t / sum_t g_t^2

        g_t   the part of column j of the Jacobian (d eps_t / d theta_j: the wind error as it enters the estimate of
              theta_j) that the other columns do not explain: the residual of least squares of column j on the others

    a weighted sum of the errors. If eps_t has memory, the terms of the sum are not independent, and for g and eps
    with no link between them (the open loop) its variance is the usual one times the bracket of Theorem 9.6:

        bracket_j = 1 + 2 sum_(h=1..200) r_gg(h) r_ee(h)

    A bracket of 1: the standard error is right. Above 1: it is too small by the factor sqrt(bracket); below 1 it is a
    little too large, which is on the safe side. The standard error that allows for the memory is se * sqrt(bracket).
    It is computed from step 5 on, for the response coefficients of the chosen model.

THE OPEN LOOP: DOES THE RESPONSE DEPEND ON THE LINKS LEFT OUT? (step 6)
    The model stays an open loop: the spread does not move the wind error. Two failed tests say it leaves something
    out for ID-BAL: the spread moves one hour BEFORE the wind error in both zones (failure 4), and in DK2 the errors are
    still linked to the wind error 6 and 24 hours before them (failure 3). Step 6 does not model these links; it asks
    whether the response depends on them. The chosen model is estimated twice more, by the same prediction error
    method:

        "links"          with three more terms in the response, gamma_k wind_(t-k), for k = -1 (the wind error one
                         hour LATER: what a feedback from the spread to the wind error would show), 6 and 24
        "no_low_prices"  the same model as chosen, with the hours whose day-ahead price is at or below zero, and the
                         hour after each, left out of the sum of squares. Wind farms switch off at such prices
                         (curtailment), the one way the spread can move the wind error (Choosing the model, section 3)

    For each response coefficient (omega, delta) the change from the chosen model is measured in its standard error
    (with the memory left, step 5). The page counts a change below one standard error as "does not change the
    response". This shows whether the response depends on the links, not that the loop is open.

THE WIND ERROR SPLIT IN TWO INPUTS (step 7)
    Step 6 found that the link one hour before the wind error is not curtailment. The most logical source: the market
    trades on newer forecasts than the day-ahead one, so the prices react to wind news before the day-ahead error
    shows it. Step 7 splits the wind error by Energinet's 1-hour-ahead forecast (stage 1):

        X_t = revision_t + rest_t
        revision_t = day-ahead forecast - 1-hour-ahead forecast    what the newer forecast already saw
        rest_t     = 1-hour-ahead forecast - actual                 what stays a surprise until the hour itself

    and estimates the chosen model with the two parts as two inputs, each with the response shape of the chosen model
    (the same b, r, s; its own omega and delta), by the same prediction error method (split_errors):

        "split"        the two inputs; each coefficient compared with the same coefficient of the chosen model
        "split_links"  the two inputs with the links of step 6 added to each (one hour later, 6 and 24 hours before);
                       each coefficient compared with "split"

    If the link is the market seeing the wind news early, it belongs to the revision: the response to the rest should
    not move when the links are added, and the rest should not be linked to the spread before it (stage 5). The same
    shape for both parts is a choice: a full identification of each input (stages 1 to 3 for two inputs) is left for
    stage 2 of the plan.

THE SEGMENTS (step 9; Choosing the model, section 4, option 3)
    The model so far assumes one process for the whole year: one response, one noise model, one variance. The rules
    that form the spreads changed twice inside the year, so the year is split at the changes:
        A  19 March - 1 June 2025              the imbalance price with aFRR, the 15-minute intraday market
        B  2 June - 30 September 2025          + the mFRR deadband of +-25 MW
        C  1 October 2025 - 18 March 2026      + the 15-minute day-ahead market
    Each segment g gets its own daily and monthly pattern (each series minus its means of the hour of the day IN THAT
    SEGMENT and of the month), its own constant c_g, its own noise model phi_g (the noise lags of stage 3, coefficients
    per segment) and its own variance sigma_g^2:

        spread_t = c_g + [omega_g(B)/delta_g(B)] wind_(t-b) + N_t,     phi_g(B) N_t = eps_t,     Var(eps_t) = sigma_g^2

    The shape (b, r, s) is the chosen one. Two passes: first one response per segment without weights, for sigma_g;
    then every fit weighted by 1/sigma_g (weighted least squares, Madsen ch. 3), so that the calm segment C is not
    swamped by the volatile ones. Four fits: one response per segment ("separate"), one for all ("shared"), A = B with C
    apart, and B = C with A apart. Each restricted fit is compared with "separate" by the F-test for a lower order
    (Madsen eq. 6.100):

        F = [(S_restricted - S_separate) / q] / [S_separate / (N - n_separate)],   q = the coefficients removed

    A large F: the response is not the same in the segments compared. The two versions (SEGMENT_VERSIONS): "chosen", as
    above, and "with the link", which also gives each segment the link one hour before the wind error (gamma_g
    wind_(t+1), 5b on the page), to see whether the link changes the verdict. The first START hours of segment A are
    only the past of the later hours, as everywhere in this stage.

ONE HOUR BEFORE: THE LEAD (step 10; step 11 on the page)
    ID-BAL moves one hour before the wind error in both zones (failure 4), and its response depends on it (step 6).
    Steps 6 to 9 found no feedback behind this link (tf_step_1.py, step 10), so from step 10 on every candidate comes
    twice more, as before and with one more term in the response, the wind error one hour LATER:

        spread_t = c + [omega(B)/delta(B)] wind_(t-b) + lead_1 wind_(t+1) + N_t

    lead_1 is how much the spread moves one hour before a wind error (h_-1 of stage 6). It sits outside omega(B)/delta(B),
    as the links of step 6 do (prediction_errors, extra_lags = (-1,)), so it does not fade with delta. Thirty-two
    candidates per zone and spread; BIC still chooses, so a pair keeps the shape of step 9 where the lead does not earn
    its parameter. The noise lags of stage 3 stay as they are. Two readings remain (tf_step_1.py): if the lead is
    timing, this model is the right one; if it were a feedback with a delay, the model without it would be, so the page
    reads the two as a range. From step 10 on, section 5 adds as links every lag k = -24 .. 24 at which the errors of
    the chosen model are still linked to the wind error (outside +-2/sqrt(N), as stage 5 computes it), not the three
    fixed lags of step 6: with the lead in the model the failed tests point to other lags, and a check of the links
    left out must add those. Sections 6 and 7 (the split, the segments) are not run: they belong to steps 7 to 9.

TWO HOURS BEFORE (step 11; step 12 on the page)
    In DK1 the lead of step 10 depended on the link two hours before the wind error: with it added, lead_1 moved by 2.2
    standard errors. So from step 11 on every candidate comes three times: without the lead, with lead_1, and with
    lead_1 and lead_2 (the wind error two hours later, wind_(t+2)), forty-eight candidates per zone and spread. BIC
    chooses as before; the rule of the checks does not change.

THE EFFECT IN A TYPICAL HOUR, AND THE CAPPED SPREADS (step 13; step 14 on the page; section 4b)
    Least squares lets every hour count with the square of its error, so the extreme hours weigh heavily, and the
    response it gives is the effect on the average spread, extreme hours included (Choosing the model, section 11).
    From step 13 on, the chosen model is estimated twice more, and both are reported next to it, not instead of it:

        "huber"   the Huber estimate (Huber 1964; Madsen section 6.3.1): minimise sum_t rho(eps_t), with rho(e) = e^2
                  for |e| <= c s and 2 c s |e| - (c s)^2 beyond, c = 1.345. An hour whose error is larger than c s counts
                  with less weight, the more so the larger it is. s is a robust standard deviation of the errors,
                  1.4826 times their median absolute deviation, which the extreme hours do not inflate; the estimate and
                  s are found together, by turns, until s stops changing. Its standard errors come from the sandwich of
                  an M-estimator, (J'DJ)^-1 (J' Psi^2 J) (J'DJ)^-1, D = 1 where |e| <= c s and 0 beyond, Psi = the
                  error, cut at +-c s. This is the effect in a typical hour: a second answer, not a correction, because
                  the extreme prices are real market outcomes.
        "capped"  the spread capped at its 1st and 99th percentiles before the hour and month means are taken out,
                  then the same model by least squares. A SENSITIVITY ANALYSIS, not a step: it changes the spread that
                  is studied (Choosing the model, section 11, option 4), and only shows how much the extreme hours
                  steer the response.
    For each response coefficient (and H(1)) the change from least squares is measured in the standard error of the
    chosen model with the memory left (step 5), as in section 5.

THE STANDARD ERRORS (Madsen 6.4.3)
    Near the minimum, the covariance of the estimates is sigma^2 (J'J)^-1, with J the Jacobian: how much each
    prediction error changes when each parameter changes a little. The square roots of its diagonal are the standard
    errors. They assume white, normal prediction errors with a constant variance; stage 5 checks the first. In step 1
    the 36 parameters of the means are not counted in N - n: with about 8,300 hours they would change it by less than
    0.5 %.

WHAT THIS FILE DOES (for every step; in every step for DK1 and DK2, DA-ID and ID-BAL)
    1. Data          the wind error and the spreads of the analysis year, as in stages 1 to 3
    2. Means         from step 1 on: the hour and month means taken out of the wind error and of each spread
    3. Candidates    the eight candidates (sixteen from step 4 on, thirty-two from step 10 on), each estimated by the
                     prediction error method
    4. The choice    the lowest BIC; its estimates, standard errors and covariance; from step 5 on the bracket of each
                     response coefficient
    4b. Typical hour from step 13 on: the Huber estimate, and the capped spreads (a sensitivity analysis)
    5. Open loop     from step 6 on: the chosen model with the links added, and without the low-price hours
    6. The split     in steps 7 to 9: the chosen model with the wind error split in two inputs, without and with links
    7. Segments      in step 9: the model with one response per segment against shared ones, the F-tests
    8. Saving        CSV files, read by tf_step_5.py, tf_step_6.py and the web step

OUTPUT (plots/<name>/tf_step_4/; every row starts with its step)
    candidates.csv  per zone, spread and candidate (r, s, day: with omega_24 or not, lead: with lead_1 or not): b, the
                    number of parameters, N, sigma^2, BIC, chosen; for a candidate with omega_24 also its estimate and
                    standard error, and the same for lead_1
    estimates.csv   per zone and spread, the chosen model (b, r, s, day, lead): each parameter, its estimate and standard
                    error (omega_k: the response k hours after b; lead_1: one hour before the wind error); from step 5
                    on, for the response coefficients, the bracket and the standard error that allows for the memory
                    left (se_memory)
    covariance.csv  per zone and spread, the chosen model: the covariance of every pair of parameters
    sensitivity.csv from step 6 on, per zone, spread and version (links / no_low_prices): each response coefficient
                    (estimate, se, the chosen model's estimate and se, the change in standard errors, the hours used)
                    and, for "links", the three links gamma_lead_1, gamma_6 and gamma_24 with their se; from step 7 on
                    also the versions split / split_links, parameters named "<part>:<parameter>" (revision / rest),
                    with sigma^2 of each version
    eps_split.csv   from step 7 on, per zone and spread: the prediction errors of "split", hour by hour (i = 0 is the
                    hour START), for the checks of stage 5
    segments.csv    from step 9 on, per zone, spread, version and segment (A / B / C, and "pooled" for the shared fit):
                    each response coefficient (and with the link, gamma_lead_1) with its standard error, sigma_g and the
                    hours of the segment
    segment_tests.csv  from step 9 on, per zone, spread, version and comparison (A = B = C, A = B, B = C): F, the
                    degrees of freedom, p-value
    typical.csv     from step 13 on, per zone, spread, version (least squares / huber / capped) and response coefficient
                    (and "total", H(1)), per 100 MW: the estimate, its standard error, the change from least squares in
                    standard errors; for huber the robust scale s and the share of hours given less weight, for capped
                    the two caps
"""

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.optimize import least_squares
from scipy.signal import lfilter
from scipy.stats import f as f_distribution
from statsmodels.tsa.stattools import acf

# main.py deletes these folders under plots/<name>/ before the step runs, so no old result is left behind
FOLDERS = ["tf_step_4"]

# ---------------------------------------------------------------------------
# SETTINGS OF STAGE 4
# ---------------------------------------------------------------------------
WIND = "c_wind_total_err"
DA_ID = "x_da_id_spread"
ID_BAL = "x_id_bal_spread"
SPREADS = [DA_ID, ID_BAL]
ZONES = ["DK1", "DK2"]
LOCAL = "Europe/Copenhagen"
YEAR = ("2025-03-19", "2026-03-19")  # the analysis year, as in stages 1 to 3

STEPS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]   # the steps of the model, as in stage 1
MEANS = {step: step >= 1 for step in STEPS}  # per step: are the hour and month means taken out first?
CALENDAR = ["fe_hour", "fe_month_of_sample"]  # the hour and month labels, as in stage 1

R_VALUES = [0, 1]           # the candidates: r = 0 (the response stops) or 1 (it fades) ...
S_VALUES = [0, 1, 2, 3]     # ... and s = 0..3 hours of direct response after the delay b ...
DAY = 24                    # ... and, from step 4 on, maybe one more coefficient 24 hours after the wind error
DAY_TERM = {step: (False, True) if step >= 4 else (False,) for step in STEPS}   # per step: without / with it
# ... and, from step 10 on, maybe the lead: the wind error one hour later, wind_(t+1), and from step 11 on maybe also
# two hours later, wind_(t+2), as extra terms of prediction_errors (k = -1, -2). Per step: the hours of lead offered
LEAD_TERM = {step: (0, 1, 2) if step >= 11 else (0, 1) if step >= 10 else (0,) for step in STEPS}


def lead_lags(hours: int) -> tuple:
    """The extra lags of a lead of the given hours: 0 -> (), 1 -> (-1,), 2 -> (-1, -2): wind_(t+1), wind_(t+2)."""
    return tuple(-k for k in range(1, hours + 1))


SE_BRACKET = {step: step >= 5 for step in STEPS}        # per step: the bracket of the standard errors (step 5 on)
TYPICAL = {step: step >= 13 for step in STEPS}          # step 13 on: section 4b, the Huber estimate and the capped spreads
HUBER_C = 1.345             # the Huber estimate: hours with an error beyond c s count with less weight (Huber 1964)
MAD_TO_SD = 1.4826          # s = 1.4826 x the median absolute deviation: the standard deviation for normal errors
HUBER_ROUNDS = 20           # the estimate and s by turns, at most this many times, until s changes by less than 1e-6
CAPS = (1, 99)              # the capped spreads (a sensitivity analysis): the 1st and 99th percentiles
OPEN_LOOP_CHECK = {step: step >= 6 for step in STEPS}   # step 6 on: section 5
# The analyses of steps 7 to 9 are not repeated in step 10, which changes the model
SPLIT = {step: 7 <= step <= 9 for step in STEPS}        # steps 7 to 9: section 6, the wind error split in two
SEGMENT_CHECK = {step: step == 9 for step in STEPS}     # step 9: section 7, the segments of the analysis year
# The segments (Choosing the model, section 4): name, first local day, first local day after. A starts with the
# imbalance price with aFRR and the 15-minute intraday market, B with the mFRR deadband, C with the 15-minute day-ahead
# market.
SEGMENTS = [("A", "2025-03-19", "2025-06-02"), ("B", "2025-06-02", "2025-10-01"), ("C", "2025-10-01", "2026-03-19")]
# Which segments share one response in each fit: one group number per segment
SEGMENT_FITS = {"separate": [0, 1, 2], "shared": [0, 0, 0], "A = B": [0, 0, 1], "B = C": [0, 1, 1]}
SEGMENT_VERSIONS = {"chosen": (), "with the link": (-1,)}   # the second allows for the link one hour before (5b)
REVISION = "c_wind_total_revision_1h_mw"   # day-ahead forecast - Energinet's 1-hour-ahead forecast (MW), as in stage 1
LINK_LAGS = (-1, 6, 24)     # the links the failed tests point to: the wind error one hour LATER (k = -1, failure 4)
                            # and 6 and 24 hours before (failure 3)
# From step 10 on the links are not these three but every lag k = -24 .. 24 at which the prediction errors of the
# chosen model are linked to the pre-whitened wind error (the cross-correlation of stage 5 outside +-2/sqrt(N)), except
# the lags the model already has: with the lead in the model, the failed tests point to other lags
LINKS_FROM_ERRORS = {step: step >= 10 for step in STEPS}
LINK_RANGE = 24             # ... looked for at k = -24 .. 24, the lags of the two tests of stage 5
PRICE = "da_price"          # the day-ahead price (EUR/MWh) ...
LOW_PRICE = 0.0             # ... at or below which wind farms may switch off: those hours, and the hour after, are
                            # left out of the fit in the version "no_low_prices"
BRACKET_LAGS = 200          # the sum of the bracket runs over h = 1 .. 200, as in stage 2
START = 400                 # the prediction errors are summed from this hour on: the hours before are only the past
                            # (the longest noise lag is 174 hours, and a fading response needs time to settle)


def bracket(g: np.ndarray, e: np.ndarray) -> float:
    """The bracket of Theorem 9.6: 1 + 2 sum_(h=1..200) r_gg(h) r_ee(h), as in stage 2."""
    return float(1 + 2 * (acf(g, nlags=BRACKET_LAGS, fft=True)[1:] * acf(e, nlags=BRACKET_LAGS, fft=True)[1:]).sum())


def error_jacobian(fun, theta: np.ndarray, args: tuple) -> np.ndarray:
    """d eps_t / d theta_j by forward differences (step 13, the sandwich of the Huber estimate: its fit returns a
    Jacobian scaled by the loss, not the Jacobian of the errors)."""
    base = fun(theta, *args)
    out = np.empty((len(base), len(theta)))
    for j in range(len(theta)):
        h = 1e-6 * max(1.0, abs(theta[j]))
        moved = theta.copy()
        moved[j] += h
        out[:, j] = (fun(moved, *args) - base) / h
    return out


def numerator(omega: np.ndarray, b: int, day: bool) -> np.ndarray:
    """The coefficients of omega(B), from B^0 up: omega_0 .. omega_s, and with day=True zeros up to omega_24 at
    B^(24 - b), the hour 24 hours after the wind error."""
    if not day:
        return np.asarray(omega, float)
    full = np.zeros(DAY - b + 1)
    full[:len(omega) - 1] = omega[:-1]     # omega_0 .. omega_s
    full[-1] = omega[-1]                   # omega_24, the last of the omega parameters
    return full


def shifted(x: np.ndarray, k: int) -> np.ndarray:
    """x_(t-k) for every hour t, 0 where it does not exist; k < 0 is a later hour (k = -1: x_(t+1))."""
    out = np.zeros_like(x)
    if k >= 0:
        out[k:] = x[:len(x) - k]
    else:
        out[:k] = x[-k:]
    return out


def prediction_errors(theta: np.ndarray, x: np.ndarray, y: np.ndarray, b: int, r: int, s: int,
                      noise_lags: list, day: bool = False, extra_lags: tuple = (), keep=None, parts: bool = False):
    """eps_t for t = START .. N-1, for the parameters theta = [c, omega_0..omega_s, (omega_24), delta_1..delta_r,
    phi_l1, phi_l2, ..., (gamma_k for k in extra_lags)].
    extra_lags  step 6, the check of the open loop: wind-error terms gamma_k wind_(t-k) added to the response, outside
                omega(B)/delta(B); k = -1 is the wind error one hour later. From step 10 on the lead of the model
                (lead_1) is such a term too, always the first of them
    keep        step 6: a True/False mask over the hours START .. N-1; only the errors of the hours kept are returned,
                so the others are left out of the sum of squares (the hours stay in the series, as the past of the
                later hours)
    parts       the bootstrap (tf_bootstrap.py): instead of the errors, the three parts of every hour 0 .. N-1, the
                model's mean c + u_t, the noise N_t and the errors eps_t"""
    n_omega = s + 1 + int(day)               # omega_0 .. omega_s, and omega_24 if day
    n_extra = len(extra_lags)
    gamma = theta[len(theta) - n_extra:] if n_extra else []   # the extra terms sit at the end of theta
    c = theta[0]
    omega = theta[1:1 + n_omega]
    delta = theta[1 + n_omega:1 + n_omega + r]   # delta_1 (only when r = 1)
    phi = theta[1 + n_omega + r:len(theta) - n_extra]   # the noise coefficients, one per noise lag
    # 1. the response u_t = [omega(B)/delta(B)] wind_(t-b). lfilter(numerator, denominator, series) computes exactly
    #    u_t + delta_1 u_(t-1) = omega_0 w_t + omega_1 w_(t-1) + ... + omega_s w_(t-s) (+ omega_24 w_(t-24+b)), with
    #    w_t = wind_(t-b); then the extra terms gamma_k wind_(t-k), if any
    wind_delayed = np.concatenate([np.zeros(b), x[:len(x) - b]])
    u = lfilter(numerator(omega, b, day), np.concatenate([[1.0], delta]), wind_delayed)
    for g, k in zip(gamma, extra_lags):
        u = u + g * shifted(x, k)
    # 2. the noise N_t = spread_t - c - u_t
    noise = y - c - u
    # 3. the prediction errors eps_t = N_t - phi_1 N_(t-l1) - phi_2 N_(t-l2) - ...
    eps = noise.copy()
    # While searching, least_squares sometimes tries values (e.g. |delta_1| > 1) for which the response grows without
    # end and the numbers overflow. Those trials give a huge sum of squares and are rejected by the search, so the
    # overflow warnings are switched off here.
    with np.errstate(over="ignore", invalid="ignore"):
        for coefficient, lag in zip(phi, noise_lags):
            eps[lag:] -= coefficient * noise[:-lag]
    if parts:                                     # the bootstrap: the mean, N_t and eps_t of every hour
        return c + u, noise, eps
    eps = eps[START:]
    return eps if keep is None else eps[keep]     # step 6: only the hours kept count in the sum of squares


def segment_errors(theta: np.ndarray, x: np.ndarray, y: np.ndarray, segment: np.ndarray, groups: list, b: int,
                   r: int, s: int, day: bool, noise_lags: list, sigma: np.ndarray, extra_lags: tuple = (),
                   lead: int = 0, parts: bool = False):
    """The weighted prediction errors eps_t / sigma_g(t), t = START .. N-1, of the model with segments (step 9):
        spread_t = c_g + [omega_G(B)/delta_G(B)] wind_(t-b) (+ gamma_g wind_(t-k) for k in extra_lags) + N_t,
        N_t = phi_g,1 N_(t-l1) + ... + eps_t,       g = the segment of hour t, G = the response group of g (groups)
    theta = [c_A, c_B, c_C, the response of each group (omega.., delta.., lead_1..), phi of A, phi of B, phi of C,
             (gamma of A, B, C for each extra lag)]. sigma: the standard deviation of eps in each segment, the weights.
    lead   the bootstrap of step 12 (tf_bootstrap.py): the hours of lead of the chosen model, part of the response of
           each group (lead_k wind_(t+k)), shared or not as the rest of the response
    parts  the bootstrap: instead of the weighted errors, the mean c_g + u_t, the noise N_t and the (unweighted) errors
           eps_t of every hour 0 .. N-1"""
    n_seg, n_groups = len(SEGMENTS), max(groups) + 1
    n_omega = s + 1 + int(day)
    n_response = n_omega + r + lead
    n_noise = len(noise_lags)
    c = theta[:n_seg]
    responses = theta[n_seg:n_seg + n_groups * n_response].reshape(n_groups, n_response)
    at = n_seg + n_groups * n_response
    phi = theta[at:at + n_seg * n_noise].reshape(n_seg, n_noise)
    gamma = theta[at + n_seg * n_noise:].reshape(n_seg, len(extra_lags)) if extra_lags else None
    delayed = np.concatenate([np.zeros(b), x[:len(x) - b]])
    u = np.zeros_like(y)
    for g in range(n_seg):   # the response of each hour, with the coefficients of its segment's group
        block = responses[groups[g]]
        u_g = lfilter(numerator(block[:n_omega], b, day), np.concatenate([[1.0], block[n_omega:n_omega + r]]),
                      delayed)
        for k in range(1, lead + 1):   # the lead of the response, k hours before the wind error
            u_g = u_g + block[n_omega + r + k - 1] * shifted(x, -k)
        u = np.where(segment == g, u_g, u)
    for j, k in enumerate(extra_lags):
        u = u + gamma[segment, j] * shifted(x, k)
    noise = y - c[segment] - u
    eps = noise.copy()
    with np.errstate(over="ignore", invalid="ignore"):
        for j, lag in enumerate(noise_lags):
            eps[lag:] -= phi[segment[lag:], j] * noise[:-lag]
    if parts:                # the bootstrap: the mean, N_t and the unweighted eps_t of every hour
        return c[segment] + u, noise, eps
    return (eps / sigma[segment])[START:]


def segment_series(hours: pd.DataFrame, raw: dict) -> tuple:
    """Step 9 (and the bootstrap of step 12): the segment of each hour (0 = A, 1 = B, 2 = C, by its local date), and
    each series of raw minus the means of its segment: least squares on a constant, one dummy per hour of the day IN
    EACH SEGMENT, and the month dummies, so that every segment has its own daily pattern (Choosing the model, section 4).
    Returns (segment_of, {column: the series minus its segment means})."""
    local_time = hours["datetime_utc"].dt.tz_convert(LOCAL)
    segment_of = np.zeros(len(hours), int)
    for g, (_, first_day, _) in enumerate(SEGMENTS):
        segment_of[(local_time >= pd.Timestamp(first_day, tz=LOCAL)).to_numpy()] = g
    # One column per hour of the day in each segment, without 00:00 of each segment: the 23 others give the segment's
    # own daily pattern, relative to its own 00:00, and the level comes from the month dummies. With 00:00 kept, the 24
    # hour columns of a segment would add up to "this hour is in the segment", the same as the month columns of that
    # segment added up, and the columns would repeat each other. (The one cost: 1 June, the only day of A in June,
    # shares June's level with B.)
    segment_hour = pd.Series(segment_of * 24 + hours["fe_hour"].astype(int).to_numpy())
    hour_in_segment = pd.get_dummies(segment_hour, prefix="seg_hour", dtype=float).drop(
        columns=[f"seg_hour_{g * 24}" for g in range(len(SEGMENTS))])
    months = pd.get_dummies(hours["fe_month_of_sample"].astype(int).reset_index(drop=True), prefix="month",
                            drop_first=True, dtype=float)
    segment_regressors = sm.add_constant(pd.concat([hour_in_segment, months], axis=1).to_numpy())
    if np.linalg.matrix_rank(segment_regressors) < segment_regressors.shape[1]:
        raise ValueError("the segment means have columns that repeat each other")
    return segment_of, {col: np.asarray(sm.OLS(series, segment_regressors).fit().resid) for col, series in raw.items()}


def split_errors(theta: np.ndarray, parts: list, y: np.ndarray, b: int, r: int, s: int, noise_lags: list,
                 day: bool = False, extra_lags: tuple = ()) -> np.ndarray:
    """eps_t for t = START .. N-1 of the model with the wind error split in two inputs (step 7), each with the response
    shape of the chosen model:
        spread_t = c + [omega_R(B)/delta_R(B)] revision_(t-b) + [omega_S(B)/delta_S(B)] rest_(t-b) + N_t
    theta = [c, the response of the revision (omega.., delta..), the response of the rest, phi_l1, phi_l2, ...,
             (gamma_k of the revision for k in extra_lags), (gamma_k of the rest)]"""
    n_omega = s + 1 + int(day)
    n_response = n_omega + r
    n_extra = len(extra_lags) * len(parts)
    c = theta[0]
    u = np.zeros_like(y)
    for i, part in enumerate(parts):
        block = theta[1 + i * n_response:1 + (i + 1) * n_response]
        delayed = np.concatenate([np.zeros(b), part[:len(part) - b]])
        u = u + lfilter(numerator(block[:n_omega], b, day), np.concatenate([[1.0], block[n_omega:]]), delayed)
    phi = theta[1 + len(parts) * n_response:len(theta) - n_extra]
    gamma = theta[len(theta) - n_extra:] if n_extra else []
    for i, part in enumerate(parts):
        for j, k in enumerate(extra_lags):
            u = u + gamma[i * len(extra_lags) + j] * shifted(part, k)
    noise = y - c - u
    eps = noise.copy()
    with np.errstate(over="ignore", invalid="ignore"):
        for coefficient, lag in zip(phi, noise_lags):
            eps[lag:] -= coefficient * noise[:-lag]
    return eps[START:]


def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """Stage 4 for every step, DK1 and DK2. The arguments are those of tf_step_1.run; b is read from tf_step_2, the
    noise from tf_step_3."""
    if dataframe:
        from dataframe import building
        df = building.load_dataframe(dataframe, spec)
        if any(SPLIT.values()):   # step 7: the revision, read on its own as in stage 1
            split = building.load_dataframe(dataframe, building.make_spec([REVISION], []))
            df = df.merge(split[["datetime_utc", "bidding_zone", REVISION]], on=["datetime_utc", "bidding_zone"],
                          how="left")
    shapes = pd.read_csv(plot_dir / "tf_step_2" / "shape.csv")
    noise_models = pd.read_csv(plot_dir / "tf_step_3" / "noise.csv")
    filters = pd.read_csv(plot_dir / "tf_step_1" / "filter.csv")   # step 10 on: alpha_t, for the links (section 5)

    candidate_rows = []
    estimate_rows = []
    covariance_rows = []
    sensitivity_rows = []
    eps_split_rows = []   # step 7 on: the prediction errors of the model with the wind error split in two
    segment_rows, segment_test_rows = [], []   # step 9 on: the segments
    typical_rows = []     # step 13 on: the Huber estimate and the capped spreads (section 4b)

    for step in STEPS:
        for zone in ZONES:

            # ---------------------------------------------------------------
            # 1. DATA (as in stages 1 to 3)
            # ---------------------------------------------------------------
            hours = df[df["bidding_zone"] == zone].sort_values("datetime_utc").reset_index(drop=True)
            hours = hours[["datetime_utc", WIND, *SPREADS, *CALENDAR]].copy()
            hours[[WIND, *SPREADS]] = hours[[WIND, *SPREADS]].interpolate(method="linear", limit_area="inside")
            hours = hours.dropna().reset_index(drop=True)
            local = hours["datetime_utc"].dt.tz_convert(LOCAL)
            inside = (local >= pd.Timestamp(YEAR[0], tz=LOCAL)) & (local < pd.Timestamp(YEAR[1], tz=LOCAL))
            hours = hours[inside].reset_index(drop=True)
            # The day-ahead price of each hour, for the check of the open loop (step 6 on). Looked up hour by hour, so
            # a missing price does not take an hour out of the series (it then counts as not low).
            da_price = (df[df["bidding_zone"] == zone].set_index("datetime_utc")[PRICE]
                        .reindex(hours["datetime_utc"]).to_numpy(float))

            # ---------------------------------------------------------------
            # 2. THE HOUR AND MONTH MEANS (from step 1 on; as in stages 2 and 3)
            # ---------------------------------------------------------------
            # Each series minus its hour and month means: the residuals of least squares on a constant and the 35
            # dummies.
            # Step 9 on: the series as they are, kept for the segments (section 7), which take out means of their own
            raw = {col: hours[col].to_numpy(float).copy() for col in [WIND, *SPREADS]}
            if MEANS[step]:
                dummies = pd.concat([pd.get_dummies(hours[col].astype(int), prefix=col, drop_first=True, dtype=float)
                                     for col in CALENDAR], axis=1)
                regressors = sm.add_constant(dummies.to_numpy())
                calendar_regressors = regressors   # kept for section 4b (the name regressors is reused in section 3)
                for col in [WIND, *SPREADS]:
                    hours[col] = np.asarray(sm.OLS(hours[col].to_numpy(float), regressors).fit().resid)
            x = hours[WIND].to_numpy(float)
            # Step 9 on: the segment of each hour (0 = A, 1 = B, 2 = C), and each series minus the means of its segment
            # (segment_series above)
            if SEGMENT_CHECK[step]:
                segment_of, by_segment = segment_series(hours, raw)
            # Step 7 on: the two parts of the wind error, as in stage 1 (the revision's gaps filled on the straight line,
            # the same hour and month means taken out), so that revision + rest = X_t hour by hour
            if SPLIT[step]:
                revision = (df[df["bidding_zone"] == zone].set_index("datetime_utc")[REVISION]
                            .reindex(hours["datetime_utc"]).interpolate(method="linear", limit_area="inside")
                            .to_numpy(float))
                if MEANS[step]:
                    revision = np.asarray(sm.OLS(revision, regressors).fit().resid)
                parts = [revision, x - revision]
                PART_NAMES = ["revision", "rest"]

            for spread in SPREADS:
                y = hours[spread].to_numpy(float)
                shape = shapes[(shapes["step"] == step) & (shapes["zone"] == zone)
                               & (shapes["spread"] == spread)].iloc[0]
                b = 0 if pd.isna(shape["b"]) else int(shape["b"])       # the delay of stage 2 (0 if none was read)
                noise = noise_models[(noise_models["step"] == step) & (noise_models["zone"] == zone)
                                     & (noise_models["spread"] == spread)]
                noise_lags = noise.loc[noise["lag"] > 0, "lag"].astype(int).tolist()   # the lags of stage 3
                noise_start = noise.loc[noise["lag"] > 0, "coefficient"].to_numpy(float)

                # -----------------------------------------------------------
                # 3. CANDIDATES: each estimated by the prediction error method
                # -----------------------------------------------------------
                fits = []
                for lead in LEAD_TERM[step]:
                    model_extra = lead_lags(lead)   # the lead, extra terms at the end of theta (step 10 on)
                    for day in DAY_TERM[step]:
                        for r in R_VALUES:
                            for s in S_VALUES:
                                # Starting values: omega from least squares of the spread on the wind error at the lags
                                # b .. b+s (and 24 with the day term, and one hour later with the lead), delta_1 = 0 (no
                                # fading), and the noise coefficients of stage 3.
                                response_lags = list(range(b, b + s + 1)) + ([DAY] if day else [])
                                first = max(response_lags)
                                regressors = np.column_stack([np.ones(len(y) - first)]
                                                             + [shifted(x, k)[first:]
                                                                for k in [*response_lags, *model_extra]])
                                start_values, *_ = np.linalg.lstsq(regressors, y[first:], rcond=None)
                                n_start = 1 + len(response_lags)        # c and omega; the lead's start value is last
                                theta0 = np.concatenate([start_values[:n_start], np.zeros(r), noise_start,
                                                         start_values[n_start:]])
                                # least_squares minimises sum eps_t^2 over theta. x_scale="jac": the parameters have
                                # very different sizes (c in EUR/MWh, omega per MW), so each is scaled by how much it
                                # moves the errors.
                                fit = least_squares(prediction_errors, theta0,
                                                    args=(x, y, b, r, s, noise_lags, day, model_extra),
                                                    method="lm", x_scale="jac")
                                eps = fit.fun                                   # the prediction errors at the optimum
                                n_hours, n_params = len(eps), len(theta0)      # N and n
                                sigma2 = float(eps @ eps / n_hours)            # sigma^2 = sum eps_t^2 / N
                                fits.append({"r": r, "s": s, "day": day, "lead": lead, "fit": fit, "hours": n_hours,
                                             "n_params": n_params, "sigma2": sigma2,
                                             "bic": n_hours * np.log(sigma2) + n_params * np.log(n_hours)})

                # -----------------------------------------------------------
                # 4. THE CHOICE: the lowest BIC, with its standard errors
                # -----------------------------------------------------------
                best = min(fits, key=lambda f: f["bic"])
                print(f"  [step {step}, {zone}] {spread}: b = {b}, chosen r = {best['r']}, s = {best['s']}, "
                      f"day = {best['day']}, lead = {best['lead']}")
                for f in fits:
                    row = {"step": step, "zone": zone, "spread": spread, "b": b, "r": f["r"], "s": f["s"],
                           "day": int(f["day"]), "lead": int(f["lead"]), "n_params": f["n_params"], "hours": f["hours"],
                           "sigma2": f["sigma2"], "bic": f["bic"], "converged": bool(f["fit"].success),
                           "chosen": f is best, "omega_day": np.nan, "omega_day_se": np.nan,
                           "lead_estimate": np.nan, "lead_se": np.nan, "lead_2_estimate": np.nan, "lead_2_se": np.nan}
                    if f["day"] or f["lead"]:
                        # their standard errors from sigma^2 (J'J)^-1, as for the chosen model below
                        jac = f["fit"].jac
                        cov = float(f["fit"].fun @ f["fit"].fun) / (f["hours"] - f["n_params"]) \
                            * np.linalg.inv(jac.T @ jac)
                        if f["day"]:                # omega_24 sits right after omega_0 .. omega_s
                            j = 1 + f["s"] + 1
                            row["omega_day"], row["omega_day_se"] = float(f["fit"].x[j]), float(np.sqrt(cov[j, j]))
                        if f["lead"]:               # lead_1 (.. lead_2) are the last parameters
                            j = len(f["fit"].x) - f["lead"]
                            row["lead_estimate"], row["lead_se"] = float(f["fit"].x[j]), float(np.sqrt(cov[j, j]))
                        if f["lead"] == 2:          # step 11 on: lead_2, two hours before the wind error
                            j = len(f["fit"].x) - 1
                            row["lead_2_estimate"], row["lead_2_se"] = float(f["fit"].x[j]), float(np.sqrt(cov[j, j]))
                    candidate_rows.append(row)

                # The covariance sigma^2 (J'J)^-1 (Madsen 6.4.3), with sigma^2 = sum eps_t^2 / (N - n): the variance
                # of the prediction errors, corrected for the parameters estimated.
                fit = best["fit"]
                jacobian = fit.jac                                       # N x n: d eps_t / d theta_j
                sigma2 = float(fit.fun @ fit.fun) / (best["hours"] - best["n_params"])
                covariance = sigma2 * np.linalg.inv(jacobian.T @ jacobian)
                # omega_k: the response k hours after b; with the day term omega_(24 - b), 24 hours after the wind error;
                # with the lead (step 10 on) lead_1, one hour before the wind error, the last parameter
                names = (["c"] + [f"omega_{k}" for k in range(best["s"] + 1)]
                         + ([f"omega_{DAY - b}"] if best["day"] else [])
                         + [f"delta_{k}" for k in range(1, best["r"] + 1)] + [f"phi_{lag}" for lag in noise_lags]
                         + [f"lead_{k}" for k in range(1, best["lead"] + 1)])   # lead_1, lead_2: 1, 2 hours before
                model_extra = list(lead_lags(best["lead"]))         # the extra terms of the chosen model
                # From step 5 on: the bracket of each response coefficient (omega_0 .. omega_s, omega_24, delta_1, the
                # columns 1 .. n_response of theta, and lead_1, the last column). g_t is the part of its Jacobian
                # column that the other columns do not explain (least squares of the column on all the others, the
                # residual), and the bracket is 1 + 2 sum r_gg(h) r_ee(h) with the prediction errors eps_t (see the
                # docstring).
                n_response = best["s"] + 1 + int(best["day"]) + best["r"]
                response_at = list(range(1, 1 + n_response)) + list(range(len(names) - best["lead"], len(names)))
                brackets = {}
                if SE_BRACKET[step]:
                    for j in response_at:
                        others = np.delete(jacobian, j, axis=1)
                        own = jacobian[:, j] - others @ np.linalg.lstsq(others, jacobian[:, j], rcond=None)[0]
                        brackets[j] = bracket(own, fit.fun)
                for i, name in enumerate(names):
                    se = float(np.sqrt(covariance[i, i]))
                    estimate_rows.append({"step": step, "zone": zone, "spread": spread, "b": b, "r": best["r"],
                                          "s": best["s"], "day": int(best["day"]), "lead": int(best["lead"]),
                                          "parameter": name,
                                          "estimate": float(fit.x[i]), "se": se,
                                          "bracket": brackets.get(i, np.nan),
                                          "se_memory": se * np.sqrt(brackets[i]) if i in brackets else np.nan})
                    for j, other in enumerate(names):
                        covariance_rows.append({"step": step, "zone": zone, "spread": spread, "row": name,
                                                "column": other, "covariance": float(covariance[i, j])})
                if brackets:
                    print("      standard-error brackets: " + ", ".join(f"{names[j]} {v:.3f}" for j, v in brackets.items()))

                # -----------------------------------------------------------
                # 4b. THE TYPICAL HOUR AND THE CAPPED SPREAD (step 13 on; see the docstring)
                # -----------------------------------------------------------
                if TYPICAL[step]:
                    model_args = (b, best["r"], best["s"], noise_lags, best["day"], tuple(model_extra))
                    omega_at = [i for i, p in enumerate(names) if p.startswith("omega_")]
                    delta_at = [i for i, p in enumerate(names) if p.startswith("delta_")]
                    lead_at = [i for i, p in enumerate(names) if p.startswith("lead_")]

                    def total_of(t: np.ndarray) -> float:     # H(1) per 100 MW, as in stage 6 (with the lead)
                        return 100 * (t[omega_at].sum() / (1 + t[delta_at].sum()) + t[lead_at].sum())

                    def total_se(t: np.ndarray, cov: np.ndarray) -> float:   # its standard error, the delta method
                        grad = np.array([(total_of(t + d) - total_of(t - d)) / 2e-6 for d in np.eye(len(t)) * 1e-6])
                        return float(np.sqrt(grad @ cov @ grad))

                    # the yardstick: the standard error of the chosen model with the memory left (step 5), as section 5
                    yardstick = {j: float(np.sqrt(covariance[j, j] * brackets.get(j, 1.0))) for j in response_at}
                    yardstick_total = total_se(fit.x, covariance)
                    # The Huber estimate: least_squares with the loss "huber" minimises the rho of the docstring with
                    # its corner at f_scale = c s. s from the errors of least squares first, then from the errors of
                    # the Huber estimate, by turns until it stops changing.
                    scale = MAD_TO_SD * float(np.median(np.abs(fit.fun - np.median(fit.fun))))
                    theta_h = fit.x
                    for _ in range(HUBER_ROUNDS):
                        huber = least_squares(prediction_errors, theta_h, args=(x, y, *model_args), method="trf",
                                              loss="huber", f_scale=HUBER_C * scale, x_scale="jac")
                        theta_h = huber.x
                        e_h = prediction_errors(theta_h, x, y, *model_args)
                        new_scale = MAD_TO_SD * float(np.median(np.abs(e_h - np.median(e_h))))
                        settled = abs(new_scale - scale) < 1e-6 * scale
                        scale = new_scale
                        if settled:
                            break
                    # its standard errors: the sandwich of an M-estimator (see the docstring)
                    J = error_jacobian(prediction_errors, theta_h, (x, y, *model_args))
                    inside = np.abs(e_h) <= HUBER_C * scale
                    psi = np.clip(e_h, -HUBER_C * scale, HUBER_C * scale)
                    bread = np.linalg.inv(J[inside].T @ J[inside])
                    cov_h = bread @ ((J * psi[:, None]).T @ (J * psi[:, None])) @ bread
                    # The capped spread (a sensitivity analysis): capped at its percentiles as it is, then the hour
                    # and month means taken out as in section 2, and the same model by least squares
                    cap_low, cap_high = np.percentile(raw[spread], CAPS)
                    y_cap = np.clip(raw[spread], cap_low, cap_high)
                    if MEANS[step]:
                        y_cap = np.asarray(sm.OLS(y_cap, calendar_regressors).fit().resid)
                    capped = least_squares(prediction_errors, fit.x, args=(x, y_cap, *model_args), method="lm",
                                           x_scale="jac")
                    cov_c = float(capped.fun @ capped.fun) / (len(capped.fun) - len(capped.x)) \
                        * np.linalg.inv(capped.jac.T @ capped.jac)
                    for version, theta_v, cov_v, info in [
                            ("least squares", fit.x, covariance, {}),
                            ("huber", theta_h, cov_h, {"scale": scale, "downweighted": float((~inside).mean())}),
                            ("capped", capped.x, cov_c, {"cap_low": float(cap_low), "cap_high": float(cap_high)})]:
                        for j in response_at:
                            per = 1.0 if names[j].startswith("delta_") else 100.0
                            typical_rows.append({"step": step, "zone": zone, "spread": spread, "version": version,
                                                 "parameter": names[j], "estimate": per * float(theta_v[j]),
                                                 "se": per * float(np.sqrt(cov_v[j, j])),
                                                 "change_in_se": float(theta_v[j] - fit.x[j]) / yardstick[j], **info})
                        typical_rows.append({"step": step, "zone": zone, "spread": spread, "version": version,
                                             "parameter": "total", "estimate": total_of(theta_v),
                                             "se": total_se(theta_v, cov_v),
                                             "change_in_se": (total_of(theta_v) - total_of(fit.x)) / yardstick_total,
                                             **info})
                    print(f"      typical hour: omega_0 x100 least squares {100 * fit.x[1]:+.2f}, Huber "
                          f"{100 * theta_h[1]:+.2f} ({100 * float((~inside).mean()):.1f} % of hours with less weight), "
                          f"capped {100 * capped.x[1]:+.2f}")

                # -----------------------------------------------------------
                # 5. THE OPEN LOOP: DOES THE RESPONSE DEPEND ON THE LINKS LEFT OUT? (step 6 on; see the docstring)
                # -----------------------------------------------------------
                if not OPEN_LOOP_CHECK[step]:
                    continue
                # The yardstick: the standard error of each response coefficient of the chosen model, with the memory
                # left in eps_t (se_memory of step 5; the plain one where there is none)
                base_se = {j: float(np.sqrt(covariance[j, j])) * np.sqrt(brackets.get(j, 1.0)) for j in response_at}
                # The hours left out of the fit in the second version: a day-ahead price at or below zero in the hour or
                # the hour before, the hours in which wind farms may switch off (Choosing the model, section 3)
                low = da_price <= LOW_PRICE
                low = low | np.concatenate([[False], low[:-1]])
                keep = ~low[START:]
                links = LINK_LAGS
                if LINKS_FROM_ERRORS[step]:
                    # Step 10 on: the lags at which the errors of the chosen model are linked to the wind error, as
                    # stage 5 computes it: alpha_t, the wind error through the filter of stage 1 (without its constant),
                    # and r(k) = corr(alpha_t, eps_(t+k)); k < 0: the error before the wind error. A link at lag k is
                    # the term gamma_k wind_(t-k), as for LINK_LAGS.
                    f = filters[(filters["step"] == step) & (filters["zone"] == zone) & (filters["lag"] > 0)]
                    alpha = x.copy()
                    for lag, a in zip(f["lag"].astype(int), f["coefficient"]):
                        alpha[lag:] -= a * x[:-lag]
                    da, de = alpha[START:] - alpha[START:].mean(), fit.fun - fit.fun.mean()
                    n_e = len(de)
                    r_ea = {k: ((da[:n_e - k] * de[k:]).sum() if k >= 0 else (da[-k:] * de[:n_e + k]).sum())
                            / n_e / (da.std() * de.std()) for k in range(-LINK_RANGE, LINK_RANGE + 1)}
                    links = tuple(k for k in r_ea if abs(r_ea[k]) > 2 / np.sqrt(n_e))
                    print(f"      links outside the band: {', '.join(str(k) for k in links) or 'none'}")
                versions = {
                    "links": {"extra": links, "keep": None},            # B: with the links the failed tests point to
                    "no_low_prices": {"extra": (), "keep": keep},       # C: without the hours that may be curtailed
                }
                for version, setting in versions.items():
                    # a link the chosen model already has (a lag of omega(B), or from step 10 on the lead) is not added
                    # twice; the model's own lead stays the first extra term, the links added come after it
                    extra = [k for k in setting["extra"]
                             if not (b <= k <= b + best["s"]) and not (best["day"] and k == DAY)
                             and k not in model_extra]
                    theta_start = np.concatenate([fit.x, np.zeros(len(extra))])   # from the chosen model, links at 0
                    alt = least_squares(prediction_errors, theta_start,
                                        args=(x, y, b, best["r"], best["s"], noise_lags, best["day"],
                                              tuple(model_extra + extra), setting["keep"]), method="lm", x_scale="jac")
                    n_alt, k_alt = len(alt.fun), len(theta_start)
                    cov_alt = float(alt.fun @ alt.fun) / (n_alt - k_alt) * np.linalg.inv(alt.jac.T @ alt.jac)
                    for j in response_at:                              # the response coefficients: moved how far?
                        change = float(alt.x[j] - fit.x[j])
                        sensitivity_rows.append({
                            "step": step, "zone": zone, "spread": spread, "version": version, "parameter": names[j],
                            "estimate": float(alt.x[j]), "se": float(np.sqrt(cov_alt[j, j])),
                            "base_estimate": float(fit.x[j]), "base_se": base_se[j],
                            "change_in_se": change / base_se[j], "hours": n_alt})
                    for i, k in enumerate(extra):                       # the links themselves
                        j = len(fit.x) + i
                        sensitivity_rows.append({
                            "step": step, "zone": zone, "spread": spread, "version": version,
                            "parameter": f"gamma_{f'lead_{-k}' if k < 0 else k}",   # gamma_lead_2: 2 hours later
                            "estimate": float(alt.x[j]), "se": float(np.sqrt(cov_alt[j, j])),
                            "base_estimate": np.nan, "base_se": np.nan, "change_in_se": np.nan, "hours": n_alt})
                    worst = max(abs(row["change_in_se"]) for row in sensitivity_rows[-(len(response_at) + len(extra)):]
                                if not np.isnan(row["change_in_se"]))
                    print(f"      open loop, {version}: largest change of a response coefficient {worst:.2f} se "
                          f"({n_alt} hours)")

                # -----------------------------------------------------------
                # 6. THE WIND ERROR SPLIT IN TWO INPUTS (step 7 on; see the docstring)
                # -----------------------------------------------------------
                if not SPLIT[step]:
                    continue
                response = fit.x[1:1 + n_response]       # the chosen response (omega.., delta..): the start for both
                phi_start = fit.x[1 + n_response:]
                extra = [k for k in LINK_LAGS if not (b <= k <= b + best["s"]) and not (best["day"] and k == DAY)]
                split_fits = {}
                for version, extra_lags in {"split": (), "split_links": tuple(extra)}.items():
                    theta_start = np.concatenate([[fit.x[0]], response, response, phi_start,
                                                  np.zeros(len(PART_NAMES) * len(extra_lags))])
                    alt = least_squares(split_errors, theta_start,
                                        args=(parts, y, b, best["r"], best["s"], noise_lags, best["day"], extra_lags),
                                        method="lm", x_scale="jac")
                    n_alt, k_alt = len(alt.fun), len(theta_start)
                    cov_alt = float(alt.fun @ alt.fun) / (n_alt - k_alt) * np.linalg.inv(alt.jac.T @ alt.jac)
                    split_fits[version] = (alt, cov_alt, extra_lags)
                for version, (alt, cov_alt, extra_lags) in split_fits.items():
                    # the base each coefficient is compared with: for "split" the same coefficient of the chosen model
                    # with one input; for "split_links" the same coefficient of "split"
                    for i, part in enumerate(PART_NAMES):
                        for j in range(n_response):
                            at = 1 + i * n_response + j
                            base_at = 1 + j if version == "split" else at
                            base_sd = (base_se[1 + j] if version == "split"
                                       else float(np.sqrt(split_fits["split"][1][at, at])))
                            base_value = (float(split_fits["split"][0].x[at]) if version == "split_links"
                                          else float(fit.x[base_at]))
                            sensitivity_rows.append({
                                "step": step, "zone": zone, "spread": spread, "version": version,
                                "parameter": f"{part}:{names[1 + j]}", "estimate": float(alt.x[at]),
                                "se": float(np.sqrt(cov_alt[at, at])), "base_estimate": base_value,
                                "base_se": base_sd, "change_in_se": (float(alt.x[at]) - base_value) / base_sd,
                                "hours": len(alt.fun), "sigma2": float(alt.fun @ alt.fun / len(alt.fun))})
                        for j, k in enumerate(extra_lags):           # the links of each part
                            at = len(alt.x) - len(PART_NAMES) * len(extra_lags) + i * len(extra_lags) + j
                            sensitivity_rows.append({
                                "step": step, "zone": zone, "spread": spread, "version": version,
                                "parameter": f"{part}:gamma_{'lead_1' if k < 0 else k}", "estimate": float(alt.x[at]),
                                "se": float(np.sqrt(cov_alt[at, at])), "base_estimate": np.nan, "base_se": np.nan,
                                "change_in_se": np.nan, "hours": len(alt.fun),
                                "sigma2": float(alt.fun @ alt.fun / len(alt.fun))})
                # the prediction errors of "split", for the checks of stage 5
                split_alt = split_fits["split"][0]
                eps_split_rows.extend({"step": step, "zone": zone, "spread": spread, "i": i, "eps": float(e)}
                                      for i, e in enumerate(split_alt.fun))
                moved = [abs(row["change_in_se"]) for row in sensitivity_rows
                         if row["step"] == step and row["zone"] == zone and row["spread"] == spread
                         and row["version"] == "split_links" and row["parameter"].startswith("rest:")
                         and not np.isnan(row["change_in_se"])]
                print(f"      split: sigma^2 {float(fit.fun @ fit.fun / len(fit.fun)):.1f} with one input, "
                      f"{float(split_alt.fun @ split_alt.fun / len(split_alt.fun)):.1f} with two; the rest moves at most "
                      f"{max(moved):.2f} se when the links are added")

                # -----------------------------------------------------------
                # 7. THE SEGMENTS (step 9 on; see the docstring)
                # -----------------------------------------------------------
                if not SEGMENT_CHECK[step]:
                    continue
                xs, ys = by_segment[WIND], by_segment[spread]       # minus the means of their own segment
                n_seg = len(SEGMENTS)
                segment_kept = segment_of[START:]                   # the segment of each error eps_t
                response_start = fit.x[1:1 + n_response]            # the chosen model's response: the start of all
                phi_start = fit.x[1 + n_response:]
                for version, extra_lags in SEGMENT_VERSIONS.items():
                    extra = tuple(k for k in extra_lags if not (b <= k <= b + best["s"]))

                    def start(groups: list) -> np.ndarray:
                        return np.concatenate([np.full(n_seg, fit.x[0]), np.tile(response_start, max(groups) + 1),
                                               np.tile(phi_start, n_seg), np.zeros(n_seg * len(extra))])

                    def estimate(groups: list, sigma: np.ndarray):
                        return least_squares(segment_errors, start(groups), method="lm", x_scale="jac",
                                             args=(xs, ys, segment_of, groups, b, best["r"], best["s"], best["day"],
                                                   noise_lags, sigma, extra))

                    # Pass 1: one response per segment, without weights: the standard deviation of eps in each
                    # segment, sigma_g. Pass 2: every fit weighted by 1/sigma_g (weighted least squares, Madsen ch. 3),
                    # so that each hour counts the same whichever segment it is in.
                    unweighted = estimate(SEGMENT_FITS["separate"], np.ones(n_seg))
                    sigma = np.array([unweighted.fun[segment_kept == g].std() for g in range(n_seg)])
                    seg_fits = {name: estimate(groups, sigma) for name, groups in SEGMENT_FITS.items()}
                    separate = seg_fits["separate"]
                    n_obs, n_separate = len(separate.fun), len(separate.x)
                    s_separate = float(separate.fun @ separate.fun)
                    # The F-tests (Madsen eq. 6.100): a shared response is the separate model with restrictions
                    for name in ["shared", "A = B", "B = C"]:
                        s_restricted = float(seg_fits[name].fun @ seg_fits[name].fun)
                        q = n_separate - len(seg_fits[name].x)
                        f_stat = ((s_restricted - s_separate) / q) / (s_separate / (n_obs - n_separate))
                        segment_test_rows.append({
                            "step": step, "zone": zone, "spread": spread, "version": version,
                            "comparison": "A = B = C" if name == "shared" else name, "F": f_stat, "df1": q,
                            "df2": n_obs - n_separate, "p_value": float(f_distribution.sf(f_stat, q, n_obs - n_separate))})
                    # The estimates: the response of each segment (separate) and the pooled one (shared), with their
                    # standard errors from sigma^2 (J'J)^-1, as in section 4
                    for name in ["separate", "shared"]:
                        res = seg_fits[name]
                        cov = float(res.fun @ res.fun) / (n_obs - len(res.x)) * np.linalg.inv(res.jac.T @ res.jac)
                        for gi in range(max(SEGMENT_FITS[name]) + 1):
                            label = SEGMENTS[gi][0] if name == "separate" else "pooled"
                            for j in range(n_response):
                                at = n_seg + gi * n_response + j
                                segment_rows.append({
                                    "step": step, "zone": zone, "spread": spread, "version": version,
                                    "segment": label, "parameter": names[1 + j], "estimate": float(res.x[at]),
                                    "se": float(np.sqrt(cov[at, at])),
                                    "sigma": float(sigma[gi]) if name == "separate" else np.nan,
                                    "hours": int((segment_kept == gi).sum()) if name == "separate" else n_obs})
                        if extra and name == "separate":      # the link of each segment
                            first_gamma = len(res.x) - n_seg * len(extra)
                            for g in range(n_seg):
                                for j, k in enumerate(extra):
                                    at = first_gamma + g * len(extra) + j
                                    segment_rows.append({
                                        "step": step, "zone": zone, "spread": spread, "version": version,
                                        "segment": SEGMENTS[g][0], "parameter": f"gamma_{'lead_1' if k < 0 else k}",
                                        "estimate": float(res.x[at]), "se": float(np.sqrt(cov[at, at])),
                                        "sigma": float(sigma[g]), "hours": int((segment_kept == g).sum())})
                    tests_now = {row["comparison"]: row["p_value"] for row in segment_test_rows[-3:]}
                    print(f"      segments, {version}: sigma {np.round(sigma, 1)}; p A = B = C {tests_now['A = B = C']:.3g}, "
                          f"A = B {tests_now['A = B']:.3g}, B = C {tests_now['B = C']:.3g}")

    # -------------------------------------------------------------------
    # 8. SAVING
    # -------------------------------------------------------------------
    out = plot_dir / "tf_step_4"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(candidate_rows).to_csv(out / "candidates.csv", index=False)
    pd.DataFrame(estimate_rows).to_csv(out / "estimates.csv", index=False)
    pd.DataFrame(covariance_rows).to_csv(out / "covariance.csv", index=False)
    pd.DataFrame(sensitivity_rows).to_csv(out / "sensitivity.csv", index=False)
    pd.DataFrame(eps_split_rows).to_csv(out / "eps_split.csv", index=False)
    pd.DataFrame(segment_rows).to_csv(out / "segments.csv", index=False)
    pd.DataFrame(segment_test_rows).to_csv(out / "segment_tests.csv", index=False)
    pd.DataFrame(typical_rows).to_csv(out / "typical.csv", index=False)
