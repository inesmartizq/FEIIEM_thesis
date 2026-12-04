"""
vol_errors.py — The variability of the spreads, step 21 on the page (code step 20): does a large wind forecast error
make the spread less predictable? (the "vol_errors" step of main.py)

THE QUESTION (Part 5 of the dashboard)
    The models of Parts 3 and 4 measure how the wind forecast error moves the spread on average. A forecast error could
    also leave the average almost as it is and still make the spread more variable. Here: is the part of the spread that
    the model cannot predict, its prediction error eps_t, larger in hours with a larger wind forecast error?

THE DATA
    eps_t, t = START .. N-1: the prediction errors of the wind error's model, step 16 (the wind error alone: its model
    is readable for ID-BAL in DK2), from the multiple-input files (mtf_step_4, step 18, "wind alone": the same model on
    the hours of the model with every input). As a check, the same for the model of step 18 with every input ("all").
    X_t: the wind forecast error as it is (MW, forecast minus actual), split at zero by its sign:
        X+_t = max(X_t, 0)   less wind than forecast: the system short
        X-_t = max(-X_t, 0)  more wind than forecast: the system long
    The split uses the error as it is, not after its hour and month means: in DK1 the error is -366 MW on average, so
    after its means a quarter of the hours with more wind than forecast would count as "less" (corrected 2 December
    2026). The hour and month means enter the regressions as controls instead (the dummies below).

1. THE CHECK FIRST: DO THE ERRORS AVERAGE ZERO WHATEVER THE WIND ERROR?
    If the model missed a response that grows more than in proportion (a non-linear effect, the parked Stage 4 of the
    plan), the errors would be off on average in the hours with the largest wind errors, and their size would grow
    there for that reason, not because the spread is more variable. So the hours are split into ten groups by X_t (its
    deciles), and eps_t is regressed on the group dummies with the hour and month dummies; the F-test asks whether every
    group averages the same. If it fails, a part of what follows may be a missed non-linear mean.

2. THE SIZE OF THE ERRORS
    |eps_t| = g_0 + (hour and month dummies) + g+ X+_t + g- X-_t + v_t      (least squares; the Glejser regression)
    g+ and g-, per 100 MW of wind error: how many EUR/MWh larger a typical unpredicted spread is, for a shortfall and for
    a surplus of wind. Also shown relative to the average |eps_t|. The F-test: g+ = g- = 0.

THE YARDSTICK: THE BLOCK WILD BOOTSTRAP, as from step 13 on (tf_bootstrap.py)
    |eps_t| has heavy tails and clusters in time, so the table's p-values do not hold. Every test and band comes from
    999 draws: weeks of the regression's residuals with random signs (Rademacher), added to the fitted values of the
    model under test (for the bands: the full regression; for the p-values: the regression without the terms tested),
    and the regression estimated again. p = (1 + #{F* >= F}) / (B + 1).

THE GROUPS FOR THE PAGE (by decile of X_t): the hours, the average X_t, the average eps_t, the average |eps_t|, and
    the standard deviation of eps_t.

OUTPUT (plots/<name>/vol_errors/)
    bins.csv          per zone, spread, model and group: the groups above
    tests.csv         per zone, spread, model and test (mean by group; size): F, df, p of the table and the bootstrap
    coefficients.csv  per zone, spread, model and term (X+, X-): g per 100 MW, its bootstrap band, the average |eps_t|
"""

import numpy as np
import pandas as pd
from scipy.stats import f as f_distribution

from models import mtf_step_1 as multi1
from models import mtf_step_4 as multi4
from models import tf_bootstrap as single_boot

FOLDERS = ["vol_errors"]
STEP = 20                    # code numbering: step 21 on the page
MODEL_STEP = 18              # the models whose errors are used (mtf_step_4, step 19 on the page: the same models)
MODELS = {"wind alone": "the wind error alone (step 16)", "all": "every input (step 18)"}
GROUPS = 10                  # the groups of the check: deciles of X_t
DRAWS = 999
SEED = 20261204
PER = 100.0
START = multi4.START


def design(hours: pd.DataFrame, at: slice) -> np.ndarray:
    """A constant and the hour and month dummies (00:00 and the first month left out) of the hours at."""
    dummies = pd.concat([pd.get_dummies(hours[col].astype(int), prefix=col, drop_first=True, dtype=float)
                         for col in multi1.CALENDAR], axis=1).to_numpy()[at]
    return np.column_stack([np.ones(len(dummies)), dummies])


def ftest(y: np.ndarray, base: np.ndarray, extra: np.ndarray, rng: np.random.Generator, draws: int = DRAWS) -> dict:
    """y on base and extra by least squares; the F-test of the extra terms (all zero), its p-value from the table and
    from the block wild bootstrap under H0 (y on base alone), and the bootstrap band of every extra coefficient (draws
    of the full regression)."""
    full = np.column_stack([base, extra])
    n, n_full, q = len(y), full.shape[1], extra.shape[1]

    def fit(X: np.ndarray, target: np.ndarray):
        beta, *_ = np.linalg.lstsq(X, target, rcond=None)
        resid = target - X @ beta
        return beta, resid, float(resid @ resid)

    beta1, resid1, s1 = fit(full, y)
    beta0, resid0, s0 = fit(base, y)
    f_data = ((s0 - s1) / q) / (s1 / (n - n_full))
    fitted0, fitted1 = base @ beta0, full @ beta1
    f_draws, beta_draws = [], []
    for _ in range(draws):
        w = single_boot.signs(n, rng)
        y0 = fitted0 + w * resid0                       # H0: the extra terms do nothing
        f_draws.append((lambda a, b: ((a - b) / q) / (b / (n - n_full)))(fit(base, y0)[2], fit(full, y0)[2]))
        y1 = fitted1 + w * resid1                       # the full regression, for the bands
        beta_draws.append(fit(full, y1)[0][-q:])
    f_draws, beta_draws = np.array(f_draws), np.array(beta_draws)
    return {"beta": beta1[-q:], "F": f_data, "df1": q, "df2": n - n_full,
            "p_table": float(f_distribution.sf(f_data, q, n - n_full)),
            "p_bootstrap": float((1 + (f_draws >= f_data).sum()) / (draws + 1)),
            "low": np.quantile(beta_draws, 0.025, axis=0), "high": np.quantile(beta_draws, 0.975, axis=0),
            "se_bootstrap": beta_draws.std(axis=0, ddof=1)}


def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """Step 21 on the page, DK1 and DK2, DA-ID and ID-BAL; the models from mtf_step_4 (step 18 in code)."""
    if dataframe:
        df = multi1.load(dataframe, spec)
    estimates = pd.read_csv(plot_dir / "mtf_step_4" / "estimates.csv")
    models = pd.read_csv(plot_dir / "mtf_step_4" / "model.csv")
    names = multi1.STEP_INPUTS[MODEL_STEP]

    bin_rows, test_rows, coefficient_rows = [], [], []
    for zone in multi1.ZONES:
        # the hours of the model with every input of that step, as the models were estimated on; the wind error as it
        # is (raw: before its hour and month means), for its sign
        hours, raw, _ = multi1.analysis_hours(df, zone, [multi1.INPUTS[j] for j in names] + multi1.SPREADS)
        kept = slice(START, None)
        x = raw[multi1.INPUTS["wind"]][kept]
        x_plus, x_minus = np.maximum(x, 0.0), np.maximum(-x, 0.0)
        base = design(hours, kept)
        edges = np.quantile(x, np.linspace(0, 1, GROUPS + 1))
        group = np.clip(np.searchsorted(edges, x, side="right") - 1, 0, GROUPS - 1)
        group_dummies = np.column_stack([(group == g).astype(float) for g in range(1, GROUPS)])
        for spread in multi1.SPREADS:
            y = hours[spread].to_numpy(float)
            for index, model in enumerate(MODELS):
                m = multi4.chosen_model(estimates, models, MODEL_STEP, zone, spread, model)
                xs = [hours[multi1.INPUTS[j]].to_numpy(float) for j in m["inputs"]]
                eps = multi4.prediction_errors(m["theta"], xs, y, m["shapes"], m["noise_lags"])
                head = {"step": STEP, "zone": zone, "spread": spread, "model": model}
                rng = np.random.default_rng([SEED, multi1.ZONES.index(zone), multi1.SPREADS.index(spread), index])

                # the groups, for the page
                for g in range(GROUPS):
                    inside = group == g
                    bin_rows.append({**head, "group": g + 1, "hours": int(inside.sum()),
                                     "x_low": float(edges[g]), "x_high": float(edges[g + 1]),
                                     "x_mean": float(x[inside].mean()), "eps_mean": float(eps[inside].mean()),
                                     "abs_mean": float(np.abs(eps[inside]).mean()), "eps_sd": float(eps[inside].std())})
                # 1. the check: does eps_t average the same in every group?
                check = ftest(eps, base, group_dummies, rng)
                test_rows.append({**head, "test": "mean by group", **{k: check[k] for k in
                                  ("F", "df1", "df2", "p_table", "p_bootstrap")}, "draws": DRAWS})
                # 2. the size of the errors against the size of the wind error, by its sign
                size = ftest(np.abs(eps), base, np.column_stack([x_plus, x_minus]) / PER, rng)
                test_rows.append({**head, "test": "size", **{k: size[k] for k in
                                  ("F", "df1", "df2", "p_table", "p_bootstrap")}, "draws": DRAWS})
                mean_abs = float(np.abs(eps).mean())
                for j, term in enumerate(["less wind than forecast", "more wind than forecast"]):
                    coefficient_rows.append({**head, "term": term, "estimate": float(size["beta"][j]),
                                             "se_bootstrap": float(size["se_bootstrap"][j]),
                                             "low": float(size["low"][j]), "high": float(size["high"][j]),
                                             "mean_abs": mean_abs, "relative": float(size["beta"][j]) / mean_abs})
                print(f"  [step {STEP}, {zone}] {spread}, {model}: errors by group p {check['p_bootstrap']:.3g}; "
                      f"size {100 * size['beta'][0] / mean_abs:+.1f} % (short) and {100 * size['beta'][1] / mean_abs:+.1f} "
                      f"% (long) of |eps| {mean_abs:.1f} per 100 MW, p {size['p_bootstrap']:.3g}")

    out = plot_dir / "vol_errors"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(bin_rows).to_csv(out / "bins.csv", index=False)
    pd.DataFrame(test_rows).to_csv(out / "tests.csv", index=False)
    pd.DataFrame(coefficient_rows).to_csv(out / "coefficients.csv", index=False)
