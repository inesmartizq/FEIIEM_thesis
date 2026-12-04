"""
tf_step_2.py — The new model, stage 2: the shape of the response, b, r and s (the "tf_step_2" step of main.py).

Stage 1 found a filter pi(B) that turns the wind error into white noise alpha_t. This stage applies the same filter to
each spread and reads the shape of the response from the cross-correlation of the two filtered series (Madsen 2008,
section 8.4).

The steps of the model (see tf_step_1.py, THE STEPS OF THE MODEL) all run through this file: step 0 with the series
as they are, step 1 with the hour and month means taken out of the wind error and of each spread first (section 2
below, the same dummies as in stage 1), step 2 as step 1 with the filter of stage 1 reaching up to six days back. From
step 1 on the spreads' means are saved for the page.

WHY THE SAME FILTER ON THE SPREAD
    The model is spread_t = c + h(B) wind_t + N_t. Applying pi(B) to both sides gives

        beta_t = pi(B) spread_t = h(B) alpha_t + pi(B) N_t

    alpha_t is white, so the correlation of alpha_t with beta_(t+k) picks out one coefficient of h(B) at a time:

        h_k = r_ab(k) * s_beta / s_alpha                                (Madsen eq. 8.69)

        r_ab(k)   the correlation of alpha_t with beta_(t+k): the spread k hours after the new part of the wind error
        s_alpha   the standard deviation of alpha_t (MW)
        s_beta    the standard deviation of beta_t (EUR/MWh)

    Without the filter, the memory of the wind error would smear each h_k over the neighbouring lags. A constant
    does not change a correlation, so the filter is applied without its constant.

HOW THE SHAPE IS READ: b, s AND r (Madsen 8.2, Figure 8.4)
    The response is written omega(B) B^b / delta(B):
        b   the delay: the first hour in which the spread reacts (b = 0: in the hour of the wind error itself)
        s   omega(B) = omega_0 + omega_1 B + ... + omega_s B^s: how many hours after b the spread reacts directly
        r   delta(B) = 1 + delta_1 B + ... + delta_r B^r: whether the response then fades out slowly (r = 1) or
            stops (r = 0)
    A correlation is significant at about 5 % when it lies outside +-2/sqrt(N) (Madsen 6.6.2, 8.4). Only the first
    six hours after the wind error are read (k = 0 .. 5): the intraday and balancing markets settle the hour itself,
    so a response that starts later is not expected, and among the 25 lags 0 .. 24 one or two correlations lie
    outside the band by chance alone (1 in 20).
        b = the first significant lag in k = 0 .. 5 (none: no response is visible)
        s = the last significant lag in b .. 5, minus b (a lag inside the band in between does not end the response)
        r is not read here: a slow fade and a sharp stop can look alike in noisy correlations, so stage 4 estimates
            both (r = 0 and r = 1) and lets BIC choose.

THE NEGATIVE LAGS
    The correlation of alpha_t with beta_(t+k) at k < 0 is the spread BEFORE the wind error. In an open loop it is zero
    (Choosing the model, section 3). The test: Q = N * sum_(k=-24..-1) r_ab(k)^2, chi-square with 24 degrees of freedom
    when there is no link (Madsen Theorem 6.2).
    From step 10 on, stage 4 may give the response one coefficient one hour BEFORE the wind error (the lead, k = -1).
    Where the chosen model has it, the question for this stage becomes whether the spread moves earlier still, so the
    same test is also computed without that lag: Q = N * sum_(k=-24..-2) r_ab(k)^2, chi-square(23) ("beyond the lead";
    computed for every step, read by the page only where the model has the lead). From step 11 on the lead may reach
    two hours (k = -1 and -2), so the test is also computed beyond both: k = -24 .. -3, chi-square(22).

IS THE BAND RIGHT? THE BRACKET OF THEOREM 9.6 (added in step 2, computed for every step)
    The band +-2/sqrt(N) holds when one of the two series is white noise. The filter of stage 1 fails its whiteness
    test, so alpha_t keeps a little memory. Whether that memory matters for the band depends on the spread too: for two
    series with no link between them (Madsen Theorem 9.6, after Bartlett 1946),

        N Var[r_ab(k)] = 1 + 2 sum_(h=1..200) r_aa(h) r_bb(h)          "the bracket"

        r_aa(h)   the autocorrelation of alpha_t at lag h (what the filter left)
        r_bb(h)   the autocorrelation of beta_t at lag h (the filtered spread)

    Each term is large only where BOTH series still remember the same lag. With a bracket of 1 the band is right; with
    a bracket of 1.1 the true band is sqrt(1.1) = 1.05 times as wide, and so on. The sum runs to 200 hours, as in
    Choosing the model, section 2 (open_loop.py), so it covers the leftovers at whole days up to one week back. It is
    computed before the filter (X_t and Y_t) and after it (alpha_t and beta_t).

WHAT THIS FILE DOES (for every step; in every step for DK1 and DK2, DA-ID and ID-BAL)
    1. Data              the wind error and the spreads of the analysis year; gaps filled as in stage 1
    2. Means             from step 1 on: the hour and month means taken out of the wind error and of each spread
    3. Filtering         the filter of stage 1 (filter.csv) applied to the wind error (alpha_t) and the spread (beta_t)
    4. Cross-correlation r_ab(k) for k = -48 ... 48, and its band +-2/sqrt(N)
    5. Impulse response  h_k = r_ab(k) s_beta / s_alpha for k = 0 ... 24, per 100 MW of wind error
    6. The shape         b and s read from the significant correlations; the test at the negative lags; the bracket
                         of Theorem 9.6 before and after the filter
    7. Saving            CSV files, read by tf_step_3.py, tf_step_4.py and the web step

OUTPUT (plots/<name>/tf_step_2/; every row starts with its step)
    calendar.csv from step 1 on, per zone, spread, calendar (hour / month) and value: the average spread at that hour
                 of the day or in that month, and the share of the spread's variance the means explain (R^2)
    ccf.csv      per zone, spread and lag k = -48..48: r_ab(k) and the band
    impulse.csv  per zone, spread and lag k = 0..24: h_k and the band of h_k, both per 100 MW of wind error
    shape.csv    per zone and spread: N, the band, the significant lags 0..24, b, s, the test at the negative lags (and
                 beyond the lead, k = -24..-2), and the bracket of Theorem 9.6 before the filter (bracket_before) and
                 after it (bracket_after)
"""

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.stats import chi2
from statsmodels.tsa.stattools import acf

# main.py deletes these folders under plots/<name>/ before the step runs, so no old result is left behind
FOLDERS = ["tf_step_2"]

# ---------------------------------------------------------------------------
# SETTINGS OF STAGE 2
# ---------------------------------------------------------------------------
WIND = "c_wind_total_err"   # the input X_t (MW)
DA_ID = "x_da_id_spread"    # an output: day-ahead price minus intraday price (EUR/MWh)
ID_BAL = "x_id_bal_spread"  # an output: intraday price minus imbalance price (EUR/MWh)
SPREADS = [DA_ID, ID_BAL]
ZONES = ["DK1", "DK2"]
LOCAL = "Europe/Copenhagen"
YEAR = ("2025-03-19", "2026-03-19")  # the analysis year, as in stage 1

STEPS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]   # the steps of the model, as in stage 1
MEANS = {step: step >= 1 for step in STEPS}  # per step: are the hour and month means taken out first?
CALENDAR = ["fe_hour", "fe_month_of_sample"]  # the hour and month labels, as in stage 1

CCF_LAGS = 48               # the cross-correlation from 48 hours before to 48 hours after the wind error
IDENT_LAGS = 24             # h_k is shown for the lags 0 .. 24
READ_LAGS = 6               # b and s are read from the first six lags, k = 0 .. 5
NEGATIVE_LAGS = 24          # the test at the negative lags: k = -24 .. -1 (and beyond the lead: k = -24 .. -2)
PER = 100.0                 # h_k is reported per 100 MW of wind error
BRACKET_LAGS = 200          # the sum of the bracket of Theorem 9.6 runs over h = 1 .. 200, as in Choosing the model


def bracket(x: np.ndarray, y: np.ndarray) -> float:
    """The bracket of Theorem 9.6: 1 + 2 sum_(h=1..200) r_xx(h) r_yy(h), with r the autocorrelation of each series
    (statsmodels acf). N times the variance of the cross-correlation of two series with no link between them."""
    r_x = acf(x, nlags=BRACKET_LAGS, fft=True)[1:]   # r_xx(1) ... r_xx(200); [0] is r(0) = 1
    r_y = acf(y, nlags=BRACKET_LAGS, fft=True)[1:]
    return float(1 + 2 * (r_x * r_y).sum())


def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """Stage 2 for every step, DK1 and DK2. The arguments are those of tf_step_1.run; the filter is read from
    tf_step_1."""
    if dataframe:
        from dataframe import building
        df = building.load_dataframe(dataframe, spec)
    filters = pd.read_csv(plot_dir / "tf_step_1" / "filter.csv")   # the filters of stage 1, one row per coefficient

    calendar_rows = []
    ccf_rows = []
    impulse_rows = []
    shape_rows = []

    for step in STEPS:
        for zone in ZONES:

            # ---------------------------------------------------------------
            # 1. DATA (as in stage 1, with the two spreads)
            # ---------------------------------------------------------------
            hours = df[df["bidding_zone"] == zone].sort_values("datetime_utc").reset_index(drop=True)
            hours = hours[["datetime_utc", WIND, *SPREADS, *CALENDAR]].copy()
            hours[[WIND, *SPREADS]] = hours[[WIND, *SPREADS]].interpolate(method="linear", limit_area="inside")
            hours = hours.dropna().reset_index(drop=True)
            local = hours["datetime_utc"].dt.tz_convert(LOCAL)
            inside = (local >= pd.Timestamp(YEAR[0], tz=LOCAL)) & (local < pd.Timestamp(YEAR[1], tz=LOCAL))
            hours = hours[inside].reset_index(drop=True)

            # ---------------------------------------------------------------
            # 2. THE HOUR AND MONTH MEANS (from step 1 on; as in stage 1, now for the spreads too)
            # ---------------------------------------------------------------
            # The same 35 dummies as in stage 1 (23 hours, 12 months; 00:00 and March 2025 left out), and for each
            # series least squares on a constant and the dummies: series_t = mu + mu_hour(t) + mu_month(t) + rest_t.
            # The rest replaces the series. For the spreads, the average at each hour and month and the R^2 are saved
            # for the page.
            if MEANS[step]:
                dummies = pd.concat([pd.get_dummies(hours[col].astype(int), prefix=col, drop_first=True, dtype=float)
                                     for col in CALENDAR], axis=1)
                regressors = sm.add_constant(dummies.to_numpy())
                month_of = hours["datetime_utc"].dt.tz_convert(LOCAL).dt.strftime("%Y-%m").to_numpy()   # e.g. 2025-03
                for col in [WIND, *SPREADS]:
                    means = sm.OLS(hours[col].to_numpy(float), regressors).fit()
                    hours[col] = np.asarray(means.resid)
                    if col in SPREADS:
                        clock = np.asarray(means.fittedvalues)
                        for calendar in CALENDAR:
                            labels = hours[calendar].astype(int).to_numpy()
                            for value in np.unique(labels):
                                inside_value = labels == value
                                calendar_rows.append({
                                    "step": step, "zone": zone, "series": col, "calendar": calendar,
                                    "value": int(value),
                                    "month": month_of[inside_value][0] if calendar == "fe_month_of_sample" else "",
                                    "mean": float(clock[inside_value].mean()), "explained": float(means.rsquared)})

            # ---------------------------------------------------------------
            # 3. FILTERING: pi(B) applied to the wind error and to each spread
            # ---------------------------------------------------------------
            # The coefficients a_l of stage 1 for this step and zone (lag 0, the constant, is left out: it does not
            # change a correlation).
            coefficients = filters[(filters["step"] == step) & (filters["zone"] == zone) & (filters["lag"] > 0)]
            lags = coefficients["lag"].to_numpy(int)
            a = coefficients["coefficient"].to_numpy(float)
            first = lags.max()   # the first hour with a complete past for every lag

            def prewhiten(series: np.ndarray) -> np.ndarray:
                """pi(B) series_t = series_t - a_1 series_(t-l1) - a_2 series_(t-l2) - ..., for t = first .. N-1."""
                out = series[first:].copy()
                for lag, coef in zip(lags, a):
                    out -= coef * series[first - lag:len(series) - lag]
                return out

            alpha = prewhiten(hours[WIND].to_numpy(float))   # the new part of the wind error (MW)
            n = len(alpha)                             # N: the hours with a filtered value
            band = 2 / np.sqrt(n)                      # +-2/sqrt(N): the band of a correlation with no link

            for spread in SPREADS:
                beta = prewhiten(hours[spread].to_numpy(float))   # the spread through the same filter (EUR/MWh)

                # -----------------------------------------------------------
                # 4. CROSS-CORRELATION r_ab(k) = corr(alpha_t, beta_(t+k))
                # -----------------------------------------------------------
                # c_ab(k) = (1/N) sum_t (alpha_t - mean alpha)(beta_(t+k) - mean beta), and r_ab(k) = c_ab(k) /
                # (s_alpha s_beta) (Madsen eq. 6.4 and 8.4). k > 0: the spread after the wind error; k < 0: before.
                da, db = alpha - alpha.mean(), beta - beta.mean()
                s_alpha, s_beta = da.std(), db.std()
                r = {}
                for k in range(-CCF_LAGS, CCF_LAGS + 1):
                    if k >= 0:
                        c = (da[:n - k] * db[k:]).sum() / n
                    else:
                        c = (da[-k:] * db[:n + k]).sum() / n
                    r[k] = c / (s_alpha * s_beta)
                    ccf_rows.append({"step": step, "zone": zone, "spread": spread, "k": k, "r": r[k], "band": band})

                # -----------------------------------------------------------
                # 5. IMPULSE RESPONSE h_k = r_ab(k) s_beta / s_alpha, per 100 MW of wind error (Madsen eq. 8.69)
                # -----------------------------------------------------------
                for k in range(IDENT_LAGS + 1):
                    impulse_rows.append({"step": step, "zone": zone, "spread": spread, "k": k,
                                         "h": PER * r[k] * s_beta / s_alpha,          # EUR/MWh per 100 MW
                                         "h_band": PER * band * s_beta / s_alpha})    # the band, in the same unit

                # -----------------------------------------------------------
                # 6. THE SHAPE: b and s from the significant correlations at k = 0 .. 5
                # -----------------------------------------------------------
                significant = [k for k in range(IDENT_LAGS + 1) if abs(r[k]) > band]   # all of 0 .. 24, for the page
                early = [k for k in significant if k < READ_LAGS]                      # the ones that are read
                if early:
                    b = early[0]                 # the delay: the first significant lag
                    s = early[-1] - b            # the direct response lasts until the last significant lag
                else:
                    b, s = None, None            # no significant lag in the first six hours: no response to read

                # The negative lags: Q = N sum r_ab(k)^2, k = -24 .. -1, chi-square(24) if the spread does not move
                # first
                q_negative = n * sum(r[k] ** 2 for k in range(-NEGATIVE_LAGS, 0))
                # The same without k = -1, the lag the lead of stage 4 holds from step 10 on: chi-square(23)
                q_beyond = n * sum(r[k] ** 2 for k in range(-NEGATIVE_LAGS, -1))
                # ... and without k = -1 and -2, the lags a lead of two hours holds from step 11 on: chi-square(22)
                q_beyond_2 = n * sum(r[k] ** 2 for k in range(-NEGATIVE_LAGS, -2))

                # Is the band right? The bracket of Theorem 9.6 before the filter (the wind error X_t and the spread
                # Y_t, all hours of the year) and after it (alpha_t and beta_t). 1: the band +-2/sqrt(N) is right.
                before = bracket(hours[WIND].to_numpy(float), hours[spread].to_numpy(float))
                after = bracket(alpha, beta)

                shape_rows.append({"step": step, "zone": zone, "spread": spread, "hours": n, "band": band,
                                   "significant": " ".join(str(k) for k in significant),
                                   "b": b, "s": s,
                                   "negative_outside": sum(abs(r[k]) > band for k in range(-NEGATIVE_LAGS, 0)),
                                   "q_negative": q_negative, "df_negative": NEGATIVE_LAGS,
                                   "p_negative": float(chi2.sf(q_negative, NEGATIVE_LAGS)),
                                   "q_negative_beyond": q_beyond, "df_negative_beyond": NEGATIVE_LAGS - 1,
                                   "p_negative_beyond": float(chi2.sf(q_beyond, NEGATIVE_LAGS - 1)),
                                   "q_negative_beyond_2": q_beyond_2, "df_negative_beyond_2": NEGATIVE_LAGS - 2,
                                   "p_negative_beyond_2": float(chi2.sf(q_beyond_2, NEGATIVE_LAGS - 2)),
                                   "bracket_before": before, "bracket_after": after})
                print(f"  [step {step}, {zone}] {spread}: significant lags {significant[:8]}"
                      f"{' ...' if len(significant) > 8 else ''}; b = {b}, s = {s}; "
                      f"negative lags p = {chi2.sf(q_negative, NEGATIVE_LAGS):.3g}; "
                      f"bracket {before:.2f} -> {after:.3f}")

    # -------------------------------------------------------------------
    # 7. SAVING
    # -------------------------------------------------------------------
    out = plot_dir / "tf_step_2"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(calendar_rows).to_csv(out / "calendar.csv", index=False)
    pd.DataFrame(ccf_rows).to_csv(out / "ccf.csv", index=False)
    pd.DataFrame(impulse_rows).to_csv(out / "impulse.csv", index=False)
    pd.DataFrame(shape_rows).to_csv(out / "shape.csv", index=False)
