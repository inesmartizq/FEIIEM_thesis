"""
mtf_step_3.py — The multiple-input model, stage 3: the noise model (the "mtf_step_3" step of main.py).

As stage 3 of the new model (tf_step_3.py), with every input in the preliminary fit (Madsen 2008, sections 6.5 and
8.4 d). Adding an input takes part of the spread out of N_t, so its memory is measured again:

    1. A preliminary fit by least squares, with the shape of stage 2 for every input:
           spread_t = c + sum_j [w^j_(b_j) X^j_(t-b_j) + ... + w^j_(b_j+s_j) X^j_(t-b_j-s_j)] + N_t
       (an input without a shape read in stage 2 is left out of it, as in the new model). Its residuals estimate N_t.
    2. The candidate ARs of stage 3 of the new model in its last step (plain AR(p), and AR(p) with one or two days and
       one week back, with and without the hour before each whole day), on the same hours, compared by BIC.
    The lowest BIC is the noise model, the starting point of stage 4.

OUTPUT (plots/<name>/mtf_step_3/)
    preliminary.csv  per zone and spread: the preliminary estimates (c, and w_k per input), with their standard errors
    candidates.csv   per zone, spread and candidate: p, days, week, before, the number of parameters, sigma^2, BIC, chosen
    noise.csv        per zone and spread: the chosen AR, one row per coefficient (lag 0 = the constant)
    acf.csv          per zone, spread and series (N_t / eps_t): lag k, r(k), the band
"""

import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.tsa.ar_model import AutoReg
from statsmodels.tsa.stattools import acf

from models import mtf_step_1 as stage1
from models import tf_step_3 as single3

FOLDERS = ["mtf_step_3"]
NOISE_STEP = 15             # the noise candidates: those of stage 3 of the new model in its last step


def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """Stage 3 for every step, DK1 and DK2; the shapes are read from mtf_step_2."""
    if dataframe:
        df = stage1.load(dataframe, spec)
    shapes = pd.read_csv(plot_dir / "mtf_step_2" / "shape.csv")

    preliminary_rows, candidate_rows, noise_rows, acf_rows = [], [], [], []
    for step in stage1.STEPS:
        for zone in stage1.ZONES:
            # the hours of the model with every input of the step, for every model of the step (models_of)
            hours, _, _ = stage1.analysis_hours(df, zone, [stage1.INPUTS[j] for j in stage1.STEP_INPUTS[step]]
                                                + stage1.SPREADS)
            for spread, (model, names) in [(s, m) for s in stage1.SPREADS for m in stage1.models_of(step)]:
                y = hours[spread].to_numpy(float)
                head = {"step": step, "zone": zone, "spread": spread, "model": model}
                # -----------------------------------------------------------
                # 1. PRELIMINARY FIT: a constant and every input of the model at the lags of its shape
                # -----------------------------------------------------------
                terms = []                                       # (input, lag k)
                for name in names:
                    shape = shapes[(shapes["step"] == step) & (shapes["zone"] == zone) & (shapes["spread"] == spread)
                                   & (shapes["input"] == name)].iloc[0]
                    if not pd.isna(shape["b"]):
                        terms += [(name, k) for k in range(int(shape["b"]), int(shape["b"]) + int(shape["s"]) + 1)]
                first = max((k for _, k in terms), default=0)    # the first hours have no complete past
                columns = [np.ones(len(y) - first)]
                for name, k in terms:
                    x = hours[stage1.INPUTS[name]].to_numpy(float)
                    columns.append(x[first - k:len(x) - k])
                preliminary = sm.OLS(y[first:], np.column_stack(columns)).fit()
                for label, estimate, se in zip(["c"] + [f"{name}:w_{k}" for name, k in terms], preliminary.params,
                                               preliminary.bse):
                    preliminary_rows.append({**head, "parameter": label, "estimate": float(estimate), "se": float(se)})
                noise = np.asarray(preliminary.resid)

                # -----------------------------------------------------------
                # 2. CANDIDATES and the lowest BIC (the grid of stage 3 of the new model)
                # -----------------------------------------------------------
                grid = [(p, 0, False, False) for p in range(1, single3.PLAIN_MAX + 1)]
                grid += [(p, days, week, before) for p in single3.SEASONAL_P for days in single3.SEASONAL_DAYS
                         for week in single3.SEASONAL_WEEK for before in single3.BEFORE[NOISE_STEP]
                         if (days or week) and (days or not before)]
                fits = []
                for p, days, week, before in grid:
                    lags = single3.candidate_lags(p, days, week, before)
                    result = AutoReg(noise, lags=lags, trend="c", hold_back=single3.HOLD_BACK).fit()
                    n_hours, n_params, sigma2 = int(result.nobs), len(lags) + 1, float(result.sigma2)
                    fits.append({"p": p, "days": days, "week": week, "before": before, "lags": lags, "result": result,
                                 "hours": n_hours, "n_params": n_params, "sigma2": sigma2,
                                 "bic": n_hours * np.log(sigma2) + n_params * np.log(n_hours)})
                best = min(fits, key=lambda f: f["bic"])
                print(f"  [step {step}, {zone}] {spread}, {model}: noise p = {best['p']}, days = {best['days']}, "
                      f"week = {best['week']}, before = {best['before']} ({len(best['lags'])} lags)")
                for f in fits:
                    candidate_rows.append({**head, "p": f["p"], "days": f["days"], "week": int(f["week"]),
                                           "before": int(f["before"]), "lags": len(f["lags"]), "n_params": f["n_params"],
                                           "hours": f["hours"], "sigma2": f["sigma2"], "bic": f["bic"],
                                           "chosen": f is best})
                for lag, coefficient in zip([0] + best["lags"], np.asarray(best["result"].params)):
                    noise_rows.append({**head, "p": best["p"], "days": best["days"], "week": int(best["week"]),
                                       "before": int(best["before"]), "lag": lag, "coefficient": float(coefficient)})
                eps = np.asarray(best["result"].resid)
                for series_name, series in [("noise", noise[single3.HOLD_BACK:]), ("eps", eps)]:
                    r = acf(series, nlags=single3.ACF_LAGS, fft=True)
                    for k in range(1, single3.ACF_LAGS + 1):
                        acf_rows.append({**head, "series": series_name, "k": k, "r": float(r[k]),
                                         "band": 2 / np.sqrt(len(series))})

    out = plot_dir / "mtf_step_3"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(preliminary_rows).to_csv(out / "preliminary.csv", index=False)
    pd.DataFrame(candidate_rows).to_csv(out / "candidates.csv", index=False)
    pd.DataFrame(noise_rows).to_csv(out / "noise.csv", index=False)
    pd.DataFrame(acf_rows).to_csv(out / "acf.csv", index=False)
