"""
mtf_step_1.py — The multiple-input model, stage 1: pre-whitening of every input (the "mtf_step_1" step of main.py).

THE MULTIPLE-INPUT MODEL (Madsen 2008, section 8.5)
    The new model (tf_step_1.py to tf_step_6.py, steps 1 to 16 on the page) has one input, the wind forecast error. This
    model adds the other forecast errors, one per step, each with a response of its own:

        Y_t = c + sum_j [omega_j(B) / delta_j(B)] X^j_(t-b_j) + sum_j (the lead of input j) + N_t,   phi(B) N_t = eps_t

        X^j_t      input j: a forecast error in MW (forecast minus actual), after its hour and month means
        omega_j, delta_j, b_j   the response to input j, its shape read from its own cross-correlation (stage 2)
        N_t        what no input explains, with the noise model of stage 3; eps_t the one-hour-ahead prediction error

    Every input goes through the same six stages as the wind error did, with the same candidates and the same checks,
    and all parameters are estimated together (stage 4). The response to each input is then read with the others held
    fixed.

THE STEPS (code step k = step k + 1 on the page, as in the new model; the numbering goes on from it)
    Step 15 (code) is the end of the new model, step 16 on the page: the wind error alone. It is not estimated again
    here; it is the starting point. With the demand error left out, these files reproduce it (checked when step 16 was
    built: the same filters, shapes, noise models and BIC choices, every response and noise coefficient within 3e-7 of
    it, the constant within 4e-5 EUR/MWh, 1/25,000 of its standard error; the optimiser stops within its tolerance
    from starting values that differ in the 15th digit).
    Step 16 (step 17 on the page): the demand forecast error added, X^demand_t = c_load_err, the day-ahead load forecast
        minus the actual total load (ENTSO-E 6.1.b and 6.1.a). > 0: less demand than forecast, the system is long, and
        the spreads are expected to rise (the Hypothesis, EXPECTED_SIGNS +1).
        Caveats, from the data documentation (Data overview): the forecast is published by 10:00 the day before, eight
        hours before the wind forecast; the actual is a computed total load (net generation - exports + imports -
        storage), not metered consumption, so it holds the demand that reacts to prices. The open-loop checks of
        stages 2 and 5 test whether the spread moves the demand error before it; within the same hour no test can tell.
    Step 17 (step 18 on the page): the solar forecast error added, X^solar_t = c_solar_err, the day-ahead solar forecast
        minus the actual solar generation (Nord Pool's republication of ENTSO-E 14.1.d, the forecast at 18:00 the day
        before, as the wind forecast, and of the actual generation). > 0: less sun than forecast, the system is short, and
        the spreads are expected to fall, as for the wind error. Its column is added to the dataframe of the analysis
        year (main.py); the other columns are unchanged. Its gaps are night hours (in DK2 from 26 February 2026 the actual
        is missing on most nights, when the forecast is 0): filled on the straight line as every gap; the last 4 hours
        of the year in DK2 (20:00-23:00 local on 18 March 2026) cannot be filled and drop out of the sample from this
        step on (analysis_hours).
    Step 18 (step 19 on the page), an analysis on a branch: the model stays that of step 17, and each input is also
        estimated alone (models_of): the wind error, the demand error and the solar error, each as the only input,
        through the same six stages, with the same candidates and checks, on the same hours as the model with all three.
        Every table of stages 3 to 6 and of the bootstrap then has a column "model": "all", or "<input> alone". The
        comparison shows whether a response, or a failed check, depends on the other inputs being in the model.
    Step 19 (step 20 on the page), an analysis on the branch: the market redesign. The model stays that of step 17; the
        six stages give it again (the bootstrap copies its draws), and mtf_segments.py compares its wind response between
        the segments of the analysis year (A, B, C), with the demand and solar responses shared.

WHY EACH INPUT HAS ITS OWN FILTER (Madsen 8.5.1)
    Pre-whitening reads the shape of a response from the cross-correlation of the white part of an input with the
    spread filtered the same way (stage 2). With several inputs, each input gets its own filter pi_j(B), chosen as in
    stage 1 of the new model (the same candidates, BIC), and its shape is read from its own pair (alpha^j_t, beta^j_t).
    This is right if the inputs are not correlated with each other: the other inputs then only add noise to the
    cross-correlation, not a false link. So this stage also measures how much the inputs are correlated, before and
    after their filters. If they are, their responses are still estimated together in stage 4, which allows for it.

WHAT THIS FILE DOES (for every step; in every step for DK1 and DK2)
    1. Data              the inputs and the spreads of the analysis year (analysis_hours, used by every stage)
    2. Means             the hour and month means taken out of every series, as from step 2 of the new model on
    3. The filters       for each input, the candidates of stage 1 of the new model (its last step) and the lowest BIC
    4. Check             is alpha^j_t white (Ljung-Box); the autocorrelations
    5. The inputs        how much the inputs are correlated with each other, before and after their filters
    6. Saving            CSV files, read by the later stages and the web step

OUTPUT (plots/<name>/mtf_step_1/; every row starts with its step and zone)
    filter.csv     per input, the chosen filter, one row per coefficient (lag 0 = the constant)
    candidates.csv per input and candidate: p, days, week, the number of parameters, sigma^2, BIC, chosen
    whiteness.csv  per input and m = 24, 48, 168: the Ljung-Box test of alpha^j_t
    acf.csv        per input and series (the input / alpha): lag k, r(k), the band
    inputs.csv     per pair of inputs and lag k = -24 .. 24: their correlation before (X) and after (alpha) the filters
"""

import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.stats.diagnostic import acorr_ljungbox
from statsmodels.tsa.stattools import acf

from models import tf_step_1 as single1

# main.py deletes these folders under plots/<name>/ before the step runs, so no old result is left behind
FOLDERS = ["mtf_step_1"]

# ---------------------------------------------------------------------------
# SETTINGS OF THE MULTIPLE-INPUT MODEL (read by the other five stages and the bootstrap)
# ---------------------------------------------------------------------------
INPUTS = {"wind": "c_wind_total_err",    # the input of the new model (MW, forecast minus actual)
          "demand": "c_load_err",         # step 16 (17 on the page): the demand forecast error (MW, forecast minus actual)
          "solar": "c_solar_err"}         # step 17 (18 on the page): the solar forecast error (MW, forecast minus actual)
SPREADS = ["x_da_id_spread", "x_id_bal_spread"]
ZONES = ["DK1", "DK2"]
LOCAL = "Europe/Copenhagen"
YEAR = ("2025-03-19", "2026-03-19")      # the analysis year, as in the new model
CALENDAR = ["fe_hour", "fe_month_of_sample"]
START_STEP = 15                          # the last step of the new model (16 on the page): the starting point
STEPS = [16, 17, 18, 19]                 # the steps of this model (code numbering; the page shows step k + 1)
STEP_INPUTS = {16: ["wind", "demand"],   # the inputs of each step, the wind error always first, the input added last
               17: ["wind", "demand", "solar"],
               18: ["wind", "demand", "solar"],   # step 18: the model of step 17 again, with the comparison below
               19: ["wind", "demand", "solar"]}   # step 19: the model of step 17 again, with the segments
                                                   # (mtf_segments.py: the market redesign, step 20 on the page)
# Step 18 (19 on the page), an analysis: the model stays that of step 17, and each of its inputs is also estimated
# alone, through the same six stages and on the same hours, to compare its response alone and with the others
ALONE = {18: ["wind", "demand", "solar"]}


def models_of(step: int) -> list:
    """The models a step estimates, (name, inputs): "all", the model with every input of the step, and in the steps of
    ALONE each of those inputs alone ("wind alone", ...). All on the hours of the model with every input."""
    return [("all", STEP_INPUTS[step])] + [(f"{name} alone", [name]) for name in ALONE.get(step, [])]
FILTER_STEP = 15                         # the filter candidates: those of stage 1 of the new model in its last step
LJUNG_BOX = [24, 48, 168]                # as in stage 1 of the new model
ACF_LAGS = 168
INPUT_LAGS = 24                          # the correlation between two inputs at k = -24 .. 24


def load(dataframe: str, spec) -> pd.DataFrame:
    """The dataframe of the analysis year with every input of this model. An input that is not among the VAR's
    variables of the spec (the solar error) is read on its own, with a spec of that column alone, and joined by hour
    and zone, as the new model reads the revision (tf_step_1.py)."""
    from dataframe import building
    df = building.load_dataframe(dataframe, spec)
    extra = [col for col in INPUTS.values() if col not in df.columns]
    if extra:
        more = building.load_dataframe(dataframe, building.make_spec(extra, []))
        df = df.merge(more[["datetime_utc", "bidding_zone", *extra]], on=["datetime_utc", "bidding_zone"], how="left")
    return df


def analysis_hours(df: pd.DataFrame, zone: str, columns: list) -> tuple:
    """The hours of the analysis year for one zone, as every stage of the new model takes them: the zone's rows in time
    order; missing hours of the series filled on the straight line between the hours around the gap; the hours at the
    edges with a value still missing dropped; local midnight 19 March 2025 up to local midnight 19 March 2026; then
    every series minus its hour and month means (least squares on a constant and the 35 dummies, as from step 2 of the
    new model on). Returns (hours with the series after their means, the series as they were, the regressors of the
    means)."""
    hours = df[df["bidding_zone"] == zone].sort_values("datetime_utc").reset_index(drop=True)
    hours = hours[["datetime_utc", *columns, *CALENDAR]].copy()
    hours[columns] = hours[columns].interpolate(method="linear", limit_area="inside")
    hours = hours.dropna().reset_index(drop=True)
    local = hours["datetime_utc"].dt.tz_convert(LOCAL)
    inside = (local >= pd.Timestamp(YEAR[0], tz=LOCAL)) & (local < pd.Timestamp(YEAR[1], tz=LOCAL))
    hours = hours[inside].reset_index(drop=True)
    raw = {col: hours[col].to_numpy(float).copy() for col in columns}
    dummies = pd.concat([pd.get_dummies(hours[col].astype(int), prefix=col, drop_first=True, dtype=float)
                         for col in CALENDAR], axis=1)
    regressors = sm.add_constant(dummies.to_numpy())
    for col in columns:
        hours[col] = np.asarray(sm.OLS(hours[col].to_numpy(float), regressors).fit().resid)
    return hours, raw, regressors


def cross_correlation(a: np.ndarray, b: np.ndarray, ks) -> dict:
    """r(k) = corr(a_t, b_(t+k)) for each k (k < 0: b before a), as stages 2 and 5 of the new model compute it."""
    da, db, n = a - a.mean(), b - b.mean(), len(a)
    scale = n * da.std() * db.std()
    return {k: float(((da[:n - k] * db[k:]).sum() if k >= 0 else (da[-k:] * db[:n + k]).sum()) / scale) for k in ks}


def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """Stage 1 for every step, DK1 and DK2. The arguments are those of tf_step_1.run."""
    if dataframe:
        df = load(dataframe, spec)

    filter_rows, candidate_rows, whiteness_rows, acf_rows, input_rows = [], [], [], [], []
    for step in STEPS:
        names = STEP_INPUTS[step]
        for zone in ZONES:
            # ---------------------------------------------------------------
            # 1. DATA and 2. THE MEANS (analysis_hours)
            # ---------------------------------------------------------------
            hours, _, _ = analysis_hours(df, zone, [INPUTS[j] for j in names] + SPREADS)
            alphas = {}
            for name in names:
                x = hours[INPUTS[name]].to_numpy(float)

                # -----------------------------------------------------------
                # 3. THE FILTER: the candidates of stage 1 of the new model, the lowest BIC
                # -----------------------------------------------------------
                fits = single1.fit_candidates(x, FILTER_STEP)
                best = min(fits, key=lambda f: f["bic"])
                print(f"  [step {step}, {zone}] {name}: filter p = {best['p']}, days = {best['days']}, "
                      f"week = {best['week']} ({len(best['lags'])} lags)")
                for f in fits:
                    candidate_rows.append({"step": step, "zone": zone, "input": name, "p": f["p"], "days": f["days"],
                                           "week": int(f["week"]), "lags": len(f["lags"]), "n_params": f["n_params"],
                                           "hours": f["hours"], "sigma2": f["sigma2"], "bic": f["bic"],
                                           "chosen": f is best})
                params = np.asarray(best["result"].params)            # the constant, then one a_l per lag
                for lag, a in zip([0] + best["lags"], params):
                    filter_rows.append({"step": step, "zone": zone, "input": name, "p": best["p"],
                                        "days": best["days"], "week": int(best["week"]), "lag": lag,
                                        "coefficient": float(a)})
                alpha = np.asarray(best["result"].resid)               # alpha^j_t, from hour HOLD_BACK on
                alphas[name] = alpha

                # -----------------------------------------------------------
                # 4. CHECK: is alpha^j_t white? (as stage 1 of the new model)
                # -----------------------------------------------------------
                for series_name, series in [("input", x[single1.HOLD_BACK:]), ("alpha", alpha)]:
                    r = acf(series, nlags=ACF_LAGS, fft=True)
                    for k in range(1, ACF_LAGS + 1):
                        acf_rows.append({"step": step, "zone": zone, "input": name, "series": series_name, "k": k,
                                         "r": float(r[k]), "band": 2 / np.sqrt(len(series))})
                for m in LJUNG_BOX:
                    used = sum(1 for lag in best["lags"] if lag <= m)
                    test = acorr_ljungbox(alpha, lags=[m], model_df=used, return_df=True)
                    whiteness_rows.append({"step": step, "zone": zone, "input": name, "m": m,
                                           "Q": float(test["lb_stat"].iloc[0]), "df": m - used,
                                           "p_value": float(test["lb_pvalue"].iloc[0])})

            # ---------------------------------------------------------------
            # 5. THE INPUTS: how much are they correlated with each other?
            # ---------------------------------------------------------------
            # r(k) = corr(input 1 at t, input 2 at t + k), before the filters (X, from hour HOLD_BACK on, the hours of
            # alpha) and after them (alpha). Near zero at every k: each input's shape can be read on its own.
            for i, first in enumerate(names):
                for second in names[i + 1:]:
                    xa = hours[INPUTS[first]].to_numpy(float)[single1.HOLD_BACK:]
                    xb = hours[INPUTS[second]].to_numpy(float)[single1.HOLD_BACK:]
                    before = cross_correlation(xa, xb, range(-INPUT_LAGS, INPUT_LAGS + 1))
                    after = cross_correlation(alphas[first], alphas[second], range(-INPUT_LAGS, INPUT_LAGS + 1))
                    for k in before:
                        input_rows.append({"step": step, "zone": zone, "first": first, "second": second, "k": k,
                                           "r_inputs": before[k], "r_alpha": after[k],
                                           "band": 2 / np.sqrt(len(xa))})
                    print(f"  [step {step}, {zone}] {first} and {second}: r(0) = {before[0]:+.3f} as they are, "
                          f"{after[0]:+.3f} after their filters")

    # -------------------------------------------------------------------
    # 6. SAVING
    # -------------------------------------------------------------------
    out = plot_dir / "mtf_step_1"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(filter_rows).to_csv(out / "filter.csv", index=False)
    pd.DataFrame(candidate_rows).to_csv(out / "candidates.csv", index=False)
    pd.DataFrame(whiteness_rows).to_csv(out / "whiteness.csv", index=False)
    pd.DataFrame(acf_rows).to_csv(out / "acf.csv", index=False)
    pd.DataFrame(input_rows).to_csv(out / "inputs.csv", index=False)
