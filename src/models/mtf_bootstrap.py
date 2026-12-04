"""
mtf_bootstrap.py — The multiple-input model: the block wild bootstrap (the "mtf_bootstrap" step of main.py).

The same bootstrap as for the new model (tf_bootstrap.py, steps 13 and 15 on the page): weeks of prediction errors
with random signs, a new spread built from a model, the model estimated again, 999 times. The standard errors, the
bands and the p-values read on the page are the bootstrap's, as from step 13 on, and the tests of the link with each
input are judged by it, as from step 15 on. The rules stay those of the new model.

THE TASKS (for DK1 and DK2, DA-ID and ID-BAL; the chosen model of each step)
    model     the chosen model generates the draws. From the same draws:
              - the bootstrap standard error and 95 % band of every response coefficient, of h^j_k and of H_j(1);
              - for every input j, the tests of the link as stages 2 and 5 compute them: stage 2 before (beyond the lead
                of input j), stage 5 before (Q-_j) and after (Q+_j), each p-value the share of draws at least as large as
                the data, (1 + #) / (B + 1); the band of each lag, the 95 % quantile of |r_j(k)| over the draws;
              - the check of the links left out: every lag k = -24 .. 24 of every input whose correlation with the errors
                lies outside its band and that the model does not already hold for that input, all added at once
                (gamma X^j_(t-k)); each response coefficient's move in its bootstrap standard error.
    ftest j   for every input j, the model without it generates the draws (H0: input j has no effect); every draw
              estimates both models and computes the F of stage 6; the p-value as above.

OUTPUT (plots/<name>/mtf_bootstrap/)
    coefficients.csv  per zone, spread and response coefficient: the estimate, the standard errors of stage 4, the
                      bootstrap standard error, its ratio to the one with the memory left, the 95 % band, the draws
                      that did not converge
    response.csv      per zone, spread, input and hour k: h_k, its standard error of stage 6, the bootstrap one and the
                      band; k = "total" is H_j(1)
    ftest.csv         per zone, spread and input: F, its degrees of freedom, the p-value of the table and the bootstrap
    cross_tests.csv   per zone, spread, input and test (stage 2 before, stage 5 before, stage 5 after): Q, df, p table,
                      p bootstrap
    cross_band.csv    per zone, spread, input and lag k = -24 .. 24: r_j(k) of the data, +-2/sqrt(N), the bootstrap band
    links.csv         per zone, spread and parameter: the model with the links outside the bands (their lags per input
                      in "links"), each response coefficient's change in its bootstrap standard error, the links
"""

import os
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np
import pandas as pd
from scipy.optimize import least_squares
from scipy.stats import chi2
from scipy.stats import f as f_distribution

from models import mtf_step_1 as stage1
from models import mtf_step_4 as stage4
from models import mtf_step_5 as stage5
from models import mtf_step_6 as stage6
from models import tf_bootstrap as single_boot

FOLDERS = ["mtf_bootstrap"]
DRAWS = 999
SEED = 20261202             # its own seed: the draws do not depend on those of the new model
WORKERS = 6
PER = 100.0
CROSS_LAGS = 24             # the tests and the band at k = -24 .. 24, as in step 15 of the new model
BAND_LEVEL = 0.95
START = stage4.START


def responses_of(theta: np.ndarray, m: dict) -> dict:
    """For every input: h^j_k for k = -lead .. 24 and H_j(1), per 100 MW (as stage 6)."""
    out = {}
    for name, shape in zip(m["inputs"], m["shapes"]):
        own = m["layout"]["inputs"][name]
        numerator = stage6.single4.numerator(theta[own["omega"]], shape["b"], bool(shape["day"]))
        h = PER * stage6.single6.impulse_response(numerator, theta[own["delta"]], shape["b"])
        leads = PER * theta[own["lead"]][::-1]                       # h_-lead .. h_-1
        out[name] = (np.concatenate([leads, h]), stage6.total_effect(theta, own))
    return out


def model_task(pair: dict, draws: int) -> dict:
    """The chosen model as data generator: its estimates, responses and tests of the link in every draw."""
    m, xs, y = pair["model"], pair["xs"], pair["y"]
    theta, args = m["theta"], (xs, y, m["shapes"], m["noise_lags"])
    mean, _, eps = stage4.prediction_errors(theta, *args, parts=True)
    a_poly = single_boot.ar_polynomial(m["noise_lags"], theta[m["layout"]["phi"]])
    # per input: its white part as stage 5 has it (from START) and as stage 2 has it (from the first complete hour),
    # the lags of the tests; the same in every draw, since the inputs stay as observed
    ks5 = list(range(-CROSS_LAGS, CROSS_LAGS + 1))
    per_input = []
    for name, x, shape in zip(m["inputs"], xs, m["shapes"]):
        lags, coefficients = pair["filters"][name]
        per_input.append({"name": name, "alpha5": stage5.white_part(x, pair["filter_rows"], pair["step"], pair["zone"],
                                                                    name)[START:],
                          "alpha2": single_boot.prewhitened(x, lags, coefficients), "lags": lags,
                          "coefficients": coefficients, "ks2": list(range(-CROSS_LAGS, -shape["lead"])),
                          "shape": shape})

    def statistics(spread: np.ndarray, errors: np.ndarray) -> list:
        return [(single_boot.cross_correlation(p["alpha5"], errors, ks5),
                 single_boot.cross_correlation(p["alpha2"], single_boot.prewhitened(spread, p["lags"],
                                                                                    p["coefficients"]), p["ks2"]))
                for p in per_input]

    data = statistics(y, eps[START:])
    rng = np.random.default_rng([SEED, pair["index"], 1])
    thetas, stats, failed = [], [], 0
    for _ in range(draws):
        y_star = single_boot.new_spread(mean, eps, a_poly, single_boot.signs(len(eps) - START, rng))
        fit = least_squares(stage4.prediction_errors, theta, args=(xs, y_star, m["shapes"], m["noise_lags"]),
                            method="lm", x_scale="jac")
        failed += int(fit.status <= 0)
        thetas.append(fit.x)
        stats.append(statistics(y_star, fit.fun))
    thetas = np.array(thetas)

    # the tests of the link and the band of every input
    n5 = len(eps) - START
    test_rows, band_rows, links = [], [], []
    for i, p in enumerate(per_input):
        r5 = np.array([s[i][0] for s in stats])
        r2 = np.array([s[i][1] for s in stats])
        d5, d2 = data[i]
        n2, shape = len(p["alpha2"]), p["shape"]
        n_omega = shape["s"] + 1 + shape["day"]
        before5 = [j for j, k in enumerate(ks5) if k < 0]
        after5 = [j for j, k in enumerate(ks5) if k >= 0]
        for name, n, d, draw_r, at, df_q, lags_text in [
                ("stage 2, before", n2, d2, r2, list(range(len(p["ks2"]))), len(p["ks2"]), f"{p['ks2'][0]}..{p['ks2'][-1]}"),
                ("stage 5, before", n5, d5, r5, before5, CROSS_LAGS - shape["lead"], f"-{CROSS_LAGS}..-1"),
                ("stage 5, after", n5, d5, r5, after5, CROSS_LAGS + 1 - n_omega - shape["r"], f"0..{CROSS_LAGS}")]:
            q = float(n * (d[at] ** 2).sum())
            q_draws = n * (draw_r[:, at] ** 2).sum(axis=1)
            test_rows.append({"input": p["name"], "test": name, "lags": lags_text, "Q": q, "df": df_q,
                              "p_table": float(chi2.sf(q, df_q)),
                              "p_bootstrap": float((1 + (q_draws >= q).sum()) / (draws + 1)), "draws": draws,
                              "failed": failed})
        band = np.quantile(np.abs(r5), BAND_LEVEL, axis=0)
        for j, k in enumerate(ks5):
            band_rows.append({"input": p["name"], "k": k, "r": float(d5[j]), "band": 2 / np.sqrt(n5),
                              "band_bootstrap": float(band[j])})
        modelled = (set(range(shape["b"], shape["b"] + shape["s"] + 1)) | ({stage4.DAY} if shape["day"] else set())
                    | set(range(-shape["lead"], 0)))
        links += [(i, k) for j, k in enumerate(ks5) if abs(d5[j]) > band[j] and k not in modelled]

    # the check of the links left out: all of them added at once, each response coefficient's move in bootstrap se
    se_boot = thetas.std(axis=0, ddof=1)
    alt = least_squares(stage4.prediction_errors, np.concatenate([theta, np.zeros(len(links))]),
                        args=(xs, y, m["shapes"], m["noise_lags"], tuple(links)), method="lm", x_scale="jac")
    cov = float(alt.fun @ alt.fun) / (len(alt.fun) - len(alt.x)) * np.linalg.inv(alt.jac.T @ alt.jac)
    links_text = "; ".join(f"{name}: " + (", ".join(str(k) for i, k in links if i == n) or "none")
                           for n, name in enumerate(m["inputs"]))
    link_rows = []
    for j in m["layout"]["response"]:
        link_rows.append({"parameter": m["names"][j], "estimate": float(alt.x[j]), "se": float(np.sqrt(cov[j, j])),
                          "base_estimate": float(theta[j]), "base_se": float(se_boot[j]),
                          "change_in_se": float(alt.x[j] - theta[j]) / se_boot[j], "hours": len(alt.fun),
                          "links": links_text})
    for n, (i, k) in enumerate(links):
        j = len(theta) + n
        link_rows.append({"parameter": f"{m['inputs'][i]}:gamma_{f'lead_{-k}' if k < 0 else k}",
                          "estimate": float(alt.x[j]), "se": float(np.sqrt(cov[j, j])), "base_estimate": np.nan,
                          "base_se": np.nan, "change_in_se": np.nan, "hours": len(alt.fun), "links": links_text})
    each = [responses_of(t, m) for t in thetas]            # per draw: h and H(1) of every input
    responses = {name: np.array([np.concatenate([r[name][0], [r[name][1]]]) for r in each]) for name in m["inputs"]}
    return {"kind": "model", "pair": pair["key"], "thetas": thetas, "responses": responses, "failed": failed,
            "tests": test_rows, "band": band_rows, "links": link_rows}


def ftest_task(pair: dict, draws: int, name: str) -> dict:
    """The F-test of input `name` (stage 6) with its p-value from draws of the model without it."""
    m, xs, y = pair["model"], pair["xs"], pair["y"]
    theta, args = m["theta"], (xs, y, m["shapes"], m["noise_lags"])
    xs0, shapes0, start0 = stage6.without_input(m, xs, name)
    fit0 = least_squares(stage4.prediction_errors, start0, args=(xs0, y, shapes0, m["noise_lags"]), method="lm",
                         x_scale="jac")
    eps1 = stage4.prediction_errors(theta, *args)
    q = len(sum(m["layout"]["inputs"][name].values(), []))
    n_hours, n_params = len(eps1), len(theta)

    def f_of(s0: float, s1: float) -> float:
        return ((s0 - s1) / q) / (s1 / (n_hours - n_params))

    f_data = f_of(float(fit0.fun @ fit0.fun), float(eps1 @ eps1))
    mean0, _, eps0 = stage4.prediction_errors(fit0.x, xs0, y, shapes0, m["noise_lags"], parts=True)
    phi_at = [i for i, p in enumerate(stage4.parameter_names([n for n in m["inputs"] if n != name], shapes0,
                                                             m["noise_lags"])) if p.startswith("phi_")]
    a0 = single_boot.ar_polynomial(m["noise_lags"], fit0.x[phi_at])
    rng = np.random.default_rng([SEED, pair["index"], 2, m["inputs"].index(name)])
    f_draws, failed = [], 0
    for _ in range(draws):
        y_star = single_boot.new_spread(mean0, eps0, a0, single_boot.signs(len(eps0) - START, rng))
        r0 = least_squares(stage4.prediction_errors, fit0.x, args=(xs0, y_star, shapes0, m["noise_lags"]),
                           method="lm", x_scale="jac")
        r1 = least_squares(stage4.prediction_errors, theta, args=(xs, y_star, m["shapes"], m["noise_lags"]),
                           method="lm", x_scale="jac")
        failed += int(r0.status <= 0) + int(r1.status <= 0)
        f_draws.append(f_of(float(r0.fun @ r0.fun), float(r1.fun @ r1.fun)))
    f_draws = np.array(f_draws)
    return {"kind": "ftest", "pair": pair["key"], "row": {
        "input": name, "F": f_data, "df1": q, "df2": n_hours - n_params,
        "p_table": float(f_distribution.sf(f_data, q, n_hours - n_params)),
        "p_bootstrap": float((1 + (f_draws >= f_data).sum()) / (draws + 1)), "draws": draws, "failed": failed}}


TASKS = {"model": model_task, "ftest": ftest_task}


def run_task(task: tuple) -> dict:
    kind, pair, draws, *rest = task
    result = TASKS[kind](pair, draws, *rest)
    print(f"  [bootstrap] step {pair['step']}, {' '.join(pair['key'])}: {kind}"
          f"{' ' + rest[0] if rest else ''} done", flush=True)
    return result


def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """The bootstrap of every step of the multiple-input model, DK1 and DK2."""
    if dataframe:
        df = stage1.load(dataframe, spec)
    filters = pd.read_csv(plot_dir / "mtf_step_1" / "filter.csv")
    estimates = pd.read_csv(plot_dir / "mtf_step_4" / "estimates.csv")
    models = pd.read_csv(plot_dir / "mtf_step_4" / "model.csv")
    responses = pd.read_csv(plot_dir / "mtf_step_6" / "response.csv")
    effects = pd.read_csv(plot_dir / "mtf_step_6" / "effects.csv")
    os.environ.setdefault("OMP_NUM_THREADS", "1")

    rows = {kind: [] for kind in ("coefficients", "response", "ftest", "cross_tests", "cross_band", "links")}
    done_before = {}                            # task_key -> result: the draws of a model an earlier step already had
    for step in stage1.STEPS:
        # 1. DATA AND MODELS: one pair per zone, spread and model of the step (models_of), on the hours of the model
        #    with every input; the models with every input first, so that their seeds (the pair's index) are those of
        #    the steps before
        hours_of, filters_of = {}, {}
        for zone in stage1.ZONES:
            hours_of[zone], _, _ = stage1.analysis_hours(df, zone, [stage1.INPUTS[j] for j in stage1.STEP_INPUTS[step]]
                                                         + stage1.SPREADS)
            filters_of[zone] = {}
            for name in stage1.STEP_INPUTS[step]:
                f = filters[(filters["step"] == step) & (filters["zone"] == zone) & (filters["input"] == name)
                            & (filters["lag"] > 0)]
                filters_of[zone][name] = (f["lag"].astype(int).tolist(), f["coefficient"].astype(float).tolist())
        pairs = []
        for model, names in stage1.models_of(step):
            for zone in stage1.ZONES:
                hours = hours_of[zone]
                for spread in stage1.SPREADS:
                    pairs.append({"key": (zone, spread, model), "index": len(pairs), "step": step, "zone": zone,
                                  "model": stage4.chosen_model(estimates, models, step, zone, spread, model),
                                  "xs": [hours[stage1.INPUTS[j]].to_numpy(float) for j in names],
                                  "y": hours[spread].to_numpy(float),
                                  "filters": {j: filters_of[zone][j] for j in names}, "filter_rows": filters})
        # 2. THE DRAWS, shared by WORKERS processes; a task whose model an earlier step already had is copied
        tasks = [("model", pair, DRAWS) for pair in pairs]
        tasks += [("ftest", pair, DRAWS, name) for pair in pairs for name in pair["model"]["inputs"]]

        def task_key(task: tuple) -> tuple:
            kind, pair, draws, *rest = task
            return (kind, *rest, pair["key"], pair["index"], tuple(pair["model"]["names"]),
                    pair["model"]["theta"].tobytes())

        new = [task for task in tasks if task_key(task) not in done_before]
        print(f"  [bootstrap] step {step}: {len(tasks)} tasks, {len(tasks) - len(new)} copied from an earlier step, "
              f"{len(new)} on {WORKERS} processes, {DRAWS} draws each", flush=True)
        if new:
            with ProcessPoolExecutor(max_workers=WORKERS) as pool:
                futures = {pool.submit(run_task, task): task_key(task) for task in new}
                for done in as_completed(futures):
                    done_before[futures[done]] = done.result()
        results = [done_before[task_key(task)] for task in tasks]

        # 3. THE TABLES
        by_key = {pair["key"]: pair for pair in pairs}
        for result in results:
            zone, spread, model = result["pair"]
            head = {"step": step, "zone": zone, "spread": spread, "model": model}
            if result["kind"] == "ftest":
                rows["ftest"].append({**head, **result["row"]})
                continue
            m = by_key[result["pair"]]["model"]
            est = estimates[(estimates["step"] == step) & (estimates["zone"] == zone)
                            & (estimates["spread"] == spread) & (estimates["model"] == model)].set_index("parameter")
            se, low, high = single_boot.band(result["thetas"])
            for j in m["layout"]["response"]:
                p = m["names"][j]
                scale = 1.0 if ":delta_" in p else PER
                se_memory = est.loc[p, "se_memory"] if pd.notna(est.loc[p, "se_memory"]) else est.loc[p, "se"]
                rows["coefficients"].append({**head, "input": p.split(":")[0], "parameter": p,
                                             "estimate": scale * m["theta"][j], "se": scale * est.loc[p, "se"],
                                             "se_memory": scale * se_memory, "se_bootstrap": scale * se[j],
                                             "ratio": se[j] / se_memory, "low": scale * low[j], "high": scale * high[j],
                                             "draws": len(result["thetas"]), "failed": result["failed"]})
            for name, (h, total) in responses_of(m["theta"], m).items():
                shape = m["shapes"][m["inputs"].index(name)]
                se_r, low_r, high_r = single_boot.band(result["responses"][name])
                stage6_rows = responses[(responses["step"] == step) & (responses["zone"] == zone)
                                        & (responses["spread"] == spread) & (responses["model"] == model)
                                        & (responses["input"] == name)].set_index("k")
                for j, k in enumerate(range(-shape["lead"], len(h) - shape["lead"])):
                    rows["response"].append({**head, "input": name, "k": str(k), "h": h[j],
                                             "se": stage6_rows.loc[k, "se"], "se_bootstrap": se_r[j],
                                             "low": low_r[j], "high": high_r[j]})
                effect = effects[(effects["step"] == step) & (effects["zone"] == zone)
                                 & (effects["spread"] == spread) & (effects["model"] == model)
                                 & (effects["input"] == name)]
                rows["response"].append({**head, "input": name, "k": "total", "h": total,
                                         "se": float(effect["total_se"].iloc[0]), "se_bootstrap": se_r[-1],
                                         "low": low_r[-1], "high": high_r[-1]})
            rows["cross_tests"] += [{**head, **row} for row in result["tests"]]
            rows["cross_band"] += [{**head, **row} for row in result["band"]]
            rows["links"] += [{**head, **row} for row in result["links"]]

    # 4. SAVING
    out = plot_dir / "mtf_bootstrap"
    out.mkdir(parents=True, exist_ok=True)
    order = ["step", "model", "zone", "spread"]
    for kind, table in rows.items():
        frame = pd.DataFrame(table).sort_values(order, kind="stable")
        if "input" in frame and kind == "ftest":
            frame = frame.sort_values([*order, "input"], kind="stable")    # the same order in every run
        frame.to_csv(out / f"{kind}.csv", index=False)
    for row in rows["ftest"]:
        print(f"  [bootstrap] step {row['step']}, {row['zone']} {row['spread']}, {row['model']}, {row['input']}: "
              f"F = {row['F']:.1f}, p table {row['p_table']:.2g}, bootstrap {row['p_bootstrap']:.3g}")
    for row in rows["cross_tests"]:
        print(f"  [bootstrap] step {row['step']}, {row['zone']} {row['spread']}, {row['model']}, {row['input']} "
              f"{row['test']}: p table {row['p_table']:.3g}, bootstrap {row['p_bootstrap']:.3g}")
    for row in rows["links"]:
        if not pd.isna(row["change_in_se"]):
            print(f"  [bootstrap] step {row['step']}, {row['zone']} {row['spread']}, {row['model']}: links "
                  f"{row['links']}; {row['parameter']} moves {row['change_in_se']:+.2f} bootstrap se")
