"""
vol_swing.py — The variability of the spreads, step 22 on the page (code step 21): does a large wind forecast error
make the imbalance price swing more within the hour? (the "vol_swing" step of main.py)

THE QUESTION (Part 5 of the dashboard)
    The imbalance price is set for every quarter-hour; the spreads of the models use its hourly mean. How much it moves
    between the four quarter-hours of an hour is a measure of short-term volatility that needs no model:
        swing_t = the standard deviation of the four quarter-hour imbalance prices of hour t (EUR/MWh)
    The intraday price exists only per hour (and the day-ahead price only per hour until 1 October 2025), so the swing of
    the imbalance price is also the within-hour swing of ID-BAL. One measure per zone.

THE DATA
    data/processed/quarter_hours/quarter_hours_DK1_DK2_15min.csv (src/imports/import_quarter_hours.py, the new model,
    step 9): Energinet's imbalance price per quarter-hour, every quarter of the analysis year. An hour counts only with
    all four quarters. X_t: the wind forecast error as it is (forecast minus actual), on the hours of the multiple-input
    model; X+_t = max(X_t, 0) (less wind than forecast), X-_t = max(-X_t, 0) (more wind); the hour and month means are
    controls in the regression (as step 21, corrected 2 December 2026).

THE REGRESSION AND ITS YARDSTICK (as step 21, vol_errors.py)
    swing_t = g_0 + (hour and month dummies) + g+ X+_t + g- X-_t + v_t, least squares; g per 100 MW of wind error. The
    F-test g+ = g- = 0 and the bands from the block wild bootstrap (weeks of residuals with random signs, 999 draws).
    The groups for the page: the hours by decile of X_t, with the average swing in each.

OUTPUT (plots/<name>/vol_swing/)
    bins.csv          per zone and group: the hours, the average X_t, the average swing
    tests.csv         per zone: F, df, p of the table and the bootstrap
    coefficients.csv  per zone and term (X+, X-): g per 100 MW, its band, the average swing
"""

from pathlib import Path

import numpy as np
import pandas as pd

from models import mtf_step_1 as multi1
from models import vol_errors

FOLDERS = ["vol_swing"]
STEP = 21                    # code numbering: step 22 on the page
QUARTERS = Path(__file__).resolve().parents[2] / "data" / "processed" / "quarter_hours" / \
    "quarter_hours_DK1_DK2_15min.csv"
GROUPS, DRAWS, PER, START = vol_errors.GROUPS, vol_errors.DRAWS, vol_errors.PER, vol_errors.START
SEED = 20261205


def hourly_swing() -> pd.DataFrame:
    """Per zone and hour (UTC): the standard deviation of the four quarter-hour imbalance prices, for the hours with all
    four quarters."""
    q = pd.read_csv(QUARTERS)
    q["hour"] = pd.to_datetime(q["QuarterUTC"], utc=True).dt.floor("h")
    by_hour = q.groupby(["Area", "hour"])["imbalance_price"].agg(["std", "count"]).reset_index()
    by_hour = by_hour[by_hour["count"] == 4]
    by_hour["swing"] = by_hour["std"] * np.sqrt(3 / 4)     # the standard deviation of the four values themselves
    return by_hour.rename(columns={"Area": "bidding_zone", "hour": "datetime_utc"})[["bidding_zone", "datetime_utc",
                                                                                      "swing"]]


def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """Step 22 on the page, DK1 and DK2."""
    if dataframe:
        df = multi1.load(dataframe, spec)
    swings = hourly_swing()
    names = multi1.STEP_INPUTS[vol_errors.MODEL_STEP]
    bin_rows, test_rows, coefficient_rows = [], [], []
    for zone in multi1.ZONES:
        hours, raw, _ = multi1.analysis_hours(df, zone, [multi1.INPUTS[j] for j in names] + multi1.SPREADS)
        hours = hours.merge(swings[swings["bidding_zone"] == zone][["datetime_utc", "swing"]], on="datetime_utc",
                            how="left")
        kept = slice(START, None)                     # the same hours as step 21
        x = raw[multi1.INPUTS["wind"]][kept]          # the wind error as it is, for its sign (as step 21)
        swing = hours["swing"].to_numpy(float)[kept]
        has = ~np.isnan(swing)                        # the hours with all four quarter-hours
        base = vol_errors.design(hours, kept)[has]
        x, swing = x[has], swing[has]
        head = {"step": STEP, "zone": zone}
        edges = np.quantile(x, np.linspace(0, 1, GROUPS + 1))
        group = np.clip(np.searchsorted(edges, x, side="right") - 1, 0, GROUPS - 1)
        for g in range(GROUPS):
            inside = group == g
            bin_rows.append({**head, "group": g + 1, "hours": int(inside.sum()), "x_low": float(edges[g]),
                             "x_high": float(edges[g + 1]), "x_mean": float(x[inside].mean()),
                             "swing_mean": float(swing[inside].mean())})
        rng = np.random.default_rng([SEED, multi1.ZONES.index(zone)])
        size = vol_errors.ftest(swing, base, np.column_stack([np.maximum(x, 0), np.maximum(-x, 0)]) / PER, rng)
        test_rows.append({**head, "test": "size", **{k: size[k] for k in ("F", "df1", "df2", "p_table", "p_bootstrap")},
                          "draws": DRAWS, "hours": int(has.sum())})
        mean_swing = float(swing.mean())
        for j, term in enumerate(["less wind than forecast", "more wind than forecast"]):
            coefficient_rows.append({**head, "term": term, "estimate": float(size["beta"][j]),
                                     "se_bootstrap": float(size["se_bootstrap"][j]), "low": float(size["low"][j]),
                                     "high": float(size["high"][j]), "mean_swing": mean_swing,
                                     "relative": float(size["beta"][j]) / mean_swing})
        print(f"  [step {STEP}, {zone}] swing {mean_swing:.1f} EUR/MWh on {has.sum()} hours; per 100 MW: "
              f"{size['beta'][0]:+.2f} (short), {size['beta'][1]:+.2f} (long); p {size['p_bootstrap']:.3g}")

    out = plot_dir / "vol_swing"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(bin_rows).to_csv(out / "bins.csv", index=False)
    pd.DataFrame(test_rows).to_csv(out / "tests.csv", index=False)
    pd.DataFrame(coefficient_rows).to_csv(out / "coefficients.csv", index=False)
