"""
mtf_step_5.py — The multiple-input model, stage 5: model checking (the "mtf_step_5" step of main.py).

As stage 5 of the new model (tf_step_5.py), the checks of what the model leaves, the prediction errors eps_t (Madsen
2008, section 8.7), now for every input (eqs. 8.64 and 8.65):

    white          the Ljung-Box test of eps_t, m = 24, 48, 168, with m minus the noise coefficients within 1..m df
    for each input j, with alpha^j_t its white part (the filter of stage 1, without the constant):
    after          Q+_j = N sum_(k=0..24) r_j(k)^2, chi-square(25 - n_omega_j - r_j): the shape of the response to j
    before         Q-_j = N sum_(k=1..24) r_j(-k)^2, chi-square(24 - lead_j): the open loop for input j
    with r_j(k) = corr(alpha^j_t, eps_(t+k)). The p-values read on the page are those of the bootstrap
    (mtf_bootstrap.py), as from step 15 on; the table ones are kept next to them.

OUTPUT (plots/<name>/mtf_step_5/)
    checks.csv  per zone, spread and test (whiteness m; input j after / before): Q, df, p, the largest r and its lag
    acf.csv     per zone and spread: r(k) of eps_t, k = 1 .. 168, the band
    ccf.csv     per zone, spread and input: r_j(k), k = -48 .. 48, the band
"""

import numpy as np
import pandas as pd
from scipy.stats import chi2
from statsmodels.stats.diagnostic import acorr_ljungbox
from statsmodels.tsa.stattools import acf

from models import mtf_step_1 as stage1
from models import mtf_step_4 as stage4

FOLDERS = ["mtf_step_5"]
ACF_LAGS, LJUNG_BOX = 168, [24, 48, 168]    # as in the new model
CCF_LAGS, INPUT_LAGS = 48, 24


def white_part(x: np.ndarray, filters: pd.DataFrame, step: int, zone: str, name: str) -> np.ndarray:
    """alpha^j_t of input j for every hour (the filter of stage 1 without its constant), as stage 5 of the new model;
    the first hours, without a complete past, are not used (the errors start at hour START)."""
    f = filters[(filters["step"] == step) & (filters["zone"] == zone) & (filters["input"] == name)
                & (filters["lag"] > 0)]
    alpha = x.copy()
    for lag, a in zip(f["lag"].astype(int), f["coefficient"]):
        alpha[lag:] -= a * x[:-lag]
    return alpha


def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """Stage 5 for every step, DK1 and DK2; the model from mtf_step_4, the filters from mtf_step_1."""
    if dataframe:
        df = stage1.load(dataframe, spec)
    filters = pd.read_csv(plot_dir / "mtf_step_1" / "filter.csv")
    estimates = pd.read_csv(plot_dir / "mtf_step_4" / "estimates.csv")
    models = pd.read_csv(plot_dir / "mtf_step_4" / "model.csv")

    check_rows, acf_rows, ccf_rows = [], [], []
    for step in stage1.STEPS:
        for zone in stage1.ZONES:
            # the hours of the model with every input of the step, for every model of the step (models_of)
            hours, _, _ = stage1.analysis_hours(df, zone, [stage1.INPUTS[j] for j in stage1.STEP_INPUTS[step]]
                                                + stage1.SPREADS)
            for spread, (model, names) in [(s, m) for s in stage1.SPREADS for m in stage1.models_of(step)]:
                xs = [hours[stage1.INPUTS[j]].to_numpy(float) for j in names]
                y = hours[spread].to_numpy(float)
                m = stage4.chosen_model(estimates, models, step, zone, spread, model)
                eps = stage4.prediction_errors(m["theta"], xs, y, m["shapes"], m["noise_lags"])
                n = len(eps)
                band = 2 / np.sqrt(n)
                head = {"step": step, "zone": zone, "spread": spread, "model": model}

                # 1. WHITENESS of eps_t
                r_ee = acf(eps, nlags=ACF_LAGS, fft=True)
                for k in range(1, ACF_LAGS + 1):
                    acf_rows.append({**head, "k": k, "r": float(r_ee[k]), "band": band})
                for lags_m in LJUNG_BOX:
                    used = sum(1 for lag in m["noise_lags"] if lag <= lags_m)
                    test = acorr_ljungbox(eps, lags=[lags_m], model_df=used, return_df=True)
                    largest = 1 + int(np.argmax(np.abs(r_ee[1:lags_m + 1])))
                    check_rows.append({**head, "input": "", "test": "whiteness", "m": lags_m,
                                       "Q": float(test["lb_stat"].iloc[0]), "df": lags_m - used,
                                       "p_value": float(test["lb_pvalue"].iloc[0]), "largest_r": float(r_ee[largest]),
                                       "largest_k": largest, "band": band})

                # 2. EACH INPUT: the errors against its white part, after it and before it
                for name, x, shape in zip(names, xs, m["shapes"]):
                    alpha = white_part(x, filters, step, zone, name)[stage4.START:]
                    r = stage1.cross_correlation(alpha, eps, range(-CCF_LAGS, CCF_LAGS + 1))
                    for k, value in r.items():
                        ccf_rows.append({**head, "input": name, "k": k, "r": value, "band": band})
                    n_omega = shape["s"] + 1 + shape["day"]
                    for test_name, ks, df_q in [("after", range(0, INPUT_LAGS + 1), INPUT_LAGS + 1 - n_omega - shape["r"]),
                                                ("before", range(-INPUT_LAGS, 0), INPUT_LAGS - shape["lead"])]:
                        q = n * sum(r[k] ** 2 for k in ks)
                        largest = max(ks, key=lambda k: abs(r[k]))
                        check_rows.append({**head, "input": name, "test": test_name, "m": INPUT_LAGS, "Q": q,
                                           "df": df_q, "p_value": float(chi2.sf(q, df_q)), "largest_r": r[largest],
                                           "largest_k": largest, "band": band})
                lb = min(row["p_value"] for row in check_rows[-(len(LJUNG_BOX) + 2 * len(names)):][:len(LJUNG_BOX)])
                tests = ", ".join(f"{row['input']} {row['test']} p {row['p_value']:.3g}"
                                  for row in check_rows[-2 * len(names):])
                print(f"  [step {step}, {zone}] {spread}, {model}: whiteness p {lb:.2g}; {tests}")

    out = plot_dir / "mtf_step_5"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(check_rows).to_csv(out / "checks.csv", index=False)
    pd.DataFrame(acf_rows).to_csv(out / "acf.csv", index=False)
    pd.DataFrame(ccf_rows).to_csv(out / "ccf.csv", index=False)
