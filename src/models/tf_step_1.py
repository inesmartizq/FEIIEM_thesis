"""
tf_step_1.py — The new model, stage 1: pre-whitening the wind forecast error (the "tf_step_1" step of main.py).

The new model is the Box–Jenkins transfer function of Madsen (2008), Time Series Analysis, chapter 8:

    spread_t = c + h(B) wind_t + N_t

h(B) = h_0 + h_1 B + h_2 B^2 + ... is the response of the spread to the wind error (B is the backshift operator:
B wind_t = wind_(t-1)), and N_t is everything else that moves the spread, with its own memory. It is estimated in six
stages, one file per stage, each reading what the stage before saved:

    stage 1  pre-whitening the wind error             (this file; Madsen 8.4)
    stage 2  the shape of the response: b, r and s    (tf_step_2.py; Madsen 8.4)
    stage 3  the noise model                          (tf_step_3.py; Madsen 6.5)
    stage 4  estimation of the candidates             (tf_step_4.py; Madsen 8.6.3)
    stage 5  model checking                           (tf_step_5.py; Madsen 8.7)
    stage 6  the effect                               (tf_step_6.py; Madsen 8.10, Example 8.1)

Only the wind forecast error and the two spreads, on the analysis year 19 March 2025 to 18 March 2026, for DK1 and
DK2. No segments and no allowance for the extreme hours yet.

THE STEPS OF THE MODEL (the reason for each step is kept here)
    The model is built in steps, as the VAR was. Each step is a version of the whole model and runs through all six
    stages; every output row carries its step, and the page shows one step at a time.
    Step 0 (30 November 2026): the series as they are. It failed its checks: the filter of this stage left memory at
        whole days back in both zones, the prediction errors of stage 5 kept a memory at about one day (DA-ID in both
        zones, ID-BAL in DK1), ID-BAL in DK2 was still linked to the wind error 24 hours after it, and ID-BAL moved one
        hour before the wind error in both zones.
    Step 1 (30 November 2026): the hour and month means are taken out of every series first (section 2 below), as
        Choosing the model, section 1, decided. A fixed daily and monthly pattern shared by the wind error and the
        spreads was the most likely cause of the leftovers at whole days. Everything else is as in step 0.
        Result: the leftovers shrank but the filter still failed its check, the largest 5 and 6 days back (120 and 144
        hours), which no candidate could reach: they went up to two days and one week back.
    Step 2 (30 November 2026): as step 1, but the seasonal filter candidates of this stage may also use the same hours
        three, four, five and six days back (SEASONAL_DAYS below), so that the filter can remove a leftover at 5 or 6
        days. Only the filter changes: the noise candidates of stage 3 stay as in step 1. Stage 2 also computes the
        bracket of Theorem 9.6 for every step, to see whether a leftover that remains still matters for its band.
        Result: BIC kept the filter of step 1 (the far days cost more than they gain), and the bracket after the filter
        is 0.99 to 1.01 in every step, so the leftovers do not matter for the band of stage 2.
    Step 3 (30 November 2026): as step 2, but the noise candidates of stage 3 may also take the hour before each whole
        day (23 and 47 hours back; see tf_step_3.py), because what the noise models left kept its largest
        autocorrelation at 23 hours for DA-ID in both zones. This stage is the same as in step 2.
        Result: BIC took the 23-hour lag for DA-ID in both zones and the leftover at 23 hours went away, but the errors
        of DA-ID still failed the whiteness test on smaller leftovers at other lags; ID-BAL was unchanged.
    Step 4 (1 December 2026): as step 3, but every candidate shape of stage 4 also comes with one more response
        coefficient, omega_24, the response one day after the wind error (see tf_step_4.py), because the prediction
        errors of ID-BAL in DK2 were still linked to the wind error 24 hours before them. This stage is the same as in
        step 3.
        Result: BIC turned omega_24 down in all four pairs (4 to 9 points worse), so every number is as in step 3. In
        DK2 ID-BAL, where it came closest, omega_24 is +2.4 +- 1.1 EUR/MWh per 100 MW.
    Step 5 (1 December 2026): no change to the model. Stage 4 also computes, for each response coefficient, the
        bracket of Theorem 9.6 for its standard error (see tf_step_4.py): whether the memory left in the prediction
        errors (the failed whiteness test) makes the standard errors too small. A failed test whose bracket shows that
        it does not matter no longer blocks reading the response (the page: "fails, harmless"). This stage is the same
        as in step 4.
        Result: the brackets are 0.94 to 1.02, so the memory left changes the standard errors by at most 1 %; DA-ID
        can be read in both zones. ID-BAL is still blocked by failures 3 and 4.
    Step 6 (1 December 2026): no change to the model, which stays an open loop. ID-BAL moves one hour before the wind
        error (failure 4) and in DK2 its errors are linked to the wind error after it (failure 3). Step 6 asks whether
        the response depends on these links, and where the link before the wind error comes from: stage 4 estimates the
        model again with the links added and without the low-price hours, stage 5 looks at the link within groups of
        hours (low prices; before and from the 15-minute day-ahead market). This stage is the same as in step 5.
        Result: the link is not curtailment and not the day-ahead switch, but the response of ID-BAL depends on it.
    Step 7 (1 December 2026): no change to the model. The wind error is split by Energinet's 1-hour-ahead forecast
        (made about one hour before each hour) into the revision, what the newer forecast already saw (day-ahead
        forecast minus 1-hour forecast), and the rest, what stays a surprise until the hour itself (1-hour forecast
        minus actual); revision + rest = X_t. The market trades on newer forecasts, so if the link one hour before the
        wind error is the market seeing the wind news early, it should belong to the revision, not to the rest. This
        stage pre-whitens each part with its own filter (section 6), chosen as the filter of X_t.
        Result: the link sits in the rest, not in the revision, so it is not the newer forecast. DA-ID reacts to the
        revision, ID-BAL to the rest.
    Step 8 (1 December 2026): no change to the model. The hourly series are averages of quarter-hours, and averaging can
        create a lead that is not there at the finer resolution. Stage 5 computes the link of ID-BAL with the wind error
        again quarter by quarter (tf_step_5.py, section 9). This stage is the same as in step 7.
        Result: the one-hour link is mostly the averaging of a lead of 15 to 30 minutes into hours; the short lead
        remains, before and after the day-ahead switch.
    Step 9 (1 December 2026): the segments of Choosing the model, section 4 (option 3): the year split at the rule
        changes of 2 June and 1 October 2025 into A, B and C, each with its own daily pattern, noise model and variance,
        and the F-test whether the response to the wind error is the same in all (tf_step_4.py, section 7). The model
        of steps 1 to 8 stays as it is. This stage is the same as in step 8.
        Result: the same response in all segments, except ID-BAL in DK2, where the difference depends on the link.
    Step 10 (1 December 2026; step 11 on the page): the response may start one hour before the wind error. Every
        candidate shape of stage 4 also comes with one more term, lead_1 wind_(t+1), and BIC chooses (see
        tf_step_4.py), because ID-BAL moves one hour before the wind error in both zones (failure 4) and its response
        depends on that link (step 6). Steps 6 to 9 found no feedback behind it: it is not curtailment, not after mFRR
        down-regulation, not the day-ahead switch and not Energinet's newer forecast, and mostly the hourly averaging of
        a lead of 15 to 30 minutes; it is not one-sided either, as a feedback through wind turned down would be. If the
        lead is timing, the model needs the term; if it were a feedback with a delay, the model of step 9 would be the
        consistent one (the direct approach of closed-loop identification), so the two are read as a range. The
        analyses of steps 6 to 9 (the link by groups, the split, the quarter-hours, the segments) are not repeated; the
        check of the links left out (stage 4, section 5) is, now with the lags at which the errors are still linked to
        the wind error. This stage is the same as in step 9.
        Result: BIC took the lead for ID-BAL in both zones, not for DA-ID. ID-BAL in DK2 can be read. In DK1 the errors
        are still linked to the wind error at a few lags before it, and with those links added the lead splits between
        one and two hours before (the same-hour effect hardly moves), so by the rule its response is not a result yet.
    Step 11 (1 December 2026; step 12 on the page): the lead may reach two hours before the wind error. Every candidate
        shape of stage 4 also comes with lead_1 and lead_2 (wind_(t+1) and wind_(t+2)), and BIC chooses among none, one
        and two hours of lead, because in DK1 the lead of step 10 depended on the link two hours before. The rule of the
        checks does not change: if BIC turns lead_2 down, DK1 stays as in step 10 and its failure is stated as a
        limitation. This stage is the same as in step 10.
        Result: BIC turned lead_2 down in all four pairs, so every number is as in step 10; ID-BAL in DK1 is stated as
        a limitation.
    Step 12 (1 December 2026; step 13 on the page): no change to the model, which is that of step 11. Failure 5: the
        standard errors and the F-tests assume errors of a similar size, and the extreme hours remain in the errors
        (Choosing the model, section 11). The block wild bootstrap (tf_bootstrap.py) measures the uncertainty without
        that assumption: whole weeks of errors with random signs, the model estimated again for every draw. It gives
        the standard errors and bands of the response, the p-value of the F-test of stage 6, and the segment F-tests
        of step 9 again, now on the model with the lead. This stage is the same as in step 11.
    Step 13 (1 December 2026; step 14 on the page): no change to the model. Least squares gives the effect on the
        average spread, the extreme hours included; stage 4 (section 4b) also gives the Huber estimate, the effect in
        a typical hour (Choosing the model, section 11, option 3), and, as a sensitivity analysis only, the model on
        the spreads capped at their 1st and 99th percentiles (option 4). This stage is the same as in step 12.
        Result: the effect in a typical hour is half to two thirds of the least-squares one, with the same sign.
    Step 14 (2 December 2026; step 15 on the page): no change to the model. The cross-correlation tests of stages 2
        and 5 (is the spread linked to the wind error before or after it?) and their band +-2/sqrt(N) assume errors of
        a similar size, as the F-tests did before step 12. The block wild bootstrap (tf_bootstrap.py) gives them the
        same yardstick as the F-tests: p-values and a band for each lag from the draws, and the check of the links left
        out with the lags outside that band, measured in the standard errors of the bootstrap. The tests and the rules
        stay as they are. This stage is the same as in step 13.
    Step 15 (2 December 2026; step 16 on the page): no change to the model. The check on hours not used for
        estimation (Choosing the model, section 10, option 5; tf_step_6.py, section 7): the model is estimated on three
        weeks of every month and predicts the fourth, one hour ahead, with and without the wind error, four times. The
        effect counts if it also lowers the prediction errors on the hours left out. This stage is the same as in
        step 14.

THE HOUR AND MONTH MEANS (from step 1 on; Madsen 5.6.4, eq. 5.132)
    Part of every series only follows the clock. The wind error has its own daily shape and its own level month by
    month (in the analysis year the clock explains 22 % of it in DK1 and 10 % in DK2); the spreads differ between the
    night and the evening peak. That part surprises nobody, and two series that both follow the clock move together
    even when neither moves the other. So each series is regressed by least squares on a constant and calendar dummies,

        series_t = mu + mu_hour(t) + mu_month(t) + rest_t

    and only the rest is kept. The dummies are those of step 2 of the VAR: fe_hour (23 dummies, 00:00 left out) and
    fe_month_of_sample (12 dummies: the 13 months of the analysis year, with March 2025 and March 2026 apart, March 2025
    left out). In step 1, X_t is the wind error after its means. Stages 2 to 6 take the same means out of the wind
    error and of the spreads before they use them.
    The dummies come from the clock, not from the market, so they cannot carry a feedback from the spreads to the wind
    error, and they leave the hour-to-hour surprises of the wind error untouched. Their 36 parameters (with the
    constant) are estimated from about 8,700 hours: about 365 hours behind each hour-of-day mean and at least 300
    behind each month mean.

WHY PRE-WHITENING
    The wind error has a long memory: a forecast that is too high in one hour is usually too high in the next hours
    as well. Its correlation with a spread at lag k therefore mixes the effect at lag k with the effects at the
    neighbouring lags, and the usual band +-2/sqrt(N) is too narrow (Madsen 8.4, Theorem 9.6). The cure: find a
    filter pi(B) that turns the wind error into white noise,

        alpha_t = pi(B) wind_t = wind_t - a_1 wind_(t-1) - a_2 wind_(t-2) - ...

    alpha_t is the "new" part of the wind error in hour t: what its past did not predict. In stage 2 the same filter
    is applied to the spread, and the cross-correlation of the two filtered series shows the shape of the response
    directly (Madsen eq. 8.69).

HOW THE FILTER IS CHOSEN
    pi(B) is an autoregression (AR) fitted by least squares. The candidates:
        - plain AR(p): the last p hours, p = 1 ... 60
        - seasonal AR: the last p hours (p = 1 ... 6), plus the same hours one day back (lags 24 ... 24 + p),
          two days back (48 ... 48 + p) and/or one week back (168 ... 168 + p). The wind error has a daily rhythm
          (the forecast is made once a day), so its past one day back may matter (Madsen 6.5.1). From step 2 on the
          days back go on up to six: the days 1 ... d back for d = 0 ... 6 (with d = 6 the lags 144 ... 144 + p too)
    They are compared by BIC (Madsen eq. 6.103):

        BIC = N ln(sigma^2) + n ln(N)

        N        the hours used (the same for every candidate)
        sigma^2  the residual variance: what the filter leaves unexplained
        n        the number of parameters: a constant and one coefficient per lag

    The lowest BIC wins. BIC rather than AIC, because AIC accepts too many parameters when N is large (Madsen 6.5.3).
    The chosen filter is checked: its residuals alpha_t should be white, with autocorrelations inside +-2/sqrt(N)
    and a portmanteau (Ljung–Box) test that does not reject (Madsen 6.6.2).

WHAT THIS FILE DOES (for every step, and in every step for DK1 and DK2)
    1. Data         the wind error of the analysis year; gaps filled by linear interpolation, as in var_step_0
    2. Means        from step 1 on: the hour and month means taken out of the wind error
    3. Candidates   every candidate filter fitted on the same hours, and its BIC
    4. The filter   the candidate with the lowest BIC, and its residuals alpha_t
    5. Check        the autocorrelation of the wind error before and after the filter; the Ljung–Box test
    6. The split    in steps 7 to 9: the revision and the rest, each with its own filter (chosen as in sections 3-4)
    7. Saving       CSV files, read by tf_step_2.py and by the web step

All fits use statsmodels (statsmodels.api.OLS for the means, statsmodels.tsa.ar_model.AutoReg for the filters: both
least squares).

OUTPUT (plots/<name>/tf_step_1/; every row starts with its step)
    calendar.csv    from step 1 on, per zone, calendar (hour / month) and value (for a month also its name, e.g.
                    2025-03): the average wind error at that hour of the day or in that month, and the share of the
                    wind error's variance the means explain (R^2)
    candidates.csv  per zone and candidate (p, days, week): the number of parameters, sigma^2, BIC, chosen or not
    filter.csv      per zone: the chosen filter, one row per coefficient (lag 0 = the constant)
    acf.csv         per zone and series (the wind error X_t / alpha_t after the filter): lag k, r(k)
    whiteness.csv   per zone and m: the Ljung–Box statistic Q on alpha_t at lags 1..m, its degrees of freedom, p-value
    week.csv        per zone: one week of the wind error (as it is, and X_t) and of alpha_t, hour by hour
    filter_split.csv  from step 7 on, per zone and part (revision / rest): the chosen filter, one row per coefficient
    whiteness_split.csv  from step 7 on, per zone, part and m: the Ljung–Box test of the part's alpha_t, and the part's
                    share of the variance of X_t
"""

import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.stats.diagnostic import acorr_ljungbox
from statsmodels.tsa.ar_model import AutoReg
from statsmodels.tsa.stattools import acf

# main.py deletes these folders under plots/<name>/ before the step runs, so no old result is left behind
FOLDERS = ["tf_step_1"]

# ---------------------------------------------------------------------------
# SETTINGS OF STAGE 1
# ---------------------------------------------------------------------------
WIND = "c_wind_total_err"   # the input X_t: forecast minus actual (MW), > 0 = less wind than forecast
ZONES = ["DK1", "DK2"]      # one filter per bidding zone
LOCAL = "Europe/Copenhagen"  # the market's clock: the analysis year starts and ends at local midnight
YEAR = ("2025-03-19", "2026-03-19")  # the analysis year: first local day, first local day after (Choosing the model)

# The steps of the model (see THE STEPS OF THE MODEL above), the same in all six files: each step runs this whole file.
STEPS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]  # the step column of every CSV; the page shows step k as "Step k + 1"
MEANS = {step: step >= 1 for step in STEPS}  # per step: are the hour and month means taken out first (section 2)?
# per step: the wind error split by the 1-hour-ahead forecast (section 6)? An analysis of steps 7 to 9, not repeated in
# step 10, which changes the model
SPLIT = {step: 7 <= step <= 9 for step in STEPS}
REVISION = "c_wind_total_revision_1h_mw"     # the revision: day-ahead forecast - Energinet's 1-hour-ahead forecast
                                             # (MW); the rest is X_t - revision = 1-hour forecast - actual
CALENDAR = ["fe_hour", "fe_month_of_sample"]  # the hour and month labels of the dataframe (Copenhagen time), as in
                                              # var_step_2: their dummies give the hour and month means

PLAIN_MAX = 60              # the plain candidates: AR(1) ... AR(60)
SEASONAL_P = range(1, 7)    # the seasonal candidates: the last p = 1..6 hours ...
SEASONAL_DAYS = {0: (0, 1, 2),                  # ... plus the same hours on the d days before (d = 0, 1 or 2) ...
                 1: (0, 1, 2),
                 2: (0, 1, 2, 3, 4, 5, 6),      # ... from step 2 on up to six days back (d = 0 ... 6) ...
                 3: (0, 1, 2, 3, 4, 5, 6),
                 4: (0, 1, 2, 3, 4, 5, 6),
                 5: (0, 1, 2, 3, 4, 5, 6),
                 6: (0, 1, 2, 3, 4, 5, 6),
                 7: (0, 1, 2, 3, 4, 5, 6),
                 8: (0, 1, 2, 3, 4, 5, 6),
                 9: (0, 1, 2, 3, 4, 5, 6),
                 10: (0, 1, 2, 3, 4, 5, 6),
                 11: (0, 1, 2, 3, 4, 5, 6),
                 12: (0, 1, 2, 3, 4, 5, 6),
                 13: (0, 1, 2, 3, 4, 5, 6),
                 14: (0, 1, 2, 3, 4, 5, 6),
                 15: (0, 1, 2, 3, 4, 5, 6)}
SEASONAL_WEEK = (False, True)  # ... and with or without one week back
HOLD_BACK = 174             # the largest lag of any candidate (168 + 6): every candidate is fitted on the hours from
                            # here on, so that all of them explain the same N hours and their BIC can be compared
ACF_LAGS = 168              # the autocorrelations are shown up to one week back
LJUNG_BOX = [24, 48, 168]   # the Ljung–Box test of alpha_t at lags 1..m for these m
SHOW_WEEK = "2025-10-06"    # the first local day (a Monday) of the week shown hour by hour


def candidate_lags(p: int, days: int, week: bool) -> list:
    """The lags of one candidate filter: 1..p, then 24k .. 24k + p for k = 1..days, then 168 .. 168 + p if week."""
    lags = list(range(1, p + 1))
    for k in range(1, days + 1):
        lags += list(range(24 * k, 24 * k + p + 1))
    if week:
        lags += list(range(168, 168 + p + 1))
    return sorted(set(lags))


def fit_candidates(x: np.ndarray, step: int) -> list:
    """Every candidate filter of this step fitted to the series x by least squares, on the same hours (sections 3 and
    6): the plain ARs and the seasonal ones, each with its lags, its fit, N, n, sigma^2 and BIC (Madsen eq. 6.103)."""
    grid = [(p, 0, False) for p in range(1, PLAIN_MAX + 1)]        # the plain ARs
    grid += [(p, days, week) for p in SEASONAL_P for days in SEASONAL_DAYS[step] for week in SEASONAL_WEEK
             if days or week]                                     # the seasonal ARs (not the plain ones again)
    fits = []
    for p, days, week in grid:
        lags = candidate_lags(p, days, week)
        result = AutoReg(x, lags=lags, trend="c", hold_back=HOLD_BACK).fit()
        n_hours = int(result.nobs)                 # N: the hours explained
        n_params = len(lags) + 1                   # n: one coefficient per lag and the constant
        sigma2 = float(result.sigma2)              # sigma^2 = sum of squared residuals / N
        bic = n_hours * np.log(sigma2) + n_params * np.log(n_hours)   # Madsen eq. 6.103
        fits.append({"p": p, "days": days, "week": week, "lags": lags, "result": result,
                     "n_params": n_params, "hours": n_hours, "sigma2": sigma2, "bic": bic})
    return fits


def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """Stage 1 for every step, DK1 and DK2.
    df         the hourly dataframe of every zone (one row per zone and hour)
    spec       the dataframe's variables; used only to load the dataframe below
    plot_dir   plots/<name>/; the CSV files go to plots/<name>/tf_step_1/
    dataframe  the dataframe that holds the analysis year (data/dataframes/<name>.csv), set in main.py"""
    if dataframe:
        from dataframe import building
        df = building.load_dataframe(dataframe, spec)
        if any(SPLIT.values()):
            # The revision (step 7) is not in the spec of the VAR's variables, so it is read on its own, with the spec of
            # the revision alone, and joined by hour and zone
            split = building.load_dataframe(dataframe, building.make_spec([REVISION], []))
            df = df.merge(split[["datetime_utc", "bidding_zone", REVISION]], on=["datetime_utc", "bidding_zone"],
                          how="left")

    # The rows of the output tables, filled step by step and zone by zone, and written to CSV at the end (section 6).
    calendar_rows = []
    candidate_rows = []
    filter_rows = []
    acf_rows = []
    whiteness_rows = []
    week_rows = []
    split_filter_rows = []   # step 7 on: the filters of the revision and the rest
    split_white_rows = []

    for step in STEPS:
        for zone in ZONES:

            # ---------------------------------------------------------------
            # 1. DATA
            # ---------------------------------------------------------------
            # The zone's rows in time order, the wind error, the calendar labels, and the local time of each hour.
            hours = df[df["bidding_zone"] == zone].sort_values("datetime_utc").reset_index(drop=True)
            hours = hours[["datetime_utc", WIND, *CALENDAR]].copy()
            # Missing hours are filled on the straight line between the hour before and the hour after the gap
            # (as in var_step_0): a filter needs an unbroken hourly series.
            hours[WIND] = hours[WIND].interpolate(method="linear", limit_area="inside")
            hours = hours.dropna().reset_index(drop=True)
            hours["local"] = hours["datetime_utc"].dt.tz_convert(LOCAL)
            # The analysis year: from local midnight on 19 March 2025 up to (not including) local midnight on 19 March
            # 2026.
            inside = ((hours["local"] >= pd.Timestamp(YEAR[0], tz=LOCAL))
                      & (hours["local"] < pd.Timestamp(YEAR[1], tz=LOCAL)))
            hours = hours[inside].reset_index(drop=True)
            raw = hours[WIND].to_numpy(float)   # the wind error as it is, hour by hour
            x = raw.copy()                      # X_t: as it is in step 0; after its means from step 1 on (section 2)

            # ---------------------------------------------------------------
            # 2. THE HOUR AND MONTH MEANS (from step 1 on)
            # ---------------------------------------------------------------
            if MEANS[step]:
                # One 0/1 column per hour of the day and per month of the analysis year (pd.get_dummies), made after
                # the year is cut, so only its 13 months appear. drop_first=True leaves out the first of each (00:00,
                # March 2025): the constant stands for them, and with every column kept they would add up to the
                # constant. 23 + 12 = 35 columns.
                dummies = pd.concat([pd.get_dummies(hours[col].astype(int), prefix=col, drop_first=True, dtype=float)
                                     for col in CALENDAR], axis=1)
                # Least squares of the wind error on a constant (sm.add_constant puts a column of ones first) and the
                # dummies:  wind_t = mu + mu_hour(t) + mu_month(t) + rest_t
                # .fittedvalues is the part that follows the clock, .resid the rest: X_t in this step.
                means = sm.OLS(raw, sm.add_constant(dummies.to_numpy())).fit()
                x = np.asarray(means.resid)
                # For the page: the average of the clock part at each hour of the day and in each month. Least squares
                # leaves residuals that add up to zero within every hour and every month, so this is also the plain
                # average of the wind error at that hour or in that month. .rsquared: the share of the wind error's
                # variance that the clock explains.
                clock = np.asarray(means.fittedvalues)
                month_of = hours["local"].dt.strftime("%Y-%m").to_numpy()   # the month of each hour, e.g. 2025-03
                for col in CALENDAR:
                    labels = hours[col].astype(int).to_numpy()
                    for value in np.unique(labels):
                        inside_value = labels == value              # the hours at this hour of the day / in this month
                        calendar_rows.append({"step": step, "zone": zone, "series": WIND, "calendar": col,
                                              "value": int(value),
                                              "month": month_of[inside_value][0] if col == "fe_month_of_sample" else "",
                                              "mean": float(clock[inside_value].mean()),
                                              "explained": float(means.rsquared)})

            # ---------------------------------------------------------------
            # 3. CANDIDATES
            # ---------------------------------------------------------------
            # Every candidate is the regression x_t = c + a_1 x_(t-l1) + a_2 x_(t-l2) + ... + alpha_t on its lags,
            # fitted by least squares. hold_back=HOLD_BACK: the first 174 hours are used only as lags, by every
            # candidate, so every candidate explains the same hours and the BICs compare like with like.
            fits = fit_candidates(x, step)   # the plain and the seasonal ARs of this step (see fit_candidates)

            # ---------------------------------------------------------------
            # 4. THE FILTER
            # ---------------------------------------------------------------
            best = min(fits, key=lambda f: f["bic"])     # the lowest BIC
            print(f"  [step {step}, {zone}] filter: p = {best['p']}, days = {best['days']}, week = {best['week']} "
                  f"({len(best['lags'])} lags, BIC {best['bic']:.0f})")
            for f in fits:
                candidate_rows.append({"step": step, "zone": zone, "p": f["p"], "days": f["days"],
                                       "week": int(f["week"]), "lags": len(f["lags"]), "n_params": f["n_params"],
                                       "hours": f["hours"], "sigma2": f["sigma2"], "bic": f["bic"],
                                       "chosen": f is best})

            # The coefficients of the chosen filter: params[0] is the constant c, then one a_l per lag, in the order of
            # the lags. pi(B) = 1 - a_1 B^l1 - a_2 B^l2 - ...
            params = np.asarray(best["result"].params)
            filter_rows.append({"step": step, "zone": zone, "p": best["p"], "days": best["days"],
                                "week": int(best["week"]), "lag": 0, "coefficient": float(params[0])})
            for lag, a in zip(best["lags"], params[1:]):
                filter_rows.append({"step": step, "zone": zone, "p": best["p"], "days": best["days"],
                                    "week": int(best["week"]), "lag": lag, "coefficient": float(a)})

            # alpha_t: the residuals of the chosen filter, one per hour explained (the hours after the first 174)
            alpha = np.asarray(best["result"].resid)

            # ---------------------------------------------------------------
            # 5. CHECK: is alpha_t white?
            # ---------------------------------------------------------------
            # The autocorrelation r(k) = corr(series_t, series_(t+k)) of the wind error X_t and of alpha_t. The
            # wind error should fade slowly (its memory); alpha_t should be inside +-2/sqrt(N) at every lag.
            for series_name, series in [("wind", x[HOLD_BACK:]), ("alpha", alpha)]:
                r = acf(series, nlags=ACF_LAGS, fft=True)
                for k in range(1, ACF_LAGS + 1):
                    acf_rows.append({"step": step, "zone": zone, "series": series_name, "k": k, "r": float(r[k]),
                                     "band": 2 / np.sqrt(len(series))})

            # The Ljung–Box test (Madsen 6.6.2): Q = N (N + 2) sum_(k=1..m) r(k)^2 / (N - k). If alpha_t is white,
            # Q follows a chi-square distribution with m minus the number of filter coefficients up to lag m degrees of
            # freedom. A small p-value: some memory is left in alpha_t.
            for m in LJUNG_BOX:
                used = sum(1 for lag in best["lags"] if lag <= m)   # the coefficients that act within lags 1..m
                test = acorr_ljungbox(alpha, lags=[m], model_df=used, return_df=True)
                whiteness_rows.append({"step": step, "zone": zone, "m": m, "Q": float(test["lb_stat"].iloc[0]),
                                       "df": m - used, "p_value": float(test["lb_pvalue"].iloc[0])})

            # One week, hour by hour: the wind error as it is, X_t, and alpha_t (alpha_t starts at hour HOLD_BACK, so
            # the week is looked up in the hours from there on)
            explained = hours.iloc[HOLD_BACK:].reset_index(drop=True)
            start = pd.Timestamp(SHOW_WEEK, tz=LOCAL)
            week_mask = (explained["local"] >= start) & (explained["local"] < start + pd.Timedelta(days=7))
            for i in np.flatnonzero(week_mask.to_numpy()):
                week_rows.append({"step": step, "zone": zone, "datetime_utc": explained["datetime_utc"].iloc[i],
                                  "raw": float(raw[HOLD_BACK + i]), "wind": float(x[HOLD_BACK + i]),
                                  "alpha": float(alpha[i])})

            # ---------------------------------------------------------------
            # 6. THE SPLIT (step 7 on): the revision and the rest, each pre-whitened with its own filter
            # ---------------------------------------------------------------
            if SPLIT[step]:
                # The revision of each hour, looked up hour by hour, its gaps (the 1.8 % of the hours without a 1-hour
                # forecast) filled on the straight line, as the wind error's
                revision = (df[df["bidding_zone"] == zone].set_index("datetime_utc")[REVISION]
                            .reindex(hours["datetime_utc"]).interpolate(method="linear", limit_area="inside")
                            .to_numpy(float))
                if np.isnan(revision).any():
                    raise ValueError(f"{zone}: the revision has hours without a value at the edges of the year")
                if MEANS[step]:   # the same hour and month means as the wind error (section 2)
                    revision = np.asarray(sm.OLS(revision, sm.add_constant(dummies.to_numpy())).fit().resid)
                parts = {"revision": revision, "rest": x - revision}   # revision + rest = X_t, hour by hour
                for part, series in parts.items():
                    part_fits = fit_candidates(series, step)                  # the same candidates as X_t ...
                    part_best = min(part_fits, key=lambda f: f["bic"])        # ... and the same choice, by BIC
                    for lag, a in zip([0] + part_best["lags"], np.asarray(part_best["result"].params)):
                        split_filter_rows.append({"step": step, "zone": zone, "part": part, "p": part_best["p"],
                                                  "days": part_best["days"], "week": int(part_best["week"]),
                                                  "lag": lag, "coefficient": float(a)})
                    part_alpha = np.asarray(part_best["result"].resid)
                    for m in LJUNG_BOX:
                        used = sum(1 for lag in part_best["lags"] if lag <= m)
                        test = acorr_ljungbox(part_alpha, lags=[m], model_df=used, return_df=True)
                        split_white_rows.append({"step": step, "zone": zone, "part": part, "m": m,
                                                 "Q": float(test["lb_stat"].iloc[0]), "df": m - used,
                                                 "p_value": float(test["lb_pvalue"].iloc[0]),
                                                 "share": float(series.var() / x.var())})
                    print(f"  [step {step}, {zone}] {part}: {series.var() / x.var():.0%} of the variance of X_t; "
                          f"filter p = {part_best['p']}, days = {part_best['days']}, week = {part_best['week']}")

    # -------------------------------------------------------------------
    # 7. SAVING
    # -------------------------------------------------------------------
    out = plot_dir / "tf_step_1"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(calendar_rows).to_csv(out / "calendar.csv", index=False)
    pd.DataFrame(candidate_rows).to_csv(out / "candidates.csv", index=False)
    pd.DataFrame(filter_rows).to_csv(out / "filter.csv", index=False)
    pd.DataFrame(acf_rows).to_csv(out / "acf.csv", index=False)
    pd.DataFrame(whiteness_rows).to_csv(out / "whiteness.csv", index=False)
    pd.DataFrame(week_rows).to_csv(out / "week.csv", index=False)
    pd.DataFrame(split_filter_rows).to_csv(out / "filter_split.csv", index=False)
    pd.DataFrame(split_white_rows).to_csv(out / "whiteness_split.csv", index=False)
