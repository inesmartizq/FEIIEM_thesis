"""
mtf_step_2.py — The multiple-input model, stage 2: the shape of the response to every input (the "mtf_step_2" step of
main.py).

As stage 2 of the new model (tf_step_2.py), once for each input j (Madsen 2008, sections 8.4 and 8.5.1):

    alpha^j_t = pi_j(B) X^j_t        the white part of input j (its filter from stage 1)
    beta^j_t  = pi_j(B) Y_t          the spread through the same filter
    r_j(k)    = corr(alpha^j_t, beta^j_(t+k)),  h^j_k = r_j(k) s_beta / s_alpha

The other inputs stay in the spread. They are nearly uncorrelated with input j (stage 1, inputs.csv), so they only add
noise to r_j(k), and its band +-2/sqrt(N) holds; the bracket of Theorem 9.6 after the filter checks it, as in the new
model. b_j and s_j are read from the significant lags at k = 0 .. 5, with the same rule: b_j the first, s_j the last
minus b_j; none, no response read (stage 4 then starts from b_j = 0).

THE CHECK: DOES THE SPREAD MOVE BEFORE INPUT j? (as in the new model)
    Q_j = N sum r_j(k)^2 at k = -24 .. -1, chi-square(24); and beyond a lead of one or two hours (k = -24 .. -2, 23 df;
    k = -24 .. -3, 22 df), for the input whose model in stage 4 holds a lead. For the demand error this is the test of
    price-responsive demand: if the spread moves the demand error, the spread comes first. The same-hour link (k = 0)
    cannot be told apart from a response, here as for the wind error.

WHAT THIS FILE DOES (for every step; for DK1 and DK2, each spread and each input)
    1. Data and means    as stage 1 (mtf_step_1.analysis_hours)
    2. Filtering         alpha^j_t and beta^j_t with the filter of input j
    3. Cross-correlation r_j(k), k = -48 .. 48, and h^j_k
    4. The shape         b_j, s_j; the tests at the negative lags; the brackets before and after the filter
    5. Saving

OUTPUT (plots/<name>/mtf_step_2/)
    ccf.csv    per zone, spread, input and lag k = -48 .. 48: r_j(k), the band
    shape.csv  per zone, spread and input: the significant lags, b, s, the tests at the negative lags (all, beyond one
               and beyond two hours of lead), the brackets before and after the filter
"""

import numpy as np
import pandas as pd
from scipy.stats import chi2

from models import mtf_step_1 as stage1
from models import tf_step_2 as single2

FOLDERS = ["mtf_step_2"]

CCF_LAGS = 48               # as stage 2 of the new model
READ_LAGS = 6               # b and s from k = 0 .. 5
IDENT_LAGS = 24             # the significant lags listed for the page: k = 0 .. 24
NEGATIVE_LAGS = 24          # the test at the negative lags


def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """Stage 2 for every step, DK1 and DK2; the filters are read from mtf_step_1."""
    if dataframe:
        df = stage1.load(dataframe, spec)
    filters = pd.read_csv(plot_dir / "mtf_step_1" / "filter.csv")

    ccf_rows, shape_rows = [], []
    for step in stage1.STEPS:
        names = stage1.STEP_INPUTS[step]
        for zone in stage1.ZONES:
            # 1. DATA AND MEANS
            hours, _, _ = stage1.analysis_hours(df, zone, [stage1.INPUTS[j] for j in names] + stage1.SPREADS)
            for name in names:
                # -----------------------------------------------------------
                # 2. FILTERING: pi_j(B) on input j and on each spread (without the constant), from the first hour with
                #    a complete past, as stage 2 of the new model
                # -----------------------------------------------------------
                f = filters[(filters["step"] == step) & (filters["zone"] == zone) & (filters["input"] == name)
                            & (filters["lag"] > 0)]
                lags, a = f["lag"].to_numpy(int), f["coefficient"].to_numpy(float)
                first = lags.max()

                def prewhiten(series: np.ndarray) -> np.ndarray:
                    out = series[first:].copy()
                    for lag, coef in zip(lags, a):
                        out -= coef * series[first - lag:len(series) - lag]
                    return out

                x = hours[stage1.INPUTS[name]].to_numpy(float)
                alpha = prewhiten(x)
                n = len(alpha)
                band = 2 / np.sqrt(n)
                for spread in stage1.SPREADS:
                    y = hours[spread].to_numpy(float)
                    beta = prewhiten(y)
                    # -------------------------------------------------------
                    # 3. CROSS-CORRELATION r_j(k) = corr(alpha^j_t, beta^j_(t+k))
                    # -------------------------------------------------------
                    r = stage1.cross_correlation(alpha, beta, range(-CCF_LAGS, CCF_LAGS + 1))
                    for k, value in r.items():
                        ccf_rows.append({"step": step, "zone": zone, "spread": spread, "input": name, "k": k,
                                         "r": value, "band": band})
                    # -------------------------------------------------------
                    # 4. THE SHAPE and the tests at the negative lags
                    # -------------------------------------------------------
                    significant = [k for k in range(IDENT_LAGS + 1) if abs(r[k]) > band]
                    early = [k for k in significant if k < READ_LAGS]
                    b, s = (early[0], early[-1] - early[0]) if early else (None, None)
                    q = {beyond: n * sum(r[k] ** 2 for k in range(-NEGATIVE_LAGS, -beyond)) for beyond in (0, 1, 2)}
                    shape_rows.append({
                        "step": step, "zone": zone, "spread": spread, "input": name, "hours": n, "band": band,
                        "significant": " ".join(str(k) for k in significant), "b": b, "s": s,
                        "negative_outside": sum(abs(r[k]) > band for k in range(-NEGATIVE_LAGS, 0)),
                        "q_negative": q[0], "p_negative": float(chi2.sf(q[0], NEGATIVE_LAGS)),
                        "q_negative_beyond": q[1], "p_negative_beyond": float(chi2.sf(q[1], NEGATIVE_LAGS - 1)),
                        "q_negative_beyond_2": q[2], "p_negative_beyond_2": float(chi2.sf(q[2], NEGATIVE_LAGS - 2)),
                        "bracket_before": single2.bracket(x, y), "bracket_after": single2.bracket(alpha, beta)})
                    print(f"  [step {step}, {zone}] {spread}, {name}: significant {significant[:8]}; b = {b}, s = {s}; "
                          f"negative lags p = {chi2.sf(q[0], NEGATIVE_LAGS):.3g}; bracket after the filter "
                          f"{shape_rows[-1]['bracket_after']:.3f}")

    # 5. SAVING
    out = plot_dir / "mtf_step_2"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(ccf_rows).to_csv(out / "ccf.csv", index=False)
    pd.DataFrame(shape_rows).to_csv(out / "shape.csv", index=False)
