"""
tf_step_5.py — The new model, stage 5: model checking (the "tf_step_5" step of main.py).

Stage 4 estimated the model chosen by BIC. Before its numbers are read, the model is checked on what it leaves
unexplained: the prediction errors eps_t (Madsen 2008, section 8.7). If a check fails, the model has missed something,
and the procedure goes back to identification (Madsen Figure 6.1): a new step of the model.

The steps of the model (see tf_step_1.py, THE STEPS OF THE MODEL) all run through this file. The prediction errors are
recomputed from the data, so in step 1 the same hour and month means are taken out first (section 2 below); otherwise
this stage would check a different model than the one of stage 4.

THE TWO CHECKS
    1. Are the prediction errors white? If the model has caught the memory of the spread, eps_t carries no
       information about eps_(t+k). The autocorrelations r_ee(k), k = 1 .. 168, should lie inside +-2/sqrt(N), and the
       Ljung–Box test should not reject (Madsen 6.6.2):

           Q = N (N + 2) sum_(k=1..m) r_ee(k)^2 / (N - k),   chi-square with m minus the noise coefficients up to lag m

    2. Are the prediction errors unrelated to the wind error? If the response has caught the whole effect of the wind
       error, eps_t is unrelated to the pre-whitened wind error alpha_t of stage 1 at every lag (Madsen eq. 8.64 and
       8.65):
           k = 0 .. 24:   Q = N sum r_ea(k)^2, chi-square with 25 - (s + 1 + r) degrees of freedom (the response
                          coefficients already estimated are subtracted; one more from step 4 on when the model has
                          omega_24). A rejection: the response has the wrong shape
           k = -24 .. -1: Q = N sum r_ea(k)^2, chi-square(24). A rejection: the spread moves before the wind error,
                          against the open loop. From step 10 on the model may hold the lead (lead_1 wind_(t+1), stage
                          4): then it is estimated at k = -1 and the degrees of freedom are 23, as the response
                          coefficients are subtracted from the test after it (22 with a lead of two hours, step 11 on)

    A rejection in a sample of 8,000 hours can come from correlations that are tiny; the size of the largest
    correlations is reported next to each test.

WHERE IS THE LINK ONE HOUR BEFORE THE WIND ERROR? (step 6)
    For ID-BAL the second test fails at k = -1: the prediction error of the spread in hour t-1 is linked to the new part
    of the wind error in hour t, r = corr(alpha_t, eps_(t-1)) of about +0.05. From step 6 on this correlation is
    computed again within groups of hours t, to see where it comes from:
        - the day-ahead price at or below zero in hour t or t-1, against the other hours, and the same for the
          imbalance price. Wind farms switch off at such prices (curtailment): if the link is a feedback from the
          prices to the wind error, it should sit in these hours
        - before and from 1 October 2025, when the day-ahead market moved to 15-minute products. The hourly series are
          averages of quarter-hours; if the link came from how the quarter-hours fall into the hours, it should
          change at that date
    Each group gets its own band +-2/sqrt(n), with n its number of hours.

THE CHECKS OF THE SPLIT (step 7)
    Stage 4 estimates the model with the wind error split in two inputs by Energinet's 1-hour-ahead forecast: the
    revision (what the newer forecast already saw) and the rest (what stays a surprise until the hour). This stage
    checks its prediction errors as in sections 4 and 5: whiteness, and for each part, pre-whitened with its own
    filter of stage 1, the tests after it (k = 0..24) and before it (k = -24..-1), and the link one hour before
    (k = -1). If the market sees the wind news early through newer forecasts, the link before belongs to the revision;
    the rest, which nobody can know before the hour, should pass the test before it.

THE LINK AT QUARTER-HOUR RESOLUTION (step 8)
    Every hourly series is the average of the four quarter-hours of its clock hour. Averaging a fast relation into
    slower periods (temporal aggregation) can make one series seem to move before another although it does not at the
    finer resolution. So the link of ID-BAL with the wind error is computed again at quarter-hour resolution, the
    resolution at which the imbalance is settled (data/processed/quarter_hours, src/imports/import_quarter_hours.py):
        X_q = the day-ahead wind forecast of the quarter - its actual wind production
        Y_q = the intraday price of the hour (only hourly statistics exist) - the imbalance price of the quarter
    with the means of the quarter of the day and of the month taken out, a pre-whitening filter chosen by BIC among
    plain AR(1 .. 32) and AR(p) with the same quarters one day back, the same filter on Y_q, the cross-correlation for
    k = -16 .. 16 quarters (4 hours before to 4 hours after), and the test before the wind error, Q = N sum r(k)^2 over
    k = -16 .. -1, chi-square(16). The same quarters averaged to hours go through the same steps at hourly resolution,
    to show that the averaging brings the link back. ID-BAL only: the link concerns it, and DA-ID has no quarter-hourly
    intraday price either.
    Not every source is quarter-hourly all year: quarter_resolution.csv gives, month by month, the share of hours whose
    four quarters differ. The wind data are quarter-hourly only from May 2025 and the day-ahead price from October
    2025, so the check runs on May 2025 to March 2026, and on its two parts before and from the day-ahead switch to
    15-minute products (QUARTER_PERIODS).

WHAT THIS FILE DOES (for every step; in every step for DK1 and DK2, DA-ID and ID-BAL)
    1. Data              the wind error and the spreads of the analysis year, as in stages 1 to 4
    2. Means             from step 1 on: the hour and month means taken out of the wind error and of each spread
    3. Prediction errors eps_t of the chosen model, with the estimates of stage 4 (the same three lines as in stage 4)
    4. Whiteness         the autocorrelation of eps_t and the Ljung–Box tests
    5. Input             the cross-correlation of eps_t with alpha_t (the filter of stage 1), and its two tests
    6. The link          in steps 6 to 9: corr(alpha_t, eps_(t-1)) within groups of hours (low prices, before and
                         from the 15-minute day-ahead market)
    7. The split         in steps 7 to 9: the checks of the model with the wind error split in two inputs
    9. Quarter-hours     in steps 8 and 9: the link of ID-BAL at quarter-hour resolution, and the same quarters as hours
    (Sections 6, 7 and 9 are the analyses of steps 6 to 9; step 10 changes the model and does not repeat them.)
    10. Saving           CSV files, read by the web step

OUTPUT (plots/<name>/tf_step_5/; every row starts with its step)
    acf.csv     per zone and spread: lag k = 1..168, r_ee(k), the band
    ccf.csv     per zone and spread: lag k = -48..48, r_ea(k), the band
    checks.csv  per zone, spread and test: m, Q, degrees of freedom, p-value, the largest |r| and its lag
    link.csv    from step 6 on, per zone, spread and group of hours: the hours, their share, r = corr(alpha_t,
                eps_(t-1)) and the band
    split_checks.csv  from step 7 on, per zone, spread, part (revision / rest; both for the whiteness) and test: m, Q,
                degrees of freedom, p-value, the largest |r| and its lag, and r at k = -1
    quarter_ccf.csv   from step 8 on, per zone, period, resolution (quarter / hour) and measure: lag k (and in
                minutes), r, the band
    quarter_tests.csv from step 8 on, per zone, period, resolution, measure and test (before / after the wind error):
                Q, df, p-value, the lags outside the band, the largest r and its lag, r one step before, N, the number of
                filter lags
    quarter_resolution.csv  from step 8 on, per zone, month and series: the share of the hours whose quarters differ
"""

from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.signal import lfilter
from scipy.stats import chi2
from statsmodels.stats.diagnostic import acorr_ljungbox
from statsmodels.tsa.ar_model import AutoReg
from statsmodels.tsa.stattools import acf

# main.py deletes these folders under plots/<name>/ before the step runs, so no old result is left behind
FOLDERS = ["tf_step_5"]

# ---------------------------------------------------------------------------
# SETTINGS OF STAGE 5
# ---------------------------------------------------------------------------
WIND = "c_wind_total_err"
DA_ID = "x_da_id_spread"
ID_BAL = "x_id_bal_spread"
SPREADS = [DA_ID, ID_BAL]
ZONES = ["DK1", "DK2"]
LOCAL = "Europe/Copenhagen"
YEAR = ("2025-03-19", "2026-03-19")  # the analysis year, as in stages 1 to 4

STEPS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]   # the steps of the model, as in stage 1
MEANS = {step: step >= 1 for step in STEPS}  # per step: are the hour and month means taken out first?
# The analyses of steps 6 to 9 (sections 6, 7 and 9) are not repeated in step 10, which changes the model
QUARTERS = {step: 8 <= step <= 9 for step in STEPS}   # steps 8, 9: the link of ID-BAL at quarter-hour resolution
QUARTER_CSV = Path(__file__).resolve().parents[2] / "data" / "processed" / "quarter_hours" / \
    "quarter_hours_DK1_DK2_15min.csv"            # src/imports/import_quarter_hours.py
# The periods of the check: the wind data are quarter-hourly only from May 2025 (hourly values in March and April, see
# quarter_resolution.csv), so the check starts on 1 May 2025, and is also split at the day-ahead switch to 15-minute
# products (1 October 2025). Local dates: first day, first day after.
QUARTER_PERIODS = {"May 2025 - March 2026": ("2025-05-01", "2026-03-19"),
                   "May - September 2025": ("2025-05-01", "2025-10-01"),
                   "October 2025 - March 2026": ("2025-10-01", "2026-03-19")}
QUARTER_SERIES = {"wind_forecast_mw": "Wind forecast (day-ahead)", "wind_actual_mw": "Wind production",
                  "imbalance_price": "Imbalance price", "da_price": "Day-ahead price"}
QUARTER_LAGS = 16           # the cross-correlation from 16 quarters (4 hours) before to 16 after the wind error
QUARTER_PLAIN = 32          # the quarter filter: plain AR(1) .. AR(32) (8 hours) ...
QUARTER_DAY = 96            # ... and AR(p), p = 1..8, with the same quarters one day back (96 .. 96 + p)
LINK_SPLIT = {step: 6 <= step <= 9 for step in STEPS}   # steps 6 to 9: where is the link?
SPLIT = {step: 7 <= step <= 9 for step in STEPS}        # steps 7 to 9: the checks of the model with the wind error split
REVISION = "c_wind_total_revision_1h_mw"           # as in stages 1 and 4
PRICES = {"day-ahead": "da_price", "imbalance": "b_imbalance_price"}   # the prices whose low hours are looked at
LOW_PRICE = 0.0             # at or below this price (EUR/MWh) wind farms may switch off, as in stage 4
SWITCH = "2025-10-01"       # the day-ahead market moved to 15-minute products (local date)
CALENDAR = ["fe_hour", "fe_month_of_sample"]  # the hour and month labels, as in stage 1

START = 400                 # as in stage 4: the prediction errors from this hour on
ACF_LAGS = 168              # whiteness: autocorrelations up to one week back
LJUNG_BOX = [24, 48, 168]   # the Ljung–Box test at lags 1..m for these m
CCF_LAGS = 48               # the cross-correlation with the wind error, from 48 hours before to 48 hours after
INPUT_LAGS = 24             # the two input tests use k = 0..24 and k = -24..-1


def calendar_means_out(series: np.ndarray, labels: list) -> np.ndarray:
    """The series minus its calendar means: least squares on a constant and one 0/1 column per label value (the first
    left out), the residuals (as section 2 does with the hour and month dummies)."""
    dummies = pd.concat([pd.get_dummies(pd.Series(lab), drop_first=True, dtype=float, prefix=str(i))
                         for i, lab in enumerate(labels)], axis=1)
    return np.asarray(sm.OLS(series, sm.add_constant(dummies.to_numpy())).fit().resid)


def choose_filter(x: np.ndarray, plain: int, day: int) -> list:
    """The pre-whitening filter of x by BIC (as stage 1): plain AR(1 .. plain) and AR(p), p = 1..8, with the lags one
    day back (day .. day + p), all on the same observations. Returns [(lag, coefficient), ...] without the constant."""
    hold = day + 8
    grid = [list(range(1, p + 1)) for p in range(1, plain + 1)]
    grid += [list(range(1, p + 1)) + list(range(day, day + p + 1)) for p in range(1, 9)]
    best = None
    for lags in grid:
        fit = AutoReg(x, lags=lags, trend="c", hold_back=hold).fit()
        bic = fit.nobs * np.log(fit.sigma2) + (len(lags) + 1) * np.log(fit.nobs)
        if best is None or bic < best[0]:
            best = (bic, list(zip(lags, np.asarray(fit.params)[1:])))
    return best[1]


def filtered(series: np.ndarray, coefficients: list) -> np.ndarray:
    """pi(B) series without the constant, from the first observation with a complete past."""
    first = max(lag for lag, _ in coefficients)
    out = series[first:].copy()
    for lag, a in coefficients:
        out -= a * series[first - lag:len(series) - lag]
    return out


def cross_correlation(a: np.ndarray, b: np.ndarray, ks) -> dict:
    """r(k) = corr(a_t, b_(t+k)) for each k (k < 0: b before a), as in section 5."""
    da, db, n = a - a.mean(), b - b.mean(), len(a)
    return {k: ((da[:n - k] * db[k:]).sum() if k >= 0 else (da[-k:] * db[:n + k]).sum()) / n / (da.std() * db.std())
            for k in ks}


def quarter_resolution(step: int) -> list:
    """Section 9 (step 8 on): for each zone, month of the analysis year and series of the quarter-hour file, the share
    of the clock hours whose four quarters do not all have the same value: 1 = truly quarter-hourly, 0 = one value per
    hour given to its four quarters. Returns the rows of quarter_resolution.csv."""
    quarters = pd.read_csv(QUARTER_CSV)
    quarters["QuarterUTC"] = pd.to_datetime(quarters["QuarterUTC"], utc=True)
    local = quarters["QuarterUTC"].dt.tz_convert(LOCAL)
    quarters = quarters[(local >= pd.Timestamp(YEAR[0], tz=LOCAL)) & (local < pd.Timestamp(YEAR[1], tz=LOCAL))].copy()
    quarters["hour"] = quarters["QuarterUTC"].dt.floor("1h")
    quarters["month"] = quarters["QuarterUTC"].dt.tz_convert(LOCAL).dt.strftime("%Y-%m")
    varies = (quarters.groupby(["Area", "month", "hour"])[list(QUARTER_SERIES)]
              .agg(lambda s: s.dropna().nunique() > 1).reset_index())
    share = varies.groupby(["Area", "month"])[list(QUARTER_SERIES)].mean().reset_index()
    return [{"step": step, "zone": row["Area"], "month": row["month"], "series": label, "share": float(row[col])}
            for _, row in share.iterrows() for col, label in QUARTER_SERIES.items()]


def quarter_check(df: pd.DataFrame, step: int, zone: str, period: str) -> tuple[list, list]:
    """Section 9 (step 8 on): the link of ID-BAL with the wind error at quarter-hour resolution, and the same quarters
    averaged to hours, in one period of QUARTER_PERIODS. Returns the rows of quarter_ccf.csv and quarter_tests.csv."""
    # The quarters of the period: the wind error X_q = day-ahead forecast - actual, and the spread Y_q = the intraday
    # price of the hour (as in the hourly spread: x_id_bal_spread + b_imbalance_price) - the imbalance price of the
    # quarter. Gaps filled on the straight line, as the hourly series.
    first_day, day_after = QUARTER_PERIODS[period]
    quarters = pd.read_csv(QUARTER_CSV)
    quarters = quarters[quarters["Area"] == zone].copy()
    quarters["QuarterUTC"] = pd.to_datetime(quarters["QuarterUTC"], utc=True)
    grid = pd.date_range(pd.Timestamp(first_day, tz=LOCAL).tz_convert("UTC"),
                         pd.Timestamp(day_after, tz=LOCAL).tz_convert("UTC"), freq="15min", inclusive="left")
    q = quarters.set_index("QuarterUTC").reindex(grid)
    hourly = df[df["bidding_zone"] == zone].set_index("datetime_utc")
    intraday = (hourly[ID_BAL] + hourly["b_imbalance_price"]).reindex(grid.floor("1h")).to_numpy(float)
    q["x"] = q["wind_forecast_mw"] - q["wind_actual_mw"]
    q["y"] = intraday - q["imbalance_price"].to_numpy(float)
    q[["x", "y"]] = q[["x", "y"]].interpolate(method="linear", limit_area="inside")
    if q[["x", "y"]].isna().any().any():
        raise ValueError(f"{zone}: quarters without a value at the edges of the year")
    local = q.index.tz_convert(LOCAL)
    ccf_rows, test_rows = [], []
    # The same check at two resolutions: the quarters as they are, and the quarters averaged to clock hours (the
    # resolution of the model). At each: calendar means out (the quarter or the hour of the day, and the month), a
    # filter by BIC, the same filter on the spread, the cross-correlation and the test before the wind error.
    hours = q[["x", "y"]].groupby(q.index.floor("1h")).mean()
    hours_local = hours.index.tz_convert(LOCAL)
    settings = {
        "quarter": (q["x"].to_numpy(float), q["y"].to_numpy(float),
                    [local.hour * 4 + local.minute // 15, local.strftime("%Y-%m")], QUARTER_PLAIN, QUARTER_DAY,
                    QUARTER_LAGS),
        "hour": (hours["x"].to_numpy(float), hours["y"].to_numpy(float),
                 [hours_local.hour, hours_local.strftime("%Y-%m")], 24, 24, 4),
    }
    for resolution, (x, y, labels, plain, day, n_lags) in settings.items():
        x, y = calendar_means_out(x, labels), calendar_means_out(y, labels)
        coefficients = choose_filter(x, plain, day)
        alpha, beta = filtered(x, coefficients), filtered(y, coefficients)
        # Two measures of the link, as in stages 2 and 5:
        #   "filtered"  the spread through the same filter, beta (stage 2)
        #   "errors"    the prediction errors of a simple model at this resolution (stage 5): least squares of the
        #               spread on the wind error now and over the next 3 hours (12 quarters / 3 hours: the response,
        #               with its bounce), then an AR noise model of what is left, chosen by BIC up to 16 quarters / 6 hours;
        #               its residuals eps take out the response and the spread's own memory
        first = max(lag for lag, _ in coefficients)
        y_part, x_part = y[first:], x[first:]
        response_lags = range(0, 13) if resolution == "quarter" else range(0, 4)
        start = max(response_lags)
        design = np.column_stack([np.ones(len(y_part) - start)]
                                 + [x_part[start - k:len(x_part) - k] for k in response_lags])
        noise = np.asarray(sm.OLS(y_part[start:], design).fit().resid)
        max_p = 16 if resolution == "quarter" else 6
        fits = [AutoReg(noise, lags=p, trend="c", hold_back=max_p).fit() for p in range(1, max_p + 1)]
        noise_fit = min(fits, key=lambda f: f.nobs * np.log(f.sigma2) + (f.df_model + 1) * np.log(f.nobs))
        eps = np.asarray(noise_fit.resid)
        a_errors = alpha[start + max_p:]                       # alpha_t in the same hours or quarters as eps_t
        for measure, (a, b) in {"filtered": (alpha, beta), "errors": (a_errors, eps)}.items():
            n = len(a)
            band = 2 / np.sqrt(n)
            r = cross_correlation(a, b, range(-n_lags, n_lags + 1))
            for k, v in r.items():
                ccf_rows.append({"step": step, "zone": zone, "spread": ID_BAL, "period": period,
                                 "resolution": resolution, "measure": measure, "k": k,
                                 "minutes": k * (15 if resolution == "quarter" else 60), "r": float(v), "band": band})
            for test, ks in [("before", range(-n_lags, 0)), ("after", range(0, n_lags + 1))]:
                q_stat = n * sum(r[k] ** 2 for k in ks)
                largest = max(ks, key=lambda k: abs(r[k]))
                test_rows.append({"step": step, "zone": zone, "spread": ID_BAL, "period": period,
                                  "resolution": resolution,
                                  "measure": measure, "test": test, "lags": len(ks), "Q": q_stat, "df": len(ks),
                                  "p_value": float(chi2.sf(q_stat, len(ks))),
                                  "outside": sum(abs(r[k]) > band for k in ks), "largest_r": float(r[largest]),
                                  "largest_k": largest, "r_minus_1": float(r[-1]), "n": n,
                                  "filter_lags": len(coefficients)})
            print(f"  [step {step}, {zone}] {period}, ID-BAL at {resolution} resolution, {measure}: before p = "
                  f"{test_rows[-2]['p_value']:.3g} ({test_rows[-2]['outside']} of {n_lags} outside the band), "
                  f"r(-1) = {r[-1]:+.3f}")
    return ccf_rows, test_rows


def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """Stage 5 for every step, DK1 and DK2. The arguments are those of tf_step_1.run; the filter is read from
    tf_step_1, the chosen model from tf_step_4."""
    if dataframe:
        from dataframe import building
        df = building.load_dataframe(dataframe, spec)
        if any(SPLIT.values()):   # step 7: the revision, read on its own as in stage 1
            split = building.load_dataframe(dataframe, building.make_spec([REVISION], []))
            df = df.merge(split[["datetime_utc", "bidding_zone", REVISION]], on=["datetime_utc", "bidding_zone"],
                          how="left")
    filters = pd.read_csv(plot_dir / "tf_step_1" / "filter.csv")
    estimates = pd.read_csv(plot_dir / "tf_step_4" / "estimates.csv")
    if any(SPLIT.values()):       # step 7: the filters of the two parts (stage 1) and the errors of "split" (stage 4)
        split_filters = pd.read_csv(plot_dir / "tf_step_1" / "filter_split.csv")
        split_eps = pd.read_csv(plot_dir / "tf_step_4" / "eps_split.csv")

    acf_rows = []
    ccf_rows = []
    check_rows = []
    link_rows = []
    split_rows = []   # step 7 on: the checks of the model with the wind error split in two
    quarter_ccf_rows, quarter_test_rows, quarter_resolution_rows = [], [], []   # step 8 on: quarter-hours

    for step in STEPS:
        for zone in ZONES:

            # ---------------------------------------------------------------
            # 1. DATA (as in stages 1 to 4)
            # ---------------------------------------------------------------
            hours = df[df["bidding_zone"] == zone].sort_values("datetime_utc").reset_index(drop=True)
            hours = hours[["datetime_utc", WIND, *SPREADS, *CALENDAR]].copy()
            hours[[WIND, *SPREADS]] = hours[[WIND, *SPREADS]].interpolate(method="linear", limit_area="inside")
            hours = hours.dropna().reset_index(drop=True)
            local = hours["datetime_utc"].dt.tz_convert(LOCAL)
            inside = (local >= pd.Timestamp(YEAR[0], tz=LOCAL)) & (local < pd.Timestamp(YEAR[1], tz=LOCAL))
            hours = hours[inside].reset_index(drop=True)
            # For step 6: the prices of each hour, looked up hour by hour (a missing price counts as not low), and
            # whether the hour is from the 15-minute day-ahead market on
            zone_rows = df[df["bidding_zone"] == zone].set_index("datetime_utc")
            price_of = {name: zone_rows[col].reindex(hours["datetime_utc"]).to_numpy(float)
                        for name, col in PRICES.items()}
            from_switch = (hours["datetime_utc"].dt.tz_convert(LOCAL) >= pd.Timestamp(SWITCH, tz=LOCAL)).to_numpy()

            # ---------------------------------------------------------------
            # 2. THE HOUR AND MONTH MEANS (from step 1 on; as in stages 2 to 4)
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

            # alpha_t, the pre-whitened wind error: the filter of stage 1 for this step and zone, applied as in stage 2
            # (without the constant)
            f = filters[(filters["step"] == step) & (filters["zone"] == zone) & (filters["lag"] > 0)]
            alpha = x.copy()
            for lag, a in zip(f["lag"].astype(int), f["coefficient"]):
                alpha[lag:] -= a * x[:-lag]
            alpha[:int(f["lag"].max())] = np.nan          # the first hours have no complete past

            # Step 7 on: the two parts of the wind error as in stages 1 and 4, each pre-whitened with its own filter of
            # stage 1 (without the constant, as alpha_t above)
            part_alpha = {}
            if SPLIT[step]:
                revision = (df[df["bidding_zone"] == zone].set_index("datetime_utc")[REVISION]
                            .reindex(hours["datetime_utc"]).interpolate(method="linear", limit_area="inside")
                            .to_numpy(float))
                if MEANS[step]:
                    revision = np.asarray(sm.OLS(revision, regressors).fit().resid)
                for part, series in {"revision": revision, "rest": x - revision}.items():
                    pf = split_filters[(split_filters["step"] == step) & (split_filters["zone"] == zone)
                                       & (split_filters["part"] == part) & (split_filters["lag"] > 0)]
                    a_series = series.copy()
                    for lag, a in zip(pf["lag"].astype(int), pf["coefficient"]):
                        a_series[lag:] -= a * series[:-lag]
                    part_alpha[part] = a_series[START:]

            for spread in SPREADS:
                y = hours[spread].to_numpy(float)
                model = estimates[(estimates["step"] == step) & (estimates["zone"] == zone)
                                  & (estimates["spread"] == spread)]
                b, r, s = int(model["b"].iloc[0]), int(model["r"].iloc[0]), int(model["s"].iloc[0])
                value = dict(zip(model["parameter"], model["estimate"]))

                # -----------------------------------------------------------
                # 3. PREDICTION ERRORS of the chosen model (the three lines of stage 4)
                # -----------------------------------------------------------
                # omega(B) from B^0 up: omega_k at position k (k hours after b), zeros where the model has none; from
                # step 4 on the model may have omega_24, one day after the wind error
                omega_ks = sorted(int(p.removeprefix("omega_")) for p in value if p.startswith("omega_"))
                omega = np.zeros(max(omega_ks) + 1)
                for k in omega_ks:
                    omega[k] = value[f"omega_{k}"]
                delta = [value[f"delta_{k}"] for k in range(1, r + 1)]
                noise_lags = [int(p.removeprefix("phi_")) for p in value if p.startswith("phi_")]
                wind_delayed = np.concatenate([np.zeros(b), x[:len(x) - b]])
                u = lfilter(omega, np.concatenate([[1.0], delta]), wind_delayed)   # the response
                # step 10 on: the lead, lead_1 wind_(t+1) (and from step 11 on lead_2 wind_(t+2)), if BIC chose it
                lead = sum(1 for p in value if p.startswith("lead_"))   # the hours of lead in the model
                for k in range(1, lead + 1):
                    u = u + value[f"lead_{k}"] * np.concatenate([x[k:], np.zeros(k)])   # as shifted(x, -k) in stage 4
                noise = y - value["c"] - u                                           # N_t
                eps = noise.copy()
                for lag in noise_lags:
                    eps[lag:] -= value[f"phi_{lag}"] * noise[:-lag]                     # eps_t
                eps = eps[START:]
                n = len(eps)
                band = 2 / np.sqrt(n)

                # -----------------------------------------------------------
                # 4. WHITENESS: the autocorrelation of eps_t and the Ljung–Box test
                # -----------------------------------------------------------
                r_ee = acf(eps, nlags=ACF_LAGS, fft=True)
                for k in range(1, ACF_LAGS + 1):
                    acf_rows.append({"step": step, "zone": zone, "spread": spread, "k": k, "r": float(r_ee[k]),
                                     "band": band})
                for m in LJUNG_BOX:
                    used = sum(1 for lag in noise_lags if lag <= m)    # the noise coefficients acting within 1..m
                    test = acorr_ljungbox(eps, lags=[m], model_df=used, return_df=True)
                    largest = 1 + int(np.argmax(np.abs(r_ee[1:m + 1])))
                    check_rows.append({"step": step, "zone": zone, "spread": spread, "test": "whiteness", "m": m,
                                       "Q": float(test["lb_stat"].iloc[0]), "df": m - used,
                                       "p_value": float(test["lb_pvalue"].iloc[0]),
                                       "largest_r": float(r_ee[largest]), "largest_k": largest, "band": band})

                # -----------------------------------------------------------
                # 5. INPUT: the cross-correlation r_ea(k) = corr(alpha_t, eps_(t+k))
                # -----------------------------------------------------------
                a_part = alpha[START:]                        # alpha_t in the same hours as eps_t
                da, de = a_part - a_part.mean(), eps - eps.mean()
                r_ea = {}
                for k in range(-CCF_LAGS, CCF_LAGS + 1):
                    if k >= 0:
                        c = (da[:n - k] * de[k:]).sum() / n
                    else:
                        c = (da[-k:] * de[:n + k]).sum() / n
                    r_ea[k] = c / (da.std() * de.std())
                    ccf_rows.append({"step": step, "zone": zone, "spread": spread, "k": k, "r": r_ea[k],
                                     "band": band})
                for test_name, ks, df_q in [("input, k = 0..24", range(0, INPUT_LAGS + 1),
                                             INPUT_LAGS + 1 - (len(omega_ks) + r)),
                                            ("input, k = -24..-1", range(-INPUT_LAGS, 0), INPUT_LAGS - lead)]:
                    q = n * sum(r_ea[k] ** 2 for k in ks)
                    largest = max(ks, key=lambda k: abs(r_ea[k]))
                    check_rows.append({"step": step, "zone": zone, "spread": spread, "test": test_name,
                                       "m": INPUT_LAGS, "Q": q, "df": df_q, "p_value": float(chi2.sf(q, df_q)),
                                       "largest_r": r_ea[largest], "largest_k": largest, "band": band})

                # -----------------------------------------------------------
                # 6. WHERE IS THE LINK ONE HOUR BEFORE? (step 6 on)
                # -----------------------------------------------------------
                # The pairs (alpha_t, eps_(t-1)) for t = START+1 .. N-1, grouped by hour t: a low price in t or t-1,
                # and before / from the 15-minute day-ahead market
                if LINK_SPLIT[step]:
                    a_now, e_before = a_part[1:], eps[:-1]
                    groups = {"all hours": np.ones(len(a_now), bool),
                              "from 1 October 2025": from_switch[START + 1:],
                              "before 1 October 2025": ~from_switch[START + 1:]}
                    for name, price in price_of.items():
                        low = price <= LOW_PRICE
                        low = (low[START + 1:] | low[START:-1])          # hour t or t-1
                        groups[f"{name} price at or below 0"] = low
                        groups[f"{name} price above 0"] = ~low
                    for group, mask in groups.items():
                        n_group = int(mask.sum())
                        r_group = float(np.corrcoef(a_now[mask], e_before[mask])[0, 1]) if n_group > 2 else np.nan
                        link_rows.append({"step": step, "zone": zone, "spread": spread, "group": group,
                                          "hours": n_group, "share": n_group / len(a_now), "r": r_group,
                                          "band": 2 / np.sqrt(n_group) if n_group else np.nan})

                # -----------------------------------------------------------
                # 7. THE CHECKS OF THE SPLIT (step 7 on): the errors of the model with two inputs (stage 4, "split")
                # -----------------------------------------------------------
                if SPLIT[step]:
                    e_split = split_eps[(split_eps["step"] == step) & (split_eps["zone"] == zone)
                                        & (split_eps["spread"] == spread)].sort_values("i")["eps"].to_numpy(float)
                    n_s = len(e_split)
                    band_s = 2 / np.sqrt(n_s)
                    # whiteness of the errors, as in section 4
                    r_ss = acf(e_split, nlags=ACF_LAGS, fft=True)
                    for m in LJUNG_BOX:
                        used = sum(1 for lag in noise_lags if lag <= m)
                        test = acorr_ljungbox(e_split, lags=[m], model_df=used, return_df=True)
                        largest = 1 + int(np.argmax(np.abs(r_ss[1:m + 1])))
                        split_rows.append({"step": step, "zone": zone, "spread": spread, "part": "both",
                                           "test": "whiteness", "m": m, "Q": float(test["lb_stat"].iloc[0]),
                                           "df": m - used, "p_value": float(test["lb_pvalue"].iloc[0]),
                                           "largest_r": float(r_ss[largest]), "largest_k": largest, "band": band_s})
                    # each part: its link with the errors after it (k = 0..24) and before it (k = -24..-1), as in
                    # section 5, and the link one hour before (k = -1)
                    n_response = len(omega_ks) + r            # the response coefficients of each part
                    for part, a_p in part_alpha.items():
                        dp, ds = a_p - a_p.mean(), e_split - e_split.mean()
                        r_p = {}
                        for k in range(-INPUT_LAGS, INPUT_LAGS + 1):
                            c = (dp[:n_s - k] * ds[k:]).sum() / n_s if k >= 0 else (dp[-k:] * ds[:n_s + k]).sum() / n_s
                            r_p[k] = c / (dp.std() * ds.std())
                        for test_name, ks, df_q in [("input, k = 0..24", range(0, INPUT_LAGS + 1),
                                                     INPUT_LAGS + 1 - n_response),
                                                    ("input, k = -24..-1", range(-INPUT_LAGS, 0), INPUT_LAGS)]:
                            q = n_s * sum(r_p[k] ** 2 for k in ks)
                            largest = max(ks, key=lambda k: abs(r_p[k]))
                            split_rows.append({"step": step, "zone": zone, "spread": spread, "part": part,
                                               "test": test_name, "m": INPUT_LAGS, "Q": q, "df": df_q,
                                               "p_value": float(chi2.sf(q, df_q)), "largest_r": r_p[largest],
                                               "largest_k": largest, "band": band_s, "r_minus_1": r_p[-1]})
                        print(f"  [step {step}, {zone}] {spread} split, {part}: r(-1) = {r_p[-1]:+.3f}, before p = "
                              f"{chi2.sf(n_s * sum(r_p[k] ** 2 for k in range(-INPUT_LAGS, 0)), INPUT_LAGS):.3g}")

    # -------------------------------------------------------------------
    # 9. THE LINK AT QUARTER-HOUR RESOLUTION (step 8 on; see the docstring)
    # -------------------------------------------------------------------
    for step in STEPS:
        if QUARTERS[step]:
            quarter_resolution_rows += quarter_resolution(step)
            for zone in ZONES:
                for period in QUARTER_PERIODS:
                    ccf_part, test_part = quarter_check(df, step, zone, period)
                    quarter_ccf_rows += ccf_part
                    quarter_test_rows += test_part

    # -------------------------------------------------------------------
    # 10. SAVING
    # -------------------------------------------------------------------
    out = plot_dir / "tf_step_5"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(acf_rows).to_csv(out / "acf.csv", index=False)
    pd.DataFrame(ccf_rows).to_csv(out / "ccf.csv", index=False)
    pd.DataFrame(check_rows).to_csv(out / "checks.csv", index=False)
    pd.DataFrame(link_rows).to_csv(out / "link.csv", index=False)
    pd.DataFrame(split_rows).to_csv(out / "split_checks.csv", index=False)
    pd.DataFrame(quarter_ccf_rows).to_csv(out / "quarter_ccf.csv", index=False)
    pd.DataFrame(quarter_test_rows).to_csv(out / "quarter_tests.csv", index=False)
    pd.DataFrame(quarter_resolution_rows).to_csv(out / "quarter_resolution.csv", index=False)
