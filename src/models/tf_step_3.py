"""
tf_step_3.py — The new model, stage 3: the noise model (the "tf_step_3" step of main.py).

The model is spread_t = c + h(B) wind_t + N_t. Stage 2 read the shape of h(B) (b and s). This stage looks at N_t: what
is left of the spread once the wind error is taken out, and how it remembers its own past (Madsen 2008, sections 6.5
and 8.4 d).

The steps of the model (see tf_step_1.py, THE STEPS OF THE MODEL) all run through this file: step 0 with the series
as they are, step 1 after their hour and month means (section 2 below, as in stages 1 and 2), so that in step 1 N_t
no longer holds the daily and monthly pattern of the spread.

WHY A NOISE MODEL
    N_t is not white: a spread that is high in one hour is usually high in the next ones too, and at the same hour the
    day before. If this memory is ignored, the residuals of the model are correlated over time, the standard errors
    are wrong, and the wind error may take credit for the spread's own memory (the problem of the VAR's residuals,
    step 0 of the VAR). So N_t gets its own model, an autoregression:

        N_t = phi_1 N_(t-l1) + phi_2 N_(t-l2) + ... + eps_t        eps_t white: the one-hour-ahead prediction error

HOW IT IS FOUND
    1. A preliminary fit by least squares, with the shape of stage 2:
           spread_t = c + w_b wind_(t-b) + w_(b+1) wind_(t-b-1) + ... + w_(b+s) wind_(t-b-s) + N_t
       Its residuals estimate N_t. (No response read in stage 2: N_t is the spread minus its mean.)
    2. The candidate ARs of stage 1 in steps 0 and 1 (plain AR(p), and AR(p) with lags one day, two days and one week
       back; step 2 changes only the filter of stage 1, step 3 adds the hour before each whole day, see below) are
       fitted
       to these residuals, all on the same hours, and compared by BIC = N ln(sigma^2) + n ln(N) (Madsen eq. 6.103).
       The lowest BIC wins.
    The AR chosen here is the starting point of stage 4, where everything is estimated together.

THE HOUR BEFORE A WHOLE DAY (step 3)
    In steps 0 to 2 a seasonal block of the candidates starts at the whole day: lags 24 ... 24 + p one day back,
    48 ... 48 + p two days back. What the noise models left, eps_t, kept its largest autocorrelation at 23 hours for
    DA-ID in both zones (0.05 in DK1, 0.07 in DK2), a lag no seasonal candidate could use. A seasonal model ties an
    hour to the same hour one day before and to its neighbours on both sides (Madsen 6.5.1). So from step 3 on every
    seasonal candidate with days back comes twice: as before, and with the hour before each whole day added, 24k - 1 for
    k = 1 .. days (23 for one day, 23 and 47 for two days). With p = 1 and one day back the lags are 1, 23, 24, 25.
    BIC still chooses, so the noise model of step 2 is kept if the new lag does not earn its parameter. The week block
    stays as it was (168 ... 168 + p).

WHAT THIS FILE DOES (for every step; in every step for DK1 and DK2, DA-ID and ID-BAL)
    1. Data          the wind error and the spreads of the analysis year, as in stages 1 and 2
    2. Means         from step 1 on: the hour and month means taken out of the wind error and of each spread
    3. Preliminary   least squares of the spread on a constant and the wind error at the lags of stage 2
    4. Candidates    every candidate AR fitted to the residuals N_t, and its BIC
    5. The noise     the candidate with the lowest BIC; the autocorrelation of N_t and of what the AR leaves
    6. Saving        CSV files, read by tf_step_4.py and the web step

OUTPUT (plots/<name>/tf_step_3/; every row starts with its step)
    preliminary.csv  per zone and spread: the preliminary estimates of c and w_k, with their standard errors
    candidates.csv   per zone, spread and candidate (p, days, week, before: the hour before each whole day added or
                     not): the number of parameters, sigma^2, BIC, chosen
    noise.csv        per zone and spread: the chosen AR, one row per coefficient (lag 0 = the constant)
    acf.csv          per zone, spread and series (N_t / eps_t, what the chosen AR leaves): lag k, r(k), the band
"""

import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.tsa.ar_model import AutoReg
from statsmodels.tsa.stattools import acf

# main.py deletes these folders under plots/<name>/ before the step runs, so no old result is left behind
FOLDERS = ["tf_step_3"]

# ---------------------------------------------------------------------------
# SETTINGS OF STAGE 3
# ---------------------------------------------------------------------------
WIND = "c_wind_total_err"
DA_ID = "x_da_id_spread"
ID_BAL = "x_id_bal_spread"
SPREADS = [DA_ID, ID_BAL]
ZONES = ["DK1", "DK2"]
LOCAL = "Europe/Copenhagen"
YEAR = ("2025-03-19", "2026-03-19")  # the analysis year, as in stages 1 and 2

STEPS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]   # the steps of the model, as in stage 1
MEANS = {step: step >= 1 for step in STEPS}  # per step: are the hour and month means taken out first?
CALENDAR = ["fe_hour", "fe_month_of_sample"]  # the hour and month labels, as in stage 1

PLAIN_MAX = 60              # the candidates, as in stage 1 in steps 0 and 1: AR(1) ... AR(60) ...
SEASONAL_P = range(1, 7)    # ... and AR(p), p = 1..6, plus lags one day, two days and one week back
SEASONAL_DAYS = (0, 1, 2)   # in every step: step 2 lets only the filter of stage 1 reach further back
SEASONAL_WEEK = (False, True)
BEFORE = {0: (False,), 1: (False,), 2: (False,),   # per step: may a seasonal block also take the hour before the
          3: (False, True), 4: (False, True),      # whole day (23, 47)? From step 3 on both versions are candidates
          5: (False, True), 6: (False, True), 7: (False, True), 8: (False, True), 9: (False, True),
          10: (False, True), 11: (False, True), 12: (False, True), 13: (False, True),
          14: (False, True), 15: (False, True)}
HOLD_BACK = 174             # every candidate explains the same hours: the first 174 are only used as lags
ACF_LAGS = 168              # the autocorrelations are shown up to one week back


def candidate_lags(p: int, days: int, week: bool, before: bool = False) -> list:
    """The lags of one candidate AR, as in stage 1: 1..p, 24k .. 24k + p for k = 1..days, 168 .. 168 + p if week;
    with before=True also the hour before each whole day, 24k - 1 for k = 1..days (step 3 on)."""
    lags = list(range(1, p + 1))
    for k in range(1, days + 1):
        lags += list(range(24 * k - (1 if before else 0), 24 * k + p + 1))
    if week:
        lags += list(range(168, 168 + p + 1))
    return sorted(set(lags))


def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """Stage 3 for every step, DK1 and DK2. The arguments are those of tf_step_1.run; the shape is read from
    tf_step_2."""
    if dataframe:
        from dataframe import building
        df = building.load_dataframe(dataframe, spec)
    shapes = pd.read_csv(plot_dir / "tf_step_2" / "shape.csv")   # b and s of stage 2, per step, zone and spread

    preliminary_rows = []
    candidate_rows = []
    noise_rows = []
    acf_rows = []

    for step in STEPS:
        for zone in ZONES:

            # ---------------------------------------------------------------
            # 1. DATA (as in stages 1 and 2)
            # ---------------------------------------------------------------
            hours = df[df["bidding_zone"] == zone].sort_values("datetime_utc").reset_index(drop=True)
            hours = hours[["datetime_utc", WIND, *SPREADS, *CALENDAR]].copy()
            hours[[WIND, *SPREADS]] = hours[[WIND, *SPREADS]].interpolate(method="linear", limit_area="inside")
            hours = hours.dropna().reset_index(drop=True)
            local = hours["datetime_utc"].dt.tz_convert(LOCAL)
            inside = (local >= pd.Timestamp(YEAR[0], tz=LOCAL)) & (local < pd.Timestamp(YEAR[1], tz=LOCAL))
            hours = hours[inside].reset_index(drop=True)

            # ---------------------------------------------------------------
            # 2. THE HOUR AND MONTH MEANS (from step 1 on; as in stage 2)
            # ---------------------------------------------------------------
            # Each series minus its hour and month means: the residuals of least squares on a constant and the 35
            # dummies.
            if MEANS[step]:
                dummies = pd.concat([pd.get_dummies(hours[col].astype(int), prefix=col, drop_first=True, dtype=float)
                                     for col in CALENDAR], axis=1)
                regressors = sm.add_constant(dummies.to_numpy())
                for col in [WIND, *SPREADS]:
                    hours[col] = np.asarray(sm.OLS(hours[col].to_numpy(float), regressors).fit().resid)
            x = hours[WIND].to_numpy(float)

            for spread in SPREADS:
                y = hours[spread].to_numpy(float)
                shape = shapes[(shapes["step"] == step) & (shapes["zone"] == zone)
                               & (shapes["spread"] == spread)].iloc[0]

                # -----------------------------------------------------------
                # 3. PRELIMINARY FIT: spread_t = c + w_b wind_(t-b) + ... + w_(b+s) wind_(t-b-s) + N_t
                # -----------------------------------------------------------
                # The regressors: a column of ones (the constant c) and the wind error shifted by each lag
                # k = b .. b+s. The first b + s hours have no complete past and are left out.
                if pd.isna(shape["b"]):
                    response_lags = []                          # no response read in stage 2
                else:
                    response_lags = list(range(int(shape["b"]), int(shape["b"]) + int(shape["s"]) + 1))
                first = max(response_lags, default=0)
                columns = [np.ones(len(y) - first)] + [x[first - k:len(x) - k] for k in response_lags]
                preliminary = sm.OLS(y[first:], np.column_stack(columns)).fit()
                names = ["c"] + [f"w_{k}" for k in response_lags]
                for name, estimate, se in zip(names, preliminary.params, preliminary.bse):
                    preliminary_rows.append({"step": step, "zone": zone, "spread": spread, "parameter": name,
                                             "estimate": float(estimate), "se": float(se)})
                noise = np.asarray(preliminary.resid)          # N_t: what the preliminary fit leaves

                # -----------------------------------------------------------
                # 4. CANDIDATES: the ARs of stage 1 fitted to N_t, compared by BIC on the same hours
                # -----------------------------------------------------------
                # (p, days, week, before): the plain ARs, then the seasonal ones; "before" (the hour before each whole
                # day) only where there are days back, and only from step 3 on (BEFORE)
                grid = [(p, 0, False, False) for p in range(1, PLAIN_MAX + 1)]
                grid += [(p, days, week, before) for p in SEASONAL_P for days in SEASONAL_DAYS for week in SEASONAL_WEEK
                         for before in BEFORE[step] if (days or week) and (days or not before)]
                fits = []
                for p, days, week, before in grid:
                    lags = candidate_lags(p, days, week, before)
                    result = AutoReg(noise, lags=lags, trend="c", hold_back=HOLD_BACK).fit()
                    n_hours, n_params, sigma2 = int(result.nobs), len(lags) + 1, float(result.sigma2)
                    fits.append({"p": p, "days": days, "week": week, "before": before, "lags": lags, "result": result,
                                 "hours": n_hours, "n_params": n_params, "sigma2": sigma2,
                                 "bic": n_hours * np.log(sigma2) + n_params * np.log(n_hours)})   # Madsen eq. 6.103

                # -----------------------------------------------------------
                # 5. THE NOISE MODEL: the lowest BIC
                # -----------------------------------------------------------
                best = min(fits, key=lambda f: f["bic"])
                print(f"  [step {step}, {zone}] {spread}: noise p = {best['p']}, days = {best['days']}, "
                      f"week = {best['week']}, before = {best['before']} ({len(best['lags'])} lags)")
                for f in fits:
                    candidate_rows.append({"step": step, "zone": zone, "spread": spread, "p": f["p"],
                                           "days": f["days"], "week": int(f["week"]), "before": int(f["before"]),
                                           "lags": len(f["lags"]), "n_params": f["n_params"], "hours": f["hours"],
                                           "sigma2": f["sigma2"], "bic": f["bic"], "chosen": f is best})
                params = np.asarray(best["result"].params)     # the constant, then one phi_l per lag
                for lag, coefficient in zip([0] + best["lags"], params):
                    noise_rows.append({"step": step, "zone": zone, "spread": spread, "p": best["p"],
                                       "days": best["days"], "week": int(best["week"]), "before": int(best["before"]),
                                       "lag": lag, "coefficient": float(coefficient)})

                # The autocorrelation of N_t (the spread's own memory) and of eps_t, what the chosen AR leaves (should
                # be close to white noise, inside +-2/sqrt(N))
                eps = np.asarray(best["result"].resid)
                for series_name, series in [("noise", noise[HOLD_BACK:]), ("eps", eps)]:
                    r = acf(series, nlags=ACF_LAGS, fft=True)
                    for k in range(1, ACF_LAGS + 1):
                        acf_rows.append({"step": step, "zone": zone, "spread": spread, "series": series_name, "k": k,
                                         "r": float(r[k]), "band": 2 / np.sqrt(len(series))})

    # -------------------------------------------------------------------
    # 6. SAVING
    # -------------------------------------------------------------------
    out = plot_dir / "tf_step_3"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(preliminary_rows).to_csv(out / "preliminary.csv", index=False)
    pd.DataFrame(candidate_rows).to_csv(out / "candidates.csv", index=False)
    pd.DataFrame(noise_rows).to_csv(out / "noise.csv", index=False)
    pd.DataFrame(acf_rows).to_csv(out / "acf.csv", index=False)
