"""
tf_step_6.py — The new model, stage 6: the effect of the wind error on the spreads (the "tf_step_6" step of main.py).

Stages 1 to 5 built, estimated and checked the model. This stage reads its answer to the research question: how much,
and for how long, a wind forecast error moves each spread (Madsen 2008, sections 8.1, 8.2 and Example 8.1).

The steps of the model (see tf_step_1.py, THE STEPS OF THE MODEL) all run through this file. The prediction errors are
recomputed from the data, so in step 1 the same hour and month means are taken out first (section 2 below). The model
without the wind error keeps the means as well: the F-test and the fall in variance compare two models that both know
the calendar.

THE IMPULSE RESPONSE AND THE TOTAL EFFECT
    The response omega(B) B^b / delta(B) written out hour by hour is the impulse response (Madsen eq. 8.10):

        h(B) = omega(B) B^b / delta(B) = h_0 + h_1 B + h_2 B^2 + ...

        h_k   how much the spread moves k hours after a wind error of 1 MW in one hour (reported per 100 MW)
        H(1)  = h_0 + h_1 + h_2 + ... = omega(1) / delta(1): the total effect, the sum over all hours (Madsen 8.107).
              It is also how much the spread moves in the long run when the wind error stays 1 MW higher

    The standard errors come from the covariance of stage 4 by the delta method: for a quantity g(theta), the variance
    is grad g' Cov grad g, with the gradient taken numerically (each parameter moved a little up and down).

    From step 10 on the model may hold the lead, lead_1 wind_(t+1) (stage 4): the spread moves one hour BEFORE the wind
    error. Then the response starts at k = -1, h_-1 = lead_1, and the total effect includes it:
    H(1) = h_-1 + h_0 + h_1 + ... = lead_1 + omega(1) / delta(1). From step 11 on the lead may reach two hours, h_-2 =
    lead_2, counted the same way.

IS THERE AN EFFECT? (Madsen eq. 6.100)
    The model is estimated once more without the wind error (spread_t = c + N_t, the same noise lags). The F-test
    compares the two:

        F = [(SSR_0 - SSR_1) / q] / [SSR_1 / (N - n)]

        SSR_0, SSR_1   the sum of squared prediction errors without and with the wind error
        q              the response parameters dropped: s + 1 + r (one more with omega_24, one more with the lead)
        n              the parameters of the model with the wind error
    If the wind error had no effect, F would follow an F(q, N - n) distribution; a small p-value says it has one.

HOW MUCH IT EXPLAINS (Madsen Example 8.1)
    The variance of the prediction errors without and with the wind error, sigma^2_0 = SSR_0 / N and sigma^2_1 =
    SSR_1 / N, and the fall 1 - sigma^2_1 / sigma^2_0: the share of the one-hour-ahead uncertainty about the spread that
    the wind error removes. With 8,000 hours a tiny effect is significant, so this number says whether it is large.

ON HOURS NOT USED FOR ESTIMATION (step 15 on, step 16 on the page)
    The fall above is measured on the hours the model was estimated on. The model was chosen over many steps, with many
    lags and terms tried, so part of the fall could be fitted to these hours alone. The check: the hours are split in
    four groups by the day of the month (FOLDS: days 1-7, 8-14, 15-21, 22-31), so every group holds about one week of
    every month and of every season. For each group, both models (with and without the wind error) are estimated on the
    other three groups only (stage 4, prediction_errors with keep), and their prediction errors are read on the group
    left out:

        MSE_0, MSE_1   the mean squared prediction error on the hours left out, without and with the wind error
        fall           1 - MSE_1 / MSE_0, as in section 6 but on hours the estimates did not see
        f^2            (MSE_0 - MSE_1) / MSE_1, the relevance measure of the threshold proposed for the supervisor
                       (Choosing the model, section 10), on the same hours

    Pooled over the four groups ("all"), every hour is left out once. The past of an hour left out stays in the series
    (the one-hour-ahead prediction uses the spread and the wind error before it), as in the estimation. The effect holds
    on hours not used for estimation if the pooled fall is above zero: the wind error then predicts better the hours it
    was not fitted on. The fall on the same hours from the estimates on all hours is shown next to it.

WHAT THIS FILE DOES (for every step; in every step for DK1 and DK2, DA-ID and ID-BAL)
    1. Data              the wind error and the spreads of the analysis year, as in stages 1 to 5
    2. Means             from step 1 on: the hour and month means taken out of the wind error and of each spread
    3. A usual surprise  the size of a usual new wind error (the standard deviation of alpha_t of stage 1)
    4. Impulse response  h_k for k = 0 .. 24 and H(1), per 100 MW, with standard errors (up to 24 hours since step 4,
                         which may add omega_24, one day after the wind error)
    5. Without the wind  the model without the wind error, by the prediction error method; the F-test
    6. Explained         sigma^2 without and with the wind error, and the fall
    7. Hours left out    from step 15 on: both models estimated without each group of days, read on that group
    8. Saving            CSV files, read by the web step

OUTPUT (plots/<name>/tf_step_6/; every row starts with its step)
    response.csv  per zone, spread and hour k = 0..24 (from k = -1 when the model has the lead): h_k and its standard
                  error, per 100 MW of wind error
    effects.csv   per zone and spread: b, r, s, H(1) and its standard error, the F-test, sigma^2 without and with the
                  wind error, the fall, the standard deviation of alpha_t, the hours used
    crossval.csv  from step 15 on, per zone, spread and group of days left out (and "all", pooled): the hours, MSE_0
                  and MSE_1 on them, the fall and f^2 on them, the fall on the same hours from the estimates on all
                  hours, and H(1) of the estimates without them (per 100 MW)
"""

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.optimize import least_squares
from scipy.signal import lfilter
from scipy.stats import f as f_distribution

from models import tf_step_4 as stage4

# main.py deletes these folders under plots/<name>/ before the step runs, so no old result is left behind
FOLDERS = ["tf_step_6"]

# ---------------------------------------------------------------------------
# SETTINGS OF STAGE 6
# ---------------------------------------------------------------------------
WIND = "c_wind_total_err"
DA_ID = "x_da_id_spread"
ID_BAL = "x_id_bal_spread"
SPREADS = [DA_ID, ID_BAL]
ZONES = ["DK1", "DK2"]
LOCAL = "Europe/Copenhagen"
YEAR = ("2025-03-19", "2026-03-19")  # the analysis year, as in stages 1 to 5

STEPS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]   # the steps of the model, as in stage 1
MEANS = {step: step >= 1 for step in STEPS}  # per step: are the hour and month means taken out first?
CALENDAR = ["fe_hour", "fe_month_of_sample"]  # the hour and month labels, as in stage 1

START = 400                 # as in stages 4 and 5: the prediction errors from this hour on
H_SHOW = 24                 # the impulse response for k = 0 .. 24 hours (one day, so omega_24 of step 4 is shown)
PER = 100.0                 # h_k and H(1) are reported per 100 MW of wind error
STEP = 1e-6                 # the small change of a parameter for the numerical gradient
CROSS_VALIDATION = {step: step >= 15 for step in STEPS}   # step 15 on (16 on the page): section 7, hours left out
FOLDS = [(1, 7), (8, 14), (15, 21), (22, 31)]             # the groups of hours left out: these days of each month


def impulse_response(omega: np.ndarray, delta: np.ndarray, b: int) -> np.ndarray:
    """h_0 .. h_H_SHOW of omega(B) B^b / delta(B): the spread's reply, hour by hour, to a wind error of 1 MW in hour 0."""
    impulse = np.zeros(H_SHOW + 1)
    impulse[0] = 1.0
    h = lfilter(omega, np.concatenate([[1.0], delta]), impulse)   # omega(B)/delta(B) applied to a single 1
    return np.concatenate([np.zeros(b), h])[:H_SHOW + 1]          # shifted by the delay b


def errors_without(t: np.ndarray, y: np.ndarray, noise_lags: list) -> np.ndarray:
    """eps_t, t = START .. N-1, of the model without the wind error, spread_t = c + N_t with the noise lags of the
    chosen model: t = [c, phi_l1, phi_l2, ...] (section 5; also used by the bootstrap, tf_bootstrap.py)."""
    noise = y - t[0]
    eps = noise.copy()
    for coefficient, lag in zip(t[1:], noise_lags):
        eps[lag:] -= coefficient * noise[:-lag]
    return eps[START:]


def delta_method_se(g, theta: np.ndarray, covariance: np.ndarray) -> float:
    """The standard error of g(theta): sqrt(grad' Cov grad), the gradient by central differences."""
    grad = np.zeros(len(theta))
    for j in range(len(theta)):
        up, down = theta.copy(), theta.copy()
        up[j] += STEP
        down[j] -= STEP
        grad[j] = (g(up) - g(down)) / (2 * STEP)
    return float(np.sqrt(grad @ covariance @ grad))


def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """Stage 6 for every step, DK1 and DK2. The arguments are those of tf_step_1.run; the filter is read from
    tf_step_1, the chosen model and its covariance from tf_step_4."""
    if dataframe:
        from dataframe import building
        df = building.load_dataframe(dataframe, spec)
    filters = pd.read_csv(plot_dir / "tf_step_1" / "filter.csv")
    estimates = pd.read_csv(plot_dir / "tf_step_4" / "estimates.csv")
    covariances = pd.read_csv(plot_dir / "tf_step_4" / "covariance.csv")

    response_rows = []
    effect_rows = []
    crossval_rows = []

    for step in STEPS:
        for zone in ZONES:

            # ---------------------------------------------------------------
            # 1. DATA (as in stages 1 to 5)
            # ---------------------------------------------------------------
            hours = df[df["bidding_zone"] == zone].sort_values("datetime_utc").reset_index(drop=True)
            hours = hours[["datetime_utc", WIND, *SPREADS, *CALENDAR]].copy()
            hours[[WIND, *SPREADS]] = hours[[WIND, *SPREADS]].interpolate(method="linear", limit_area="inside")
            hours = hours.dropna().reset_index(drop=True)
            local = hours["datetime_utc"].dt.tz_convert(LOCAL)
            inside = (local >= pd.Timestamp(YEAR[0], tz=LOCAL)) & (local < pd.Timestamp(YEAR[1], tz=LOCAL))
            hours = hours[inside].reset_index(drop=True)

            # ---------------------------------------------------------------
            # 2. THE HOUR AND MONTH MEANS (from step 1 on; as in stages 2 to 5)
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

            # ---------------------------------------------------------------
            # 3. A USUAL SURPRISE: the standard deviation of alpha_t, the new part of the wind error (filter of
            #    stage 1)
            # ---------------------------------------------------------------
            f = filters[(filters["step"] == step) & (filters["zone"] == zone)]
            alpha = x - f.loc[f["lag"] == 0, "coefficient"].iloc[0]          # minus the constant c of the filter
            for lag, a in zip(f.loc[f["lag"] > 0, "lag"].astype(int), f.loc[f["lag"] > 0, "coefficient"]):
                alpha[lag:] -= a * x[:-lag]
            alpha_sd = float(alpha[int(f["lag"].max()):].std())

            for spread in SPREADS:
                y = hours[spread].to_numpy(float)
                model = estimates[(estimates["step"] == step) & (estimates["zone"] == zone)
                                  & (estimates["spread"] == spread)]
                b, r, s = int(model["b"].iloc[0]), int(model["r"].iloc[0]), int(model["s"].iloc[0])
                names = model["parameter"].tolist()
                theta = model["estimate"].to_numpy(float)
                mine = covariances[(covariances["step"] == step) & (covariances["zone"] == zone)
                                   & (covariances["spread"] == spread)]
                cov = mine.pivot(index="row", columns="column", values="covariance").loc[names, names].to_numpy()
                # where omega and delta sit in theta; omega_k is the response k hours after b (from step 4 on maybe
                # omega_24, one day after the wind error)
                omega_ks = [int(p.removeprefix("omega_")) for p in names if p.startswith("omega_")]
                omega_at = [names.index(f"omega_{k}") for k in omega_ks]
                delta_at = [names.index(f"delta_{k}") for k in range(1, r + 1)]
                # step 10 on: the lead, if chosen: where lead_1 (.. lead_2) sit in theta, k hours before the wind error
                lead_at = {k: names.index(f"lead_{k}") for k in (1, 2) if f"lead_{k}" in names}

                def numerator_of(t: np.ndarray) -> np.ndarray:
                    """omega(B) from B^0 up: omega_k at position k, zeros where the model has no coefficient."""
                    full = np.zeros(max(omega_ks) + 1)
                    full[omega_ks] = t[omega_at]
                    return full

                # -----------------------------------------------------------
                # 4. IMPULSE RESPONSE h_k and TOTAL EFFECT H(1), per 100 MW
                # -----------------------------------------------------------
                def h_of(t: np.ndarray) -> np.ndarray:
                    return PER * impulse_response(numerator_of(t), t[delta_at], b)

                def total_of(t: np.ndarray) -> float:   # omega(1) / delta(1), plus the lead where the model has it
                    return PER * (t[omega_at].sum() / (1 + t[delta_at].sum()) + sum(t[j] for j in lead_at.values()))

                h = h_of(theta)
                for k in sorted(lead_at, reverse=True):   # h_-2, h_-1: the spread k hours before the wind error
                    j = lead_at[k]
                    response_rows.append({"step": step, "zone": zone, "spread": spread, "k": -k,
                                          "h": PER * float(theta[j]), "se": PER * float(np.sqrt(cov[j, j]))})
                for k in range(H_SHOW + 1):
                    response_rows.append({"step": step, "zone": zone, "spread": spread, "k": k, "h": float(h[k]),
                                          "se": delta_method_se(lambda t: h_of(t)[k], theta, cov)})
                total, total_se = total_of(theta), delta_method_se(total_of, theta, cov)

                # -----------------------------------------------------------
                # 5. WITHOUT THE WIND ERROR: spread_t = c + N_t, the same noise lags, by the prediction error method
                # -----------------------------------------------------------
                value = dict(zip(names, theta))
                noise_lags = [int(p.removeprefix("phi_")) for p in names if p.startswith("phi_")]

                start = np.array([value["c"]] + [value[f"phi_{lag}"] for lag in noise_lags])
                without = least_squares(errors_without, start, args=(y, noise_lags), method="lm", x_scale="jac")
                ssr0 = float(without.fun @ without.fun)

                # The prediction errors of the model with the wind error (as in stage 5), and their sum of squares
                u = lfilter(numerator_of(theta), np.concatenate([[1.0], theta[delta_at]]),
                            np.concatenate([np.zeros(b), x[:len(x) - b]]))
                for k, j in lead_at.items():   # the lead, lead_k wind_(t+k), as in stages 4 and 5
                    u = u + theta[j] * np.concatenate([x[k:], np.zeros(k)])
                noise = y - value["c"] - u
                eps = noise.copy()
                for lag in noise_lags:
                    eps[lag:] -= value[f"phi_{lag}"] * noise[:-lag]
                eps = eps[START:]
                ssr1 = float(eps @ eps)
                # q: every response coefficient (with the lead, if the model has it)
                n_hours, n_params, q = len(eps), len(theta), len(omega_ks) + r + len(lead_at)
                f_stat = ((ssr0 - ssr1) / q) / (ssr1 / (n_hours - n_params))

                # -----------------------------------------------------------
                # 6. HOW MUCH IT EXPLAINS: the fall in the variance of the prediction errors
                # -----------------------------------------------------------
                sigma2_without, sigma2_with = ssr0 / n_hours, ssr1 / n_hours
                p_value = float(f_distribution.sf(f_stat, q, n_hours - n_params))
                effect_rows.append({"step": step, "zone": zone, "spread": spread, "b": b, "r": r, "s": s,
                                    "total": total, "total_se": total_se,
                                    "F": f_stat, "df1": q, "df2": n_hours - n_params, "p_value": p_value,
                                    "sigma2_without": sigma2_without, "sigma2_with": sigma2_with,
                                    "fall": 1 - sigma2_with / sigma2_without,
                                    "alpha_sd": alpha_sd, "hours": n_hours})
                print(f"  [step {step}, {zone}] {spread}: h_0 = {h[0]:+.2f} per 100 MW, H(1) = {total:+.2f}, "
                      f"F p = {p_value:.2g}, fall {100 * (1 - sigma2_with / sigma2_without):.2f} %")

                # -----------------------------------------------------------
                # 7. ON HOURS NOT USED FOR ESTIMATION (step 15 on; see the docstring)
                # -----------------------------------------------------------
                if not CROSS_VALIDATION[step]:
                    continue
                # the chosen model as stage 4 estimates it: the same parameters, the lead as its extra terms
                args = (b, r, s, noise_lags, bool(model["day"].iloc[0]), stage4.lead_lags(len(lead_at)))
                # the group of every hour START .. N-1: the first fold whose last day is at or after its day of month
                day_of_month = hours["datetime_utc"].dt.tz_convert(LOCAL).dt.day.to_numpy()[START:]
                fold_of = np.searchsorted([last for _, last in FOLDS], day_of_month, side="left")
                eps0_all = without.fun                     # the errors of both models estimated on all hours
                held1, held0 = np.zeros(n_hours), np.zeros(n_hours)   # each hour's errors from the fit without it
                for i, (first, last) in enumerate(FOLDS):
                    out_hours = fold_of == i
                    train = ~out_hours
                    # both models estimated on the other groups only (the hours left out stay in the series, as the
                    # past of the later hours), from the estimates on all hours
                    fit1 = least_squares(stage4.prediction_errors, theta, args=(x, y, *args, train), method="lm",
                                         x_scale="jac")
                    fit0 = least_squares(lambda t: errors_without(t, y, noise_lags)[train], without.x, method="lm",
                                         x_scale="jac")
                    held1[out_hours] = stage4.prediction_errors(fit1.x, x, y, *args)[out_hours]
                    held0[out_hours] = errors_without(fit0.x, y, noise_lags)[out_hours]
                    mse1, mse0 = np.mean(held1[out_hours] ** 2), np.mean(held0[out_hours] ** 2)
                    crossval_rows.append({"step": step, "zone": zone, "spread": spread, "fold": f"{first}-{last}",
                                          "hours": int(out_hours.sum()), "mse_without": mse0, "mse_with": mse1,
                                          "fall": 1 - mse1 / mse0, "f2": (mse0 - mse1) / mse1,
                                          "fall_all_hours": 1 - np.mean(eps[out_hours] ** 2)
                                          / np.mean(eps0_all[out_hours] ** 2),
                                          "total": total_of(fit1.x)})
                mse1, mse0 = np.mean(held1 ** 2), np.mean(held0 ** 2)      # pooled: every hour left out once
                crossval_rows.append({"step": step, "zone": zone, "spread": spread, "fold": "all", "hours": n_hours,
                                      "mse_without": mse0, "mse_with": mse1, "fall": 1 - mse1 / mse0,
                                      "f2": (mse0 - mse1) / mse1, "fall_all_hours": 1 - sigma2_with / sigma2_without,
                                      "total": total})
                folds_text = ", ".join(f"{100 * row['fall']:.2f}" for row in crossval_rows[-len(FOLDS) - 1:-1])
                print(f"      hours not used for estimation: fall {100 * (1 - mse1 / mse0):.2f} % (on all hours "
                      f"{100 * (1 - sigma2_with / sigma2_without):.2f} %); by group {folds_text} %")

    # -------------------------------------------------------------------
    # 8. SAVING
    # -------------------------------------------------------------------
    out = plot_dir / "tf_step_6"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(response_rows).to_csv(out / "response.csv", index=False)
    pd.DataFrame(effect_rows).to_csv(out / "effects.csv", index=False)
    pd.DataFrame(crossval_rows).to_csv(out / "crossval.csv", index=False)
