"""
mtf_step_6.py — The multiple-input model, stage 6: the effect of every input (the "mtf_step_6" step of main.py).

As stage 6 of the new model (tf_step_6.py), once for each input j (Madsen 2008, sections 8.1, 8.2, Example 8.1):

    h^j_k, H_j(1)    the impulse response to input j and its total effect, per 100 MW, with the lead where the model
                     has it (h^j_-1 = lead^j_1, ...); standard errors by the delta method from the covariance of stage 4
                     (the bands read are the bootstrap's, mtf_bootstrap.py)
    the F-test of input j (eq. 6.100): the model estimated once more without input j (the other inputs and the noise
                     lags as they are), F = [(S_-j - S) / q_j] / [S / (N - n)], q_j its response coefficients
    the fall of input j: 1 - S / S_-j, the share of what the model without j leaves unexplained that input j removes;
                     f^2_j = S_-j / S - 1, the relevance measure of the threshold proposed for the supervisor
    "all": the same without any input, spread_t = c + N_t, as the F-test of the new model

ON HOURS NOT USED FOR ESTIMATION (as step 16 of the new model)
    For each input j: the hours in four groups by the day of the month (days 1-7, 8-14, 15-21, 22-31); for each group the
    model and the model without input j estimated on the other three groups, their errors read on the group left out;
    the fall and f^2 on those hours, by group and pooled ("all", every hour left out once).

OUTPUT (plots/<name>/mtf_step_6/)
    response.csv  per zone, spread, input and hour k (from -lead): h_k and its standard error, per 100 MW
    effects.csv   per zone, spread and input (and "all"): H(1) and its standard error, the F-test, S without and with,
                  the fall, f^2, the standard deviation of alpha^j_t (a usual new error), the hours
    crossval.csv  per zone, spread, input and group of days left out (and "all"): the hours, MSE without and with the
                  input, the fall and f^2 on them, the fall on the same hours from the estimates on all hours, H_j(1) of
                  the fit without the group
"""

import numpy as np
import pandas as pd
from scipy.optimize import least_squares
from scipy.stats import f as f_distribution

from models import mtf_step_1 as stage1
from models import mtf_step_4 as stage4
from models import tf_step_4 as single4
from models import tf_step_6 as single6

FOLDERS = ["mtf_step_6"]
PER = 100.0
FOLDS = single6.FOLDS                    # days 1-7, 8-14, 15-21, 22-31, as in step 16 of the new model


def without_input(m: dict, xs: list, name: str) -> tuple:
    """The model without input `name`: its inputs, shapes and starting parameters (theta without the parameters of
    that input, in the order of prediction_errors)."""
    drop = set(sum(m["layout"]["inputs"][name].values(), []))
    keep = [i for i in range(len(m["theta"])) if i not in drop]
    others = [i for i, n in enumerate(m["inputs"]) if n != name]
    return [xs[i] for i in others], [m["shapes"][i] for i in others], m["theta"][keep]


def total_effect(theta: np.ndarray, own: dict) -> float:
    """H_j(1) per 100 MW: omega_j(1) / delta_j(1) plus the leads of input j."""
    return PER * (theta[own["omega"]].sum() / (1 + theta[own["delta"]].sum()) + theta[own["lead"]].sum())


def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """Stage 6 for every step, DK1 and DK2; the model and its covariance from mtf_step_4, the filters from mtf_step_1."""
    if dataframe:
        df = stage1.load(dataframe, spec)
    filters = pd.read_csv(plot_dir / "mtf_step_1" / "filter.csv")
    estimates = pd.read_csv(plot_dir / "mtf_step_4" / "estimates.csv")
    models = pd.read_csv(plot_dir / "mtf_step_4" / "model.csv")
    covariances = pd.read_csv(plot_dir / "mtf_step_4" / "covariance.csv")

    response_rows, effect_rows, crossval_rows = [], [], []
    for step in stage1.STEPS:
        for zone in stage1.ZONES:
            # the hours of the model with every input of the step, for every model of the step (models_of)
            hours, _, _ = stage1.analysis_hours(df, zone, [stage1.INPUTS[j] for j in stage1.STEP_INPUTS[step]]
                                                + stage1.SPREADS)
            day_of_month = hours["datetime_utc"].dt.tz_convert(stage1.LOCAL).dt.day.to_numpy()[stage4.START:]
            fold_of = np.searchsorted([last for _, last in FOLDS], day_of_month, side="left")
            for spread, (model, names) in [(s, m) for s in stage1.SPREADS for m in stage1.models_of(step)]:
                xs = [hours[stage1.INPUTS[j]].to_numpy(float) for j in names]
                y = hours[spread].to_numpy(float)
                m = stage4.chosen_model(estimates, models, step, zone, spread, model)
                theta = m["theta"]
                cov = (covariances[(covariances["step"] == step) & (covariances["zone"] == zone)
                                   & (covariances["spread"] == spread) & (covariances["model"] == model)]
                       .pivot(index="row", columns="column", values="covariance").loc[m["names"], m["names"]].to_numpy())
                eps = stage4.prediction_errors(theta, xs, y, m["shapes"], m["noise_lags"])
                s1, n_hours, n_params = float(eps @ eps), len(eps), len(theta)
                head = {"step": step, "zone": zone, "spread": spread, "model": model}

                for name, x, shape in zip(names, xs, m["shapes"]):
                    own = m["layout"]["inputs"][name]
                    # -----------------------------------------------------------
                    # 1. THE RESPONSE h^j_k and H_j(1), per 100 MW
                    # -----------------------------------------------------------
                    def h_of(t: np.ndarray) -> np.ndarray:   # omega_j(B), with omega_24 at B^(24 - b) where it is
                        numerator = single4.numerator(t[own["omega"]], shape["b"], bool(shape["day"]))
                        return PER * single6.impulse_response(numerator, t[own["delta"]], shape["b"])

                    h = h_of(theta)
                    for k in range(shape["lead"], 0, -1):            # the lead: h_-2, h_-1
                        j = own["lead"][k - 1]
                        response_rows.append({**head, "input": name, "k": -k, "h": PER * float(theta[j]),
                                              "se": PER * float(np.sqrt(cov[j, j]))})
                    for k in range(single6.H_SHOW + 1):
                        response_rows.append({**head, "input": name, "k": k, "h": float(h[k]),
                                              "se": single6.delta_method_se(lambda t: h_of(t)[k], theta, cov)})
                    total = total_effect(theta, own)
                    total_se = single6.delta_method_se(lambda t: total_effect(t, own), theta, cov)

                    # -----------------------------------------------------------
                    # 2. THE F-TEST OF INPUT j: the model without it, by the prediction error method
                    # -----------------------------------------------------------
                    xs_without, shapes_without, start = without_input(m, xs, name)
                    without = least_squares(stage4.prediction_errors, start,
                                            args=(xs_without, y, shapes_without, m["noise_lags"]),
                                            method="lm", x_scale="jac")
                    s0 = float(without.fun @ without.fun)
                    q = len(sum(own.values(), []))
                    f_stat = ((s0 - s1) / q) / (s1 / (n_hours - n_params))
                    # a usual new error of input j: the standard deviation of its white part (with the constant)
                    fz = filters[(filters["step"] == step) & (filters["zone"] == zone) & (filters["input"] == name)]
                    alpha = x - fz.loc[fz["lag"] == 0, "coefficient"].iloc[0]
                    for lag, a in zip(fz.loc[fz["lag"] > 0, "lag"].astype(int), fz.loc[fz["lag"] > 0, "coefficient"]):
                        alpha[lag:] -= a * x[:-lag]
                    alpha_sd = float(alpha[int(fz["lag"].max()):].std())
                    effect_rows.append({**head, "input": name, **shape, "total": total, "total_se": total_se,
                                        "F": f_stat, "df1": q, "df2": n_hours - n_params,
                                        "p_value": float(f_distribution.sf(f_stat, q, n_hours - n_params)),
                                        "ssr_without": s0, "ssr_with": s1, "fall": 1 - s1 / s0, "f2": s0 / s1 - 1,
                                        "alpha_sd": alpha_sd, "hours": n_hours})
                    print(f"  [step {step}, {zone}] {spread}, {model}, {name}: h_0 = {h[0]:+.2f}, H(1) = {total:+.2f} "
                          f"({total_se:.2f}) per 100 MW; F p = {effect_rows[-1]['p_value']:.2g}; "
                          f"fall {100 * (1 - s1 / s0):.2f} %")

                    # -----------------------------------------------------------
                    # 3. ON HOURS NOT USED FOR ESTIMATION, for input j
                    # -----------------------------------------------------------
                    held1, held0 = np.zeros(n_hours), np.zeros(n_hours)
                    for i, (first, last) in enumerate(FOLDS):
                        out_hours = fold_of == i
                        train = ~out_hours
                        fit1 = least_squares(stage4.prediction_errors, theta,
                                             args=(xs, y, m["shapes"], m["noise_lags"], (), train),
                                             method="lm", x_scale="jac")
                        fit0 = least_squares(stage4.prediction_errors, without.x,
                                             args=(xs_without, y, shapes_without, m["noise_lags"], (), train),
                                             method="lm", x_scale="jac")
                        held1[out_hours] = stage4.prediction_errors(fit1.x, xs, y, m["shapes"],
                                                                    m["noise_lags"])[out_hours]
                        held0[out_hours] = stage4.prediction_errors(fit0.x, xs_without, y, shapes_without,
                                                                    m["noise_lags"])[out_hours]
                        mse1, mse0 = np.mean(held1[out_hours] ** 2), np.mean(held0[out_hours] ** 2)
                        crossval_rows.append({**head, "input": name, "fold": f"{first}-{last}",
                                              "hours": int(out_hours.sum()), "mse_without": mse0, "mse_with": mse1,
                                              "fall": 1 - mse1 / mse0, "f2": (mse0 - mse1) / mse1,
                                              "fall_all_hours": 1 - np.mean(eps[out_hours] ** 2)
                                              / np.mean(without.fun[out_hours] ** 2),
                                              "total": total_effect(fit1.x, own)})
                    mse1, mse0 = np.mean(held1 ** 2), np.mean(held0 ** 2)
                    crossval_rows.append({**head, "input": name, "fold": "all", "hours": n_hours,
                                          "mse_without": mse0, "mse_with": mse1, "fall": 1 - mse1 / mse0,
                                          "f2": (mse0 - mse1) / mse1, "fall_all_hours": 1 - s1 / s0, "total": total})
                    print(f"      hours not used for estimation: fall {100 * (1 - mse1 / mse0):.2f} % (on all hours "
                          f"{100 * (1 - s1 / s0):.2f} %)")

                # -----------------------------------------------------------
                # 4. WITHOUT ANY INPUT: spread_t = c + N_t, the F-test of every response coefficient together (for a
                #    model with one input this is the F-test of that input, above)
                # -----------------------------------------------------------
                if len(names) == 1:
                    continue
                start = np.concatenate([[theta[0]], theta[m["layout"]["phi"]]])
                none = least_squares(single6.errors_without, start, args=(y, m["noise_lags"]), method="lm",
                                     x_scale="jac")
                s0 = float(none.fun @ none.fun)
                q = len(m["layout"]["response"])
                f_stat = ((s0 - s1) / q) / (s1 / (n_hours - n_params))
                effect_rows.append({**head, "input": "all", "F": f_stat, "df1": q, "df2": n_hours - n_params,
                                    "p_value": float(f_distribution.sf(f_stat, q, n_hours - n_params)),
                                    "ssr_without": s0, "ssr_with": s1, "fall": 1 - s1 / s0, "f2": s0 / s1 - 1,
                                    "hours": n_hours})

    out = plot_dir / "mtf_step_6"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(response_rows).to_csv(out / "response.csv", index=False)
    pd.DataFrame(effect_rows).to_csv(out / "effects.csv", index=False)
    pd.DataFrame(crossval_rows).to_csv(out / "crossval.csv", index=False)
