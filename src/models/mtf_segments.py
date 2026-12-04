"""
mtf_segments.py — The multiple-input model, step 20 on the page (code step 19): the market redesign (the "mtf_segments"
step of main.py).

THE QUESTION
    Did the rule changes of 2025 change the effect of the wind forecast error on the spreads? The analysis year has three
    segments, one per set of balancing rules (Choosing the model, section 4; tf_step_4.SEGMENTS):
        A  19 March - 1 June 2025      the imbalance price with aFRR, the 15-minute intraday market
        B  2 June - 30 September 2025  the mFRR deadband
        C  1 October 2025 - 18 March 2026   the 15-minute day-ahead market
    The same comparison was made with the wind error alone (the new model, steps 10 and 13): no segment differed once the
    bootstrap judged the F-tests. Here it is made on the model of step 18, with the demand and solar errors held fixed.

THE MODEL (the model of step 18, with segments; as section 7 of tf_step_4.py, step 10 of the new model)
    spread_t = c_g + [omega_G(B) / delta_G(B)] wind_(t-b) (+ its lead) + the demand response + the solar response + N_t,
    N_t = phi_g,1 N_(t-l1) + ... + eps_t,    g the segment of hour t, G the group of g
    - the wind response has its own value in each group of segments (SEGMENT_FITS: separate, shared, A = B, B = C), with
      the shape of step 18 (b, r, s, omega_24, the lead);
    - the demand and solar responses are shared by the whole year (one value each, the shapes of step 18). They are not
      relevant (f^2 at most 0.007), the same-hour demand coefficient is not read as a response (question 20), the solar
      segments are its seasons (B holds most of the sun), and the solar response of ID-BAL in DK2 cannot be read
      (question 21), so segments of theirs could not be read either;
    - each segment has its own constant c_g, its own daily pattern (the series minus the means of their own segment:
      tf_step_4.segment_series) and its own noise coefficients phi_g, as in step 10;
    - every hour is weighted by 1 / sigma_g, the standard deviation of the errors of its segment (from an unweighted fit
      with separate responses), so that each hour counts the same whichever segment it is in (weighted least squares).

THE TESTS (Madsen eq. 6.100, with the yardstick of the bootstrap, as from step 13 on)
    F = [(S_restricted - S_separate) / q] / [S_separate / (N - n)] for A = B = C (shared), A = B and B = C; the p-value of
    the F table and of the block wild bootstrap: the restricted fit is the data generator (its noise model per segment),
    every draw estimates both fits again, p = (1 + #{F* >= F}) / (B + 1).

    As for every result, a zone and spread whose model cannot be read (step 18: ID-BAL in both zones) has its segment
    results shown, not read.

OUTPUT (plots/<name>/mtf_segments/)
    segment_tests.csv  per zone, spread and comparison: F, df, the p-value of the table and of the bootstrap, the draws
    segments.csv       per zone, spread, segment (A, B, C, or pooled) and wind coefficient: the estimate and its standard
                       error, sigma_g, the hours
"""

import os
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np
import pandas as pd
from scipy.optimize import least_squares
from scipy.signal import lfilter
from scipy.stats import f as f_distribution

from models import mtf_step_1 as stage1
from models import mtf_step_4 as stage4
from models import tf_bootstrap as single_boot
from models import tf_step_4 as single4

FOLDERS = ["mtf_segments"]
SEGMENTS, SEGMENT_FITS = single4.SEGMENTS, single4.SEGMENT_FITS     # A, B, C; separate / shared / A = B / B = C
COMPARISONS = {"A = B = C": "shared", "A = B": "A = B", "B = C": "B = C"}
STEPS = [19]                 # the steps (code numbering) with the segment comparison: step 20 on the page
SEGMENTED = "wind"           # the input whose response gets its own value per segment; the others are shared
DRAWS = 999
SEED = 20261203
WORKERS = 6
START = stage4.START
PER = 100.0


def block_of(theta: np.ndarray, own: dict) -> np.ndarray:
    """The response of one input of the chosen model, in the order omega .., delta .., lead .."""
    return theta[own["omega"] + own["delta"] + own["lead"]]


def response(x: np.ndarray, shape: dict, block: np.ndarray) -> np.ndarray:
    """u_t of one input with the coefficients of block (omega .., delta .., lead ..), as stage 4."""
    n_omega = shape["s"] + 1 + shape["day"]
    delayed = np.concatenate([np.zeros(shape["b"]), x[:len(x) - shape["b"]]])
    u = lfilter(single4.numerator(block[:n_omega], shape["b"], bool(shape["day"])),
                np.concatenate([[1.0], block[n_omega:n_omega + shape["r"]]]), delayed)
    for k in range(1, shape["lead"] + 1):
        u = u + block[n_omega + shape["r"] + k - 1] * single4.shifted(x, -k)
    return u


def segment_errors(theta: np.ndarray, xs: list, y: np.ndarray, segment: np.ndarray, groups: list, shapes: list,
                   noise_lags: list, sigma: np.ndarray, parts: bool = False):
    """The weighted prediction errors eps_t / sigma_g(t), t = START .. N-1, of the model with segments (see the
    docstring). xs[0] is the segmented input. theta = [c_A, c_B, c_C, the response of input 0 for each group, the
    responses of the other inputs (shared), phi of A, phi of B, phi of C]. parts: as stage 4, the mean, N_t and the
    unweighted eps_t of every hour (the bootstrap)."""
    n_seg, n_groups, n_noise = len(SEGMENTS), max(groups) + 1, len(noise_lags)
    sizes = [sh["s"] + 1 + sh["day"] + sh["r"] + sh["lead"] for sh in shapes]
    c, at = theta[:n_seg], n_seg
    blocks = theta[at:at + n_groups * sizes[0]].reshape(n_groups, sizes[0])
    at += n_groups * sizes[0]
    u = np.zeros_like(y)
    for g in range(n_seg):                       # the segmented input: the coefficients of the group of each hour
        u = np.where(segment == g, response(xs[0], shapes[0], blocks[groups[g]]), u)
    for x, shape, size in zip(xs[1:], shapes[1:], sizes[1:]):   # the others: one response for the year
        u = u + response(x, shape, theta[at:at + size])
        at += size
    phi = theta[at:at + n_seg * n_noise].reshape(n_seg, n_noise)
    noise = y - c[segment] - u
    eps = noise.copy()
    with np.errstate(over="ignore", invalid="ignore"):
        for j, lag in enumerate(noise_lags):
            eps[lag:] -= phi[segment[lag:], j] * noise[:-lag]
    if parts:
        return c[segment] + u, noise, eps
    return (eps / sigma[segment])[START:]


def fits_of(pair: dict) -> dict:
    """The data fits of one zone and spread: sigma_g from the unweighted separate fit, then the four fits weighted by
    1 / sigma_g, each from the chosen model of step 18 (every segment starting from its estimates)."""
    m, n_seg = pair["model"], len(SEGMENTS)
    seg_block = block_of(m["theta"], m["layout"]["inputs"][SEGMENTED])
    others = [block_of(m["theta"], m["layout"]["inputs"][name]) for name in m["inputs"] if name != SEGMENTED]
    phi = m["theta"][m["layout"]["phi"]]

    def start(groups: list) -> np.ndarray:
        return np.concatenate([np.full(n_seg, m["theta"][0]), np.tile(seg_block, max(groups) + 1), *others,
                               np.tile(phi, n_seg)])

    def fit(groups: list, sigma: np.ndarray, y: np.ndarray, from_theta: np.ndarray):
        return least_squares(segment_errors, from_theta, method="lm", x_scale="jac",
                             args=(pair["xs"], y, pair["segment"], groups, pair["shapes"], m["noise_lags"], sigma))

    unweighted = fit(SEGMENT_FITS["separate"], np.ones(n_seg), pair["y"], start(SEGMENT_FITS["separate"]))
    kept = pair["segment"][START:]
    sigma = np.array([unweighted.fun[kept == g].std() for g in range(n_seg)])
    fits = {name: fit(groups, sigma, pair["y"], start(groups)) for name, groups in SEGMENT_FITS.items()}
    return {"sigma": sigma, "fits": fits, "fit": fit}


def f_value(restricted, separate) -> tuple:
    """F of eq. 6.100 for a restricted fit against the separate one, with its degrees of freedom."""
    n_obs, n_separate = len(separate.fun), len(separate.x)
    q = n_separate - len(restricted.x)
    s_r, s_s = float(restricted.fun @ restricted.fun), float(separate.fun @ separate.fun)
    return ((s_r - s_s) / q) / (s_s / (n_obs - n_separate)), q, n_obs - n_separate


def test_task(pair: dict, comparison: str, draws: int) -> dict:
    """One comparison of one zone and spread: F of the data, and its p-value from draws of the restricted fit."""
    m, n_seg = pair["model"], len(SEGMENTS)
    data = fits_of(pair)
    sigma, fits, fit = data["sigma"], data["fits"], data["fit"]
    restricted_groups = SEGMENT_FITS[COMPARISONS[comparison]]
    restricted, separate = fits[COMPARISONS[comparison]], fits["separate"]
    f_data, q, df2 = f_value(restricted, separate)
    # the restricted fit as data generator, with the noise model of each segment
    mean, _, eps = segment_errors(restricted.x, pair["xs"], pair["y"], pair["segment"], restricted_groups,
                                  pair["shapes"], m["noise_lags"], sigma, parts=True)
    sizes = [sh["s"] + 1 + sh["day"] + sh["r"] + sh["lead"] for sh in pair["shapes"]]
    at = n_seg + (max(restricted_groups) + 1) * sizes[0] + sum(sizes[1:])
    phi = restricted.x[at:at + n_seg * len(m["noise_lags"])].reshape(n_seg, len(m["noise_lags"]))
    rng = np.random.default_rng([SEED, pair["index"], list(COMPARISONS).index(comparison)])
    f_draws, failed = [], 0
    for _ in range(draws):
        y_star = single_boot.new_segment_spread(mean, eps, pair["segment"], m["noise_lags"], phi,
                                                single_boot.signs(len(eps) - START, rng))
        r_star = fit(restricted_groups, sigma, y_star, restricted.x)
        s_star = fit(SEGMENT_FITS["separate"], sigma, y_star, separate.x)
        failed += int(r_star.status <= 0) + int(s_star.status <= 0)
        f_draws.append(f_value(r_star, s_star)[0])
    f_draws = np.array(f_draws)
    print(f"  [segments] step {pair['step']}, {pair['zone']} {pair['spread']}: {comparison} done", flush=True)
    return {"key": pair["key"], "comparison": comparison, "F": f_data, "df1": q, "df2": df2,
            "p_table": float(f_distribution.sf(f_data, q, df2)),
            "p_bootstrap": float((1 + (f_draws >= f_data).sum()) / (draws + 1)), "draws": draws, "failed": failed}


def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """Step 20 on the page for DK1 and DK2, DA-ID and ID-BAL; the model of step 18 from mtf_step_4 (code step 19)."""
    if dataframe:
        df = stage1.load(dataframe, spec)
    estimates = pd.read_csv(plot_dir / "mtf_step_4" / "estimates.csv")
    models = pd.read_csv(plot_dir / "mtf_step_4" / "model.csv")
    os.environ.setdefault("OMP_NUM_THREADS", "1")

    test_rows, estimate_rows = [], []
    for step in STEPS:
        names = stage1.STEP_INPUTS[step]
        # -------------------------------------------------------------------
        # 1. DATA: the hours of the model, every series minus the means of its own segment (segment_series)
        # -------------------------------------------------------------------
        pairs = []
        for zone in stage1.ZONES:
            hours, raw, _ = stage1.analysis_hours(df, zone, [stage1.INPUTS[j] for j in names] + stage1.SPREADS)
            segment_of, by_segment = single4.segment_series(hours, raw)
            for spread in stage1.SPREADS:
                m = stage4.chosen_model(estimates, models, step, zone, spread)
                order = [SEGMENTED] + [j for j in m["inputs"] if j != SEGMENTED]
                pairs.append({"key": (zone, spread), "index": len(pairs), "step": step, "zone": zone,
                              "spread": spread, "model": m, "segment": segment_of,
                              "xs": [by_segment[stage1.INPUTS[j]] for j in order],
                              "shapes": [m["shapes"][m["inputs"].index(j)] for j in order],
                              "y": by_segment[spread]})
        # -------------------------------------------------------------------
        # 2. THE ESTIMATES of each segment (separate) and pooled (shared), with sigma^2 (J'J)^-1, as step 10
        # -------------------------------------------------------------------
        for pair in pairs:
            data = fits_of(pair)
            m = pair["model"]
            own = m["layout"]["inputs"][SEGMENTED]
            labels = [m["names"][i].split(":")[1] for i in own["omega"] + own["delta"] + own["lead"]]
            kept = pair["segment"][START:]
            for name in ["separate", "shared"]:
                res = data["fits"][name]
                cov = float(res.fun @ res.fun) / (len(res.fun) - len(res.x)) * np.linalg.inv(res.jac.T @ res.jac)
                for gi in range(max(SEGMENT_FITS[name]) + 1):
                    for j, label in enumerate(labels):
                        at = len(SEGMENTS) + gi * len(labels) + j
                        scale = 1.0 if label.startswith("delta") else PER
                        estimate_rows.append({
                            "step": step, "zone": pair["zone"], "spread": pair["spread"],
                            "segment": SEGMENTS[gi][0] if name == "separate" else "pooled",
                            "parameter": f"{SEGMENTED}:{label}", "estimate": scale * float(res.x[at]),
                            "se": scale * float(np.sqrt(cov[at, at])),
                            "sigma": float(data["sigma"][gi]) if name == "separate" else np.nan,
                            "hours": int((kept == gi).sum()) if name == "separate" else len(res.fun)})
            print(f"  [segments] step {step}, {pair['zone']} {pair['spread']}: sigma {np.round(data['sigma'], 1)}; "
                  + ", ".join(f"{row['segment']} {row['estimate']:+.2f}" for row in estimate_rows[-4 * len(labels):]
                              if row["parameter"].endswith("omega_0")))
        # -------------------------------------------------------------------
        # 3. THE TESTS: every comparison of every pair, its draws shared by WORKERS processes
        # -------------------------------------------------------------------
        tasks = [(pair, comparison) for pair in pairs for comparison in COMPARISONS]
        print(f"  [segments] step {step}: {len(tasks)} tests on {WORKERS} processes, {DRAWS} draws each", flush=True)
        with ProcessPoolExecutor(max_workers=WORKERS) as pool:
            for done in as_completed([pool.submit(test_task, pair, comparison, DRAWS) for pair, comparison in tasks]):
                row = done.result()
                zone, spread = row.pop("key")
                test_rows.append({"step": step, "zone": zone, "spread": spread, **row})

    out = plot_dir / "mtf_segments"
    out.mkdir(parents=True, exist_ok=True)
    tests = pd.DataFrame(test_rows).sort_values(["step", "zone", "spread", "comparison"])
    tests.to_csv(out / "segment_tests.csv", index=False)
    pd.DataFrame(estimate_rows).to_csv(out / "segments.csv", index=False)
    for row in tests.itertuples():
        print(f"  [segments] step {row.step}, {row.zone} {row.spread} {row.comparison}: F = {row.F:.2f}, "
              f"p table {row.p_table:.3g}, bootstrap {row.p_bootstrap:.3g}")
