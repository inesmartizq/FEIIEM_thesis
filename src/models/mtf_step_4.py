"""
mtf_step_4.py — The multiple-input model, stage 4: estimation by the prediction error method (the "mtf_step_4" step of
main.py).

As stage 4 of the new model (tf_step_4.py), with several inputs (Madsen 2008, sections 8.5 and 8.6.3). Every
parameter is estimated together, so the response to each input is measured with the others held fixed:

    u_t   = sum_j [omega_j(B) / delta_j(B)] X^j_(t-b_j)  +  sum_j (lead^j_1 X^j_(t+1) + lead^j_2 X^j_(t+2))
    N_t   = spread_t - c - u_t
    eps_t = N_t - phi_1 N_(t-l1) - phi_2 N_(t-l2) - ...          minimise sum_(t >= START) eps_t^2

WHICH SHAPES
    The inputs of the step before keep the shape they had (the wind error that of step 16 on the page: the chosen
    model of the new model in its last step, b, r, s, omega_24, the lead). The input the step adds gets the candidates
    the wind error had in the last step of the new model: r = 0 or 1, s = 0 .. 3, with or without omega_24, and a lead
    of 0, 1 or 2 hours, 48 candidates, from its b of stage 2 (0 if none was read). BIC chooses among them, as in the new
    model. Every candidate is estimated with all the inputs, and the noise lags of stage 3.

THE PARAMETERS, in this order (theta; prediction_errors)
    c; for each input in turn omega_0 .. omega_s, (omega_24), delta_1 .. delta_r; phi_l1, phi_l2, ...; for each input in
    turn lead_1 (, lead_2); then any extra term gamma (input, k) X^input_(t-k) (the links of the bootstrap's check).
    With the wind error alone this is exactly the order of stage 4 of the new model, so the two give the same numbers.
    The names carry the input: "wind:omega_0", "demand:delta_1", "demand:lead_1"; "c" and "phi_l" belong to no input.

STANDARD ERRORS
    sigma^2 (J'J)^-1 (Madsen 6.4.3), and for every response coefficient the bracket of Theorem 9.6, as in the new model
    from step 6 on. The standard errors read are those of the bootstrap (mtf_bootstrap.py), as from step 13 on.

OUTPUT (plots/<name>/mtf_step_4/)
    candidates.csv  per zone, spread and candidate of the input added: b, r, s, day, lead, n, N, sigma^2, BIC, chosen
    model.csv       per zone, spread and input of the chosen model: b, r, s, day, lead
    estimates.csv   per zone, spread and parameter (with its input): the estimate, se, bracket, se with the memory left
    covariance.csv  per zone and spread: the covariance of the parameters
"""

import numpy as np
import pandas as pd
from scipy.optimize import least_squares
from scipy.signal import lfilter

from models import mtf_step_1 as stage1
from models import tf_step_4 as single4

FOLDERS = ["mtf_step_4"]

R_VALUES, S_VALUES = single4.R_VALUES, single4.S_VALUES        # r = 0, 1; s = 0 .. 3, as in the new model
DAY_TERM = (False, True)                                       # with or without omega_24
LEAD_TERM = (0, 1, 2)                                          # a lead of 0, 1 or 2 hours
DAY, START = single4.DAY, single4.START                        # 24; the errors are summed from hour 400 on


def prediction_errors(theta: np.ndarray, xs: list, y: np.ndarray, shapes: list, noise_lags: list, extra: tuple = (),
                      keep=None, parts: bool = False):
    """eps_t for t = START .. N-1 (see the docstring for the order of theta).
    xs      the inputs, one series each, in the order of shapes
    shapes  one dict per input: b, r, s, day, lead
    extra   extra terms (i, k): gamma X^i_(t-k), k < 0 a later hour (the links of the bootstrap's check)
    keep    a True/False mask over the hours START .. N-1: only those errors are returned (the hours left out stay in
            the series, as the past of the later ones); stage 6, the hours not used for estimation
    parts   instead of the errors, the mean c + u_t, the noise N_t and eps_t of every hour 0 .. N-1 (the bootstrap)"""
    c, at, u = theta[0], 1, 0.0
    for x, shape in zip(xs, shapes):            # the response to each input: omega_j(B) / delta_j(B) at delay b_j
        n_omega = shape["s"] + 1 + int(shape["day"])
        omega, delta = theta[at:at + n_omega], theta[at + n_omega:at + n_omega + shape["r"]]
        at += n_omega + shape["r"]
        delayed = np.concatenate([np.zeros(shape["b"]), x[:len(x) - shape["b"]]])
        u = u + lfilter(single4.numerator(omega, shape["b"], shape["day"]), np.concatenate([[1.0], delta]), delayed)
    phi = theta[at:at + len(noise_lags)]
    at += len(noise_lags)
    for x, shape in zip(xs, shapes):            # the leads: X^j_(t+1), X^j_(t+2)
        for k in range(1, shape["lead"] + 1):
            u = u + theta[at] * single4.shifted(x, -k)
            at += 1
    for i, k in extra:                          # the links (the bootstrap's check)
        u = u + theta[at] * single4.shifted(xs[i], k)
        at += 1
    noise = y - c - u
    eps = noise.copy()
    with np.errstate(over="ignore", invalid="ignore"):   # trial values with |delta| > 1 overflow; least_squares rejects them
        for coefficient, lag in zip(phi, noise_lags):
            eps[lag:] -= coefficient * noise[:-lag]
    if parts:
        return c + u, noise, eps
    eps = eps[START:]
    return eps if keep is None else eps[keep]


def parameter_names(names: list, shapes: list, noise_lags: list) -> list:
    """The names of theta, in its order: c; per input omega_k (k hours after b; omega_(24-b) for the day term) and
    delta_k; phi_l; per input lead_k. Each response name starts with its input."""
    out = ["c"]
    for name, shape in zip(names, shapes):
        out += [f"{name}:omega_{k}" for k in range(shape["s"] + 1)]
        out += [f"{name}:omega_{DAY - shape['b']}"] if shape["day"] else []
        out += [f"{name}:delta_{k}" for k in range(1, shape["r"] + 1)]
    out += [f"phi_{lag}" for lag in noise_lags]
    for name, shape in zip(names, shapes):
        out += [f"{name}:lead_{k}" for k in range(1, shape["lead"] + 1)]
    return out


def start_values(xs: list, y: np.ndarray, shapes: list, noise_start: np.ndarray) -> np.ndarray:
    """Starting values as in stage 4 of the new model: least squares of the spread on a constant, every input at the
    lags of its omega (b .. b+s, and 24 with the day term) and at its leads; delta = 0; the noise of stage 3."""
    lags = [list(range(sh["b"], sh["b"] + sh["s"] + 1)) + ([DAY] if sh["day"] else []) for sh in shapes]
    first = max(max(own) for own in lags)
    columns = [np.ones(len(y) - first)]
    for x, own in zip(xs, lags):
        columns += [single4.shifted(x, k)[first:] for k in own]
    for x, sh in zip(xs, shapes):
        columns += [single4.shifted(x, -k)[first:] for k in range(1, sh["lead"] + 1)]
    values, *_ = np.linalg.lstsq(np.column_stack(columns), y[first:], rcond=None)
    theta, at = [values[:1]], 1
    for own, sh in zip(lags, shapes):
        theta += [values[at:at + len(own)], np.zeros(sh["r"])]
        at += len(own)
    return np.concatenate(theta + [noise_start, values[at:]])


def layout(names: list) -> dict:
    """Where each kind of parameter sits in theta, from the parameter names: per input its omega, delta and lead
    positions; the noise positions; all response positions."""
    out = {"phi": [i for i, p in enumerate(names) if p.startswith("phi_")], "inputs": {}}
    for i, p in enumerate(names):
        if ":" in p:
            name, kind = p.split(":")
            own = out["inputs"].setdefault(name, {"omega": [], "delta": [], "lead": []})
            own[kind.split("_")[0]].append(i)
    out["response"] = [i for i, p in enumerate(names) if ":" in p]
    return out


def chosen_model(estimates: pd.DataFrame, models: pd.DataFrame, step: int, zone: str, spread: str,
                 model: str = "all") -> dict:
    """The chosen model of a step, zone and spread (and model: "all", or "<input> alone"; mtf_step_1.models_of), from
    estimates.csv and model.csv: the inputs, their shapes, the noise lags, the parameter names and estimates (for
    stages 5 and 6 and the bootstrap)."""
    mine = models[(models["step"] == step) & (models["zone"] == zone) & (models["spread"] == spread)
                  & (models["model"] == model)]
    est = estimates[(estimates["step"] == step) & (estimates["zone"] == zone) & (estimates["spread"] == spread)
                    & (estimates["model"] == model)]
    names = mine["input"].tolist()
    shapes = [{key: int(row[key]) for key in ("b", "r", "s", "day", "lead")} for _, row in mine.iterrows()]
    params = est["parameter"].tolist()
    return {"inputs": names, "shapes": shapes, "names": params, "theta": est["estimate"].to_numpy(float),
            "noise_lags": [int(p.removeprefix("phi_")) for p in params if p.startswith("phi_")],
            "layout": layout(params)}


def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """Stage 4 for every step, DK1 and DK2; b from mtf_step_2, the noise from mtf_step_3, the shapes of the inputs
    already in the model from the new model (tf_step_4, its last step) or from the step before."""
    if dataframe:
        df = stage1.load(dataframe, spec)
    shapes_read = pd.read_csv(plot_dir / "mtf_step_2" / "shape.csv")
    noise_models = pd.read_csv(plot_dir / "mtf_step_3" / "noise.csv")
    single = pd.read_csv(plot_dir / "tf_step_4" / "estimates.csv")       # the wind error's model of step 16

    candidate_rows, model_rows, estimate_rows, covariance_rows = [], [], [], []
    kept = {}                                   # (zone, spread) -> the shapes of the model with every input, by input
    for step in stage1.STEPS:
        for zone in stage1.ZONES:
            # 1. DATA AND MEANS (as every stage): the hours of the model with every input of the step, for every model
            hours, _, _ = stage1.analysis_hours(df, zone, [stage1.INPUTS[j] for j in stage1.STEP_INPUTS[step]]
                                                + stage1.SPREADS)
            for spread, (model, names) in [(s, m) for s in stage1.SPREADS for m in stage1.models_of(step)]:
                xs = [hours[stage1.INPUTS[j]].to_numpy(float) for j in names]
                new = names[-1]                 # the input this step adds (in a model with one input: that input)
                y = hours[spread].to_numpy(float)
                noise = noise_models[(noise_models["step"] == step) & (noise_models["zone"] == zone)
                                     & (noise_models["spread"] == spread) & (noise_models["model"] == model)]
                noise_lags = noise.loc[noise["lag"] > 0, "lag"].astype(int).tolist()
                noise_start = noise.loc[noise["lag"] > 0, "coefficient"].to_numpy(float)

                # ---------------------------------------------------------------
                # 2. THE SHAPES KEPT: in the model with every input, those of the step before; an input alone gets
                #    the candidates, as the input added does
                # ---------------------------------------------------------------
                if model != "all":
                    previous = {}
                elif step == stage1.STEPS[0]:   # the wind error as at the end of the new model (step 16 on the page)
                    w = single[(single["step"] == stage1.START_STEP) & (single["zone"] == zone)
                               & (single["spread"] == spread)].iloc[0]
                    previous = {"wind": {key: int(w[key]) for key in ("b", "r", "s", "day", "lead")}}
                else:
                    previous = kept[(zone, spread)]
                fixed = [previous[j] for j in names[:-1]]
                shape = shapes_read[(shapes_read["step"] == step) & (shapes_read["zone"] == zone)
                                    & (shapes_read["spread"] == spread) & (shapes_read["input"] == new)].iloc[0]
                b_new = 0 if pd.isna(shape["b"]) else int(shape["b"])

                # ---------------------------------------------------------------
                # 3. CANDIDATES for the input added, each estimated with all the inputs
                # ---------------------------------------------------------------
                fits = []
                for lead in LEAD_TERM:
                    for day in DAY_TERM:
                        for r in R_VALUES:
                            for s in S_VALUES:
                                shapes = fixed + [{"b": b_new, "r": r, "s": s, "day": int(day), "lead": lead}]
                                theta0 = start_values(xs, y, shapes, noise_start)
                                fit = least_squares(prediction_errors, theta0, args=(xs, y, shapes, noise_lags),
                                                    method="lm", x_scale="jac")
                                n_hours, n_params = len(fit.fun), len(theta0)
                                sigma2 = float(fit.fun @ fit.fun / n_hours)
                                fits.append({"shapes": shapes, "fit": fit, "hours": n_hours, "n_params": n_params,
                                             "sigma2": sigma2,
                                             "bic": n_hours * np.log(sigma2) + n_params * np.log(n_hours)})

                # ---------------------------------------------------------------
                # 4. THE CHOICE: the lowest BIC, its standard errors and brackets
                # ---------------------------------------------------------------
                best = min(fits, key=lambda f: f["bic"])
                chosen = best["shapes"]
                if model == "all":
                    kept[(zone, spread)] = dict(zip(names, chosen))
                head = {"step": step, "zone": zone, "spread": spread, "model": model}
                print(f"  [step {step}, {zone}] {spread}, {model}: {new} b = {b_new}, r = {chosen[-1]['r']}, "
                      f"s = {chosen[-1]['s']}, day = {chosen[-1]['day']}, lead = {chosen[-1]['lead']}")
                for f in fits:
                    sh = f["shapes"][-1]
                    candidate_rows.append({**head, "input": new, **sh, "n_params": f["n_params"], "hours": f["hours"],
                                           "sigma2": f["sigma2"], "bic": f["bic"], "converged": bool(f["fit"].success),
                                           "chosen": f is best})
                for name, sh in zip(names, chosen):
                    model_rows.append({**head, "input": name, **sh})
                fit = best["fit"]
                params = parameter_names(names, chosen, noise_lags)
                jacobian = fit.jac
                covariance = float(fit.fun @ fit.fun) / (best["hours"] - best["n_params"]) \
                    * np.linalg.inv(jacobian.T @ jacobian)
                brackets = {}
                for j in layout(params)["response"]:    # the bracket of every response coefficient, as in the new model
                    others = np.delete(jacobian, j, axis=1)
                    own = jacobian[:, j] - others @ np.linalg.lstsq(others, jacobian[:, j], rcond=None)[0]
                    brackets[j] = single4.bracket(own, fit.fun)
                for i, p in enumerate(params):
                    se = float(np.sqrt(covariance[i, i]))
                    estimate_rows.append({**head, "input": p.split(":")[0] if ":" in p else "", "parameter": p,
                                          "estimate": float(fit.x[i]), "se": se, "bracket": brackets.get(i, np.nan),
                                          "se_memory": se * np.sqrt(brackets[i]) if i in brackets else np.nan})
                    for j, other in enumerate(params):
                        covariance_rows.append({**head, "row": p, "column": other, "covariance": float(covariance[i, j])})
                print("      " + ", ".join(f"{params[j]} {100 * fit.x[j]:+.3f}" for j in layout(params)["response"])
                      + " (x100)")

    out = plot_dir / "mtf_step_4"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(candidate_rows).to_csv(out / "candidates.csv", index=False)
    pd.DataFrame(model_rows).to_csv(out / "model.csv", index=False)
    pd.DataFrame(estimate_rows).to_csv(out / "estimates.csv", index=False)
    pd.DataFrame(covariance_rows).to_csv(out / "covariance.csv", index=False)
