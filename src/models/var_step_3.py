"""
var_step_3.py — Step 3 of the step-by-step VAR: step 2 plus the exogenous controls (the "var_step_3" step of
main.py).

This file is a copy of var_step_2.py with one thing added: the controls, as exogenous variables next to the hour
and month dummies of step 2. It is meant to be read from top to bottom, like a script, and estimates one model per
bidding zone (DK1, DK2).

WHY THE CONTROLS COME AFTER THE DUMMIES
    The dummies take out the calendar first: the part of every variable that is the same at the same hour of the
    day and in the same month. A control is then credited only with what it explains beyond the calendar. Without
    the dummies, a control with its own daily or seasonal pattern (the flows, the hydro levels) could take over the
    calendar's effect and look more important than it is.

WHY THE CONTROLS
    - Wind ramp of the previous hour: a fast change in wind output strains the balancing system on its own, and
      the first residual checks found that the ramp acts on the spreads one hour late.
    - Hydro reservoir deviations (Norway, Sweden, Finland): how full the Nordic reservoirs are, against the normal
      level for the week, sets the value of water and so the Nordic price level over weeks. The spreads can move
      with it without any forecast error.
    - Cross-border flows (day-ahead net exports on each of the zone's cables): how much of the zone's position
      is traded out, and so how much room is left to absorb a surprise.
    - Without them, a spread move caused by one of these could be credited to a forecast error. Step 3 shows
      whether the results of step 2 survive.
    The controls are exogenous: they get no equation of their own and enter in the same hour, not as lags. The
    model takes them as given.

THE MODEL
    Four endogenous variables, each explained by a constant, the past hours of all four, the calendar dummies and
    the controls:
        wind forecast error     c_wind_total_err   (MW)       forecast minus actual: > 0 = less wind than planned
        demand forecast error   c_load_err         (MW)       forecast minus actual: > 0 = less demand than planned
        DA-ID spread            x_da_id_spread     (EUR/MWh)  day-ahead price minus intraday price
        ID-BAL spread           x_id_bal_spread    (EUR/MWh)  intraday price minus imbalance price

    With p lags (p hours back), the 34 dummies and m controls, in vectors and matrices:

        y_t   =   c    +   A_1  y_(t-1)  +  ...  +  A_p  y_(t-p)  +    D    d_t   +   B    x_t   +  u_t
       (4x1)    (4x1)     (4x4) (4x1)              (4x4) (4x1)      (4x34) (34x1)   (4xm) (mx1)    (4x1)

        y_t   the four variables in hour t, in the order above
        c     one constant per equation (trend="c" in statsmodels): the level at 00:00 in January
        A_i   the coefficients of lag i: row = the equation, column = the variable i hours ago
        d_t   the calendar dummies of hour t, as in step 2: 23 for the hour of the day, 11 for the month
        D     their coefficients: row = the equation, column = the dummy
        x_t   the m controls in hour t: 9 in DK1 and 7 in DK2 (each zone has only the flows of its own cables)
        B     the coefficients of the controls: row = the equation, column = the control
        u_t   the residuals: the part of hour t that the past, the calendar and the controls do not explain

    For statsmodels the dummies and the controls are the same thing: exogenous columns, in the same hour. They
    are kept apart here only to save their coefficients in two tables.

WHAT THIS FILE DOES (the same for DK1 and DK2; the same sections as steps 0 to 2)
    1. Data            the four columns, the dummies and the controls; the gaps filled by linear interpolation
    2. Lag order       the model with 0, 1, ..., 48 lags scored by AIC, BIC and HQ; the AIC choice is used
    3. Estimation      least squares, one equation at a time; the coefficients of the dummies and of the
                       controls are saved
    4. Model tests     stability; residual autocorrelation (portmanteau test)
    5. Granger tests   does the past of one variable help to predict another?
    6. Responses       what a shock to one variable does to the variables in the next 48 hours
    7. Sensitivity     the same model with the spreads capped at their 1st and 99th percentiles: how much
                       the few extreme hours drive the results
    8. Saving          CSV files, read by the web step

All the estimation and testing is done by statsmodels (statsmodels.tsa.api.VAR). Its VAR module follows
"in large part the methods and notation of Lütkepohl (2005)", New Introduction to Multiple Time Series
Analysis (Springer). Documentation: https://www.statsmodels.org/stable/vector_ar.html

OUTPUT (plots/<name>/var_step_3/; the web takes the step's name from the folder: var_step_3 = Step 3)
    variables.csv the model's variables: endogenous, exogenous (the controls) and the calendar dummies
    gaps.csv      the interpolated gaps: zone, column, first and last hour, number of hours
    orders.csv    AIC, BIC and HQ for every lag order 0..48, and the order each one picks
    checks.csv    per lag order fitted: hours used, dummies and controls used, stability, portmanteau test
    dummies.csv   at the AIC lag order: the coefficient of every hour and month in every equation, with its p-value
    controls.csv  at the AIC lag order: the coefficient of every control in every equation, with its p-value
    granger.csv   per lag order fitted: the Granger test of every pair of variables
    irf.csv       per lag order fitted: every impulse response, 0 to 48 hours after the shock
    sensitivity.csv          per zone, the data as they are and capped: the caps, the share of each
                             spread's variance in its top 1 % of hours, R² per equation, portmanteau test
    sensitivity_granger.csv  per zone and version: the Granger test of every pair of variables
    sensitivity_irf.csv      per zone and version: the largest response (hours 1 to 48) to every shock
"""

import numpy as np
import pandas as pd
from statsmodels.tsa.api import VAR

# main.py deletes these folders under plots/<name>/ before the step runs, so no old result is left behind
FOLDERS = ["var_step_3"]

# ---------------------------------------------------------------------------
# SETTINGS OF STEP 3
# ---------------------------------------------------------------------------
# The model variables. The order of this list is the order of y_t, and so of the rows and columns of
# every A_i: position 0 = wind forecast error, 1 = demand forecast error, 2 = DA-ID spread, 3 = ID-BAL spread.
WIND = "c_wind_total_err"
DEMAND = "c_load_err"
DA_ID = "x_da_id_spread"
ID_BAL = "x_id_bal_spread"
VARIABLES = [WIND, DEMAND, DA_ID, ID_BAL]

# The calendar dummies of step 2: the hour of the day (0-23) and the month of 2025 (1-12), Copenhagen time.
CALENDAR = ["fe_hour", "fe_month_of_sample"]

# The controls (new in step 3): exogenous, in the same hour.
RAMP = "c_wind_total_actual_mw_change_1_lag_1"          # change of actual wind output in the hour before (MW)
HYDRO = ["c_reservoir_deviation_pct_no",                # reservoir filling against the normal for the week (%):
         "c_reservoir_deviation_pct_se",                #   Norway, Sweden, Finland
         "c_reservoir_deviation_pct_fi"]
FLOWS = ["da_flow_ger_net_export_mw",                   # day-ahead net export on each cable (MW): Germany,
         "da_flow_nl_net_export_mw",                    #   the Netherlands, NO2, SE3, SE4, and the Great Belt
         "da_flow_no2_net_export_mw",                   #   link between DK1 and DK2. Each zone has only some of
         "da_flow_se3_net_export_mw",                   #   these cables; the others are zero in every hour and
         "da_flow_se4_net_export_mw",                   #   are dropped in section 1.
         "da_flow_dk1_net_export_mw",
         "da_flow_dk2_net_export_mw"]
CONTROLS = [RAMP, *HYDRO, *FLOWS]

# DA-BAL is not in the model: DA-BAL = (P_DA - P_ID) + (P_ID - P_BAL) = DA-ID + ID-BAL. With all three
# spreads in the model, one would be exactly the sum of the other two and the model could not be
# estimated. Its response to a shock is therefore the sum of the DA-ID and ID-BAL responses (section 6).
DA_BAL = "x_da_bal_spread"

# The Granger tests (section 5): (causing, caused), every ordered pair of the four variables, 12 in all.
# The controls are not tested: they have no equation, and they enter in the same hour, not as lags.
GRANGER_PAIRS = [
    (WIND, DA_ID),
    (WIND, ID_BAL),      # the hypothesis: the forecast errors move the spreads
    (DEMAND, DA_ID),
    (DEMAND, ID_BAL),
    (WIND, DEMAND),
    (DEMAND, WIND),
    (DA_ID, WIND),
    (DA_ID, DEMAND),
    (DA_ID, ID_BAL),
    (ID_BAL, WIND),
    (ID_BAL, DEMAND),
    (ID_BAL, DA_ID),
]

ZONES = ["DK1", "DK2"]       # one model per bidding zone
MAX_LAG = 48                 # the lag orders tried: 0 to 48 hours (two days)
COMPARE_ORDERS = [1, 2, 24]  # also fitted next to the AIC order, to see what the lag order changes
WHITENESS_LAGS = 24          # the portmanteau test looks at the residual autocorrelation up to p + 24 lags
ALPHA = 0.05                 # significance level of the tests
HORIZON = 48                 # the responses are followed for 48 hours after the shock
BAND = 1.96                  # 95 % band of a response: estimate +/- 1.96 standard errors
CAP_QUANTILES = (0.01, 0.99)  # section 7: the spreads capped at their 1st and 99th percentiles


def run(df: pd.DataFrame, spec, plot_dir):
    """Step 3 for DK1 and DK2.
    df        the hourly dataframe of every zone (one row per zone and hour)
    spec      the dataframe's variables; not used here (the dummies and the controls are listed above)
    plot_dir  plots/<name>/; the CSV files go to plots/<name>/var_step_3/"""

    # The rows of the output tables, filled zone by zone and written to CSV at the end (section 8).
    gap_rows = []
    order_rows = []
    check_rows = []
    dummy_rows = []
    control_rows = []
    granger_rows = []
    irf_rows = []
    sensitivity_rows = []
    sensitivity_granger_rows = []
    sensitivity_irf_rows = []

    for zone in ZONES:

        # -------------------------------------------------------------------
        # 1. DATA
        # -------------------------------------------------------------------
        # The zone's rows, in time order. The dataframe is on the complete hourly grid: one row for each
        # hour of the year, also when a value is missing (the cell is then empty: NaN).
        hours = df[df["bidding_zone"] == zone].sort_values("datetime_utc").reset_index(drop=True)

        # The controls of this zone. A flow on a cable the zone does not have is zero in every hour; a column
        # that never changes is the same as the constant c, so the model could not tell the two apart and
        # could not be estimated. Such columns are dropped: DK1 keeps 9 controls, DK2 keeps 7.
        controls = [col for col in CONTROLS if hours[col].nunique() > 1]

        # The calendar dummies, as in step 2: one 0/1 column per hour of the day and per month, the first of
        # each (hour 0, January) left out because the constant c stands for it. 23 + 11 = 34 columns.
        dummies = pd.concat([pd.get_dummies(hours[col].astype(int), prefix=col, drop_first=True, dtype=float)
                             for col in CALENDAR], axis=1)

        # A VAR needs an unbroken hourly series: the row before hour t must be hour t-1. Deleting the
        # missing hours would put the hour before a gap right next to the hour after it, so every lag
        # across the gap would be wrong. Instead, each missing hour is filled on the straight line between
        # the last value before the gap (hour a) and the first value after it (hour b):
        #     value(t) = value(a) + (value(b) - value(a)) * (t - a) / (b - a)
        # The controls need it too: the model uses them in the same hours as the four variables. The dummies
        # come from the clock, so they have no gaps; they are put in the same table so that every hour dropped
        # below is dropped from all of them.
        both = pd.concat([hours[VARIABLES + controls], dummies], axis=1)

        # First, write down where the gaps are, to show them on the web. A gap is a run of missing hours
        # with a value before it and after it. Missing hours at the very start or end of the year are not
        # a gap: there is no line to draw there, and those hours are dropped below.
        for col in VARIABLES + controls:
            missing = both[col].isna().to_numpy()   # True for a missing hour
            start = None                            # the first hour of the gap being walked through
            for t in range(len(missing)):
                if missing[t] and start is None:
                    start = t                       # a gap starts at hour t
                elif not missing[t] and start is not None:
                    if start > 0:                   # a value before the gap, so not the start of the year
                        gap_rows.append({"zone": zone, "column": col,
                                         "first": hours["datetime_utc"].iloc[start],
                                         "last": hours["datetime_utc"].iloc[t - 1],
                                         "hours": t - start})
                    start = None                    # the gap is over
            # a gap still open after the last hour runs to the end of the year: not a gap either

        # Fill the gaps. method="linear": the straight line above (the rows are one hour apart).
        # limit_area="inside": only between two known values; nothing is made up at the start or end.
        both = both.interpolate(method="linear", limit_area="inside")

        # Drop the hours still missing (only possible at the start or end of the year; the ramp of the hour
        # before is missing in the first hour), and number the rows 0, 1, 2, ... again: statsmodels reads
        # each row as the hour after the row before it. Then split the four variables from the exogenous
        # columns: the dummies and the controls, side by side in one table.
        both = both.dropna().reset_index(drop=True)
        data = both[VARIABLES]
        exog = both[list(dummies.columns) + controls]

        # -------------------------------------------------------------------
        # 2. LAG ORDER
        # -------------------------------------------------------------------
        # The model: the four columns of `data` are y_t, the columns of `exog` are d_t and x_t. Nothing is
        # estimated yet.
        model = VAR(data, exog=exog)

        # select_order estimates the model with 0, 1, 2, ..., 48 lags and gives each one a score.
        # All 49 models explain the same hours (the first 48 hours are only used as lags), so the scores
        # compare like with like. trend="c": each equation has a constant.
        # Each score is
        #     ln det(Sigma_p)  +  penalty * (16p + 4 (1 + 34 + m)) / T
        #   Sigma_p          the 4x4 covariance matrix of the residuals with p lags. Its determinant (det) is one
        #                    number for how much of the four variables is left unexplained.
        #   16p + 4 (1 + 34 + m)  the number of coefficients: 16 per lag, and in each of the 4 equations one
        #                    constant, the 34 dummies and the m controls. These are in every model, whatever
        #                    the lag order, so their count does not change which lag order wins.
        #   T                the number of hours explained (the hours of the year minus the first 48)
        #   penalty          AIC: 2     BIC: ln T (about 9.1)     HQ: 2 ln(ln T) (about 4.4)
        # The lag order with the lowest score is chosen.
        selection = model.select_order(maxlags=MAX_LAG, trend="c")

        # The order each criterion chooses ("hqic" is statsmodels' name for HQ).
        aic_order = int(selection.selected_orders["aic"])
        bic_order = int(selection.selected_orders["bic"])
        hq_order = int(selection.selected_orders["hqic"])
        print(f"  [{zone}] lag order AIC {aic_order}, BIC {bic_order}, HQ {hq_order}; "
              f"{dummies.shape[1]} dummies, {len(controls)} controls")
        if aic_order == MAX_LAG:
            print(f"  [{zone}] AIC chooses the largest lag order tried: raise MAX_LAG")

        # One row per lag order with its three scores. selection.ics holds the lists of scores, one value
        # per lag order, starting at 0 lags (so position p is the model with p lags).
        for p in range(MAX_LAG + 1):
            order_rows.append({"zone": zone, "p": p,
                               "aic": float(selection.ics["aic"][p]),
                               "bic": float(selection.ics["bic"][p]),
                               "hq": float(selection.ics["hqic"][p]),
                               "aic_pick": aic_order, "bic_pick": bic_order, "hq_pick": hq_order})

        # -------------------------------------------------------------------
        # 3. ESTIMATION  (sections 3 to 6 are done for each lag order fitted)
        # -------------------------------------------------------------------
        # The model is estimated with the AIC lag order. To see what the lag order changes, it is also
        # estimated with 1, 2 and 24 lags. Sections 3 to 6 are done for each of these lag orders.
        for p in sorted(set([aic_order] + COMPARE_ORDERS)):
            chosen = p == aic_order   # True for the AIC lag order: the model of this step

            # fit: least squares (OLS), one equation at a time. Each equation regresses one variable on a
            # constant, the p lags of all four variables, the 34 dummies and the m controls: 1 + 4p + 34 + m
            # regressors. As the four equations have the same regressors, this gives exactly the same
            # coefficients as estimating the four equations together (Lütkepohl 2005, section 3.2).
            # A fresh VAR for each lag order: with exogenous columns, statsmodels mixes up the row names of
            # results.params when the same model object is fitted several times. The estimates are the same
            # either way.
            results = VAR(data, exog=exog).fit(p, trend="c")
            # What `results` holds:
            #   results.params    the coefficients: one column per equation; rows: the constant, the
            #                     dummies and the controls, then the four variables at lag 1, then at lag 2, ...
            #   results.pvalues   the p-value of every coefficient, in the same layout
            #   results.coefs     the lag coefficients as the matrices A_1 ... A_p: shape (p, 4, 4)
            #   results.resid     the residuals u_t: one column per equation, one row per hour explained
            #   results.sigma_u   the 4x4 covariance matrix of the residuals
            #   results.nobs      T, the number of hours explained

            # The coefficients of the dummies (the matrix D), at the AIC order, as in step 2: how much higher each
            # variable is in that hour of the day (or month) than at 00:00 (in January), beyond what the past
            # hours and the controls predict. The left-out hour 0 and January are saved too, with coefficient 0:
            # they are the reference the others are measured from.
            if chosen:
                for equation in VARIABLES:
                    for calendar in CALENDAR:
                        first = int(hours[calendar].min())   # the left-out value: hour 0, month 1
                        dummy_rows.append({"zone": zone, "equation": equation, "calendar": calendar,
                                           "value": first, "coefficient": 0.0, "p_value": np.nan})
                        for column in dummies.columns:
                            if column.startswith(calendar + "_"):
                                dummy_rows.append({"zone": zone, "equation": equation, "calendar": calendar,
                                                   "value": int(column.removeprefix(calendar + "_")),
                                                   "coefficient": float(results.params.loc[column, equation]),
                                                   "p_value": float(results.pvalues.loc[column, equation])})

            # The coefficients of the controls (the matrix B), at the AIC order: what one unit more of a control
            # in the same hour does to each variable, with the p-value of the test that it is zero.
            if chosen:
                for equation in VARIABLES:
                    for control in controls:
                        control_rows.append({"zone": zone, "equation": equation, "control": control,
                                             "coefficient": float(results.params.loc[control, equation]),
                                             "p_value": float(results.pvalues.loc[control, equation])})

            # -------------------------------------------------------------------
            # 4. MODEL TESTS
            # -------------------------------------------------------------------
            # Stability: does a shock fade out, or does it grow without end?
            # The VAR(p) can be written as a VAR(1) of the stacked vector (y_t, y_(t-1), ..., y_(t-p+1)),
            # 4p values, with one 4p x 4p matrix (the "companion matrix"). That matrix has 4p eigenvalues.
            # The model is stable when every eigenvalue is smaller than 1 in size (modulus): each hour
            # then passes on only part of a shock, and the shock fades. The dummies and the controls do not
            # enter it: they have no lags of their own.
            stable = bool(results.is_stable())
            # results.roots are 1 / eigenvalue, so the largest eigenvalue modulus is 1 / (the smallest root
            # modulus). Below 1 = stable; close to 1 = a shock fades slowly.
            largest_modulus = float(1 / np.abs(results.roots).min())

            # Residual autocorrelation (portmanteau test). If the lags, the dummies and the controls have
            # captured all the dynamics, the residuals of different hours are uncorrelated ("white noise").
            # The test adds up the residual autocorrelation from lag 1 to lag h = p + 24:
            #     Q = T * sum over j = 1 ... h of  trace(C_j' C_0^-1 C_j C_0^-1)
            #   C_j   the 4x4 covariance matrix between the residuals of hour t and those of hour t-j
            #         (C_0: the same hour). Each term is about the sum of the 16 squared correlations at lag
            #         j (each equation's residual against each equation's residual j hours earlier).
            # With no autocorrelation, Q follows a chi-square distribution with 16 * (h - p) = 16 * 24 = 384
            # degrees of freedom. Its 95 % quantile, 430.7, is the critical value: Q above it (p-value below
            # 0.05) says autocorrelation is left in the residuals.
            white = results.test_whiteness(nlags=p + WHITENESS_LAGS, signif=ALPHA)

            check_rows.append({"zone": zone, "p": p, "chosen": chosen, "T": int(results.nobs),
                               "k_exog": exog.shape[1],                     # the exogenous columns: dummies + controls
                               "k_dummies": dummies.shape[1],               # 34
                               "k_controls": len(controls),                 # m, the controls used
                               "stable": stable, "modulus": largest_modulus,
                               "white_stat": float(white.test_statistic),   # Q
                               "white_df": int(white.df),                   # 384
                               "white_crit": float(white.crit_value),       # 430.7
                               "white_p": float(white.pvalue)})

            # -------------------------------------------------------------------
            # 5. GRANGER CAUSALITY
            # -------------------------------------------------------------------
            # Does the past of one variable help to predict another? In the equation of the "caused"
            # variable, the p coefficients on the lags of the "causing" variable are tested to be all zero
            # together (a Wald test). If they are all zero, the Wald statistic W follows a chi-square
            # distribution with p degrees of freedom. A small p-value: the causing variable's past does help to
            # predict the caused variable ("Granger-causes" it), beyond what the calendar and the controls explain.
            # Here W is exactly (T - 4p - 1 - 34 - m) * (SSR_r - SSR_u) / SSR_u, with SSR_u the sum of squared
            # residuals of the caused equation and SSR_r the same equation re-estimated without the causing
            # variable's lags.
            # The standard errors are the usual ones (the residuals assumed uncorrelated over time, with a
            # constant variance); the robust version comes in step 4.
            for causing, caused in GRANGER_PAIRS:
                granger = results.test_causality(caused, causing, kind="wald", signif=ALPHA)
                granger_rows.append({"zone": zone, "p": p, "chosen": chosen,
                                     "causing": causing, "caused": caused,
                                     "stat": float(granger.test_statistic),
                                     "df": int(granger.df),                  # p
                                     "crit": float(granger.crit_value),      # the 95 % quantile of chi²(p)
                                     "p_value": float(granger.pvalue)})

            # -------------------------------------------------------------------
            # 6. IMPULSE RESPONSES
            # -------------------------------------------------------------------
            # A stable VAR can be written as a sum of the residuals of the current and past hours:
            #     y_t = mean + Phi_0 u_t + Phi_1 u_(t-1) + Phi_2 u_(t-2) + ...
            # Phi_h (4x4) says how a residual h hours ago still moves the variables now: Phi_h[i, j] is the
            # response of variable i, h hours after a residual of 1 in variable j. Phi_0 is the identity
            # matrix: in the hour of the shock, only the shocked variable moves. The dummies and the controls are
            # held as they are: a response is the effect of the surprise alone.
            # These responses are not orthogonalised: the shock hits one variable alone, with the other
            # residuals left at zero. In reality the residuals of the same hour are correlated, so this
            # ignores what moves together within the hour; step 4 adds an ordering (Cholesky) for that.
            responses = results.irf(HORIZON)
            phi = responses.irfs                    # Phi_0 ... Phi_48, shape (49, 4, 4) = (hour, response, impulse)
            phi_se = responses.stderr(orth=False)   # their standard errors, same shape (asymptotic: the
                                                    # formula of Lütkepohl 2005, section 3.7)

            # A residual of 1 is not a comparable size for the four variables (1 MW of a forecast error, 1 EUR/MWh
            # of a spread). The shock is therefore one standard deviation of the shocked variable's residual:
            # the size of a typical surprise. The standard deviations are the square roots of the diagonal of
            # the residual covariance matrix.
            shock_size = np.sqrt(np.diag(np.asarray(results.sigma_u)))   # [wind, demand (MW), DA-ID, ID-BAL (EUR/MWh)]

            for j, impulse in enumerate(VARIABLES):            # the variable that gets the shock
                for i, response in enumerate(VARIABLES):       # the variable that responds
                    for h in range(HORIZON + 1):               # hours after the shock
                        estimate = phi[h, i, j] * shock_size[j]
                        half_band = BAND * phi_se[h, i, j] * shock_size[j]
                        irf_rows.append({"zone": zone, "p": p, "chosen": chosen, "impulse": impulse, "response": response,
                                         "shock": float(shock_size[j]), "h": h, "estimate": estimate,
                                         "lower": estimate - half_band, "upper": estimate + half_band})
                # DA-BAL = DA-ID + ID-BAL (positions 2 and 3 of VARIABLES), so its response is the sum of
                # theirs. No band: statsmodels gives no standard error for a sum of two responses.
                for h in range(HORIZON + 1):
                    estimate = (phi[h, 2, j] + phi[h, 3, j]) * shock_size[j]
                    irf_rows.append({"zone": zone, "p": p, "chosen": chosen, "impulse": impulse, "response": DA_BAL,
                                     "shock": float(shock_size[j]), "h": h, "estimate": estimate,
                                     "lower": np.nan, "upper": np.nan})

        # -------------------------------------------------------------------
        # 7. SENSITIVITY: EXTREME HOURS
        # -------------------------------------------------------------------
        # Least squares squares the residuals, so one extreme hour weighs as much as many normal ones: an
        # ID-BAL residual of 1,000 EUR/MWh counts as much as 100 residuals of 100 EUR/MWh. The spreads have
        # price spikes, so a few hours may drive the estimates. To see how much, the model is estimated again,
        # at the same AIC lag order and with the same dummies and controls, with both spreads capped at their 1st
        # and 99th percentiles: an hour below the 1st percentile gets the value of the 1st percentile, an hour above
        # the 99th the value of the 99th. The hours stay in the data, so the hourly sequence is unbroken; only their
        # size is limited. The forecast errors and the controls are not capped.
        capped = data.copy()
        caps = {}                                         # {spread: (low cap, high cap)}
        for col in [DA_ID, ID_BAL]:
            low = data[col].quantile(CAP_QUANTILES[0])    # 1 % of the hours lie below this value
            high = data[col].quantile(CAP_QUANTILES[1])   # 1 % of the hours lie above this value
            capped[col] = data[col].clip(low, high)
            caps[col] = (float(low), float(high))

        # The two versions side by side. The data as they are give the same model as sections 3 to 6 at the
        # AIC order; it is estimated again here so that both versions go through exactly the same lines.
        for version, version_data in [("as is", data), ("capped", capped)]:
            results = VAR(version_data, exog=exog).fit(aic_order, trend="c")
            row = {"zone": zone, "version": version, "p": aic_order}

            for col in [DA_ID, ID_BAL]:
                # the caps (none for the data as they are), and how many hours they change
                row[f"low_{col}"] = caps[col][0] if version == "capped" else np.nan
                row[f"high_{col}"] = caps[col][1] if version == "capped" else np.nan
                outside = (data[col] < caps[col][0]) | (data[col] > caps[col][1])
                row[f"changed_{col}"] = int(outside.sum()) if version == "capped" else 0
                # How much of the spread's variance its most extreme 1 % of hours carry: the squared distance of
                # each hour from the mean, largest first, and the share of the top 1 % in the total.
                squared = ((version_data[col] - version_data[col].mean()) ** 2).sort_values(ascending=False)
                row[f"top1_{col}"] = float(squared.iloc[:len(squared) // 100].sum() / squared.sum())

            # Explanatory power (R²) of each equation: the share of the variable's variation, over the hours
            # explained (the first p hours are only lags), that the model explains: lags, calendar and controls.
            for col in VARIABLES:
                row[f"r2_{col}"] = float(1 - results.resid[col].var() / version_data[col].iloc[aic_order:].var())

            # The portmanteau test of section 4
            white = results.test_whiteness(nlags=aic_order + WHITENESS_LAGS, signif=ALPHA)
            row["white_stat"] = float(white.test_statistic)
            row["white_p"] = float(white.pvalue)
            sensitivity_rows.append(row)

            # The Granger tests of section 5
            for causing, caused in GRANGER_PAIRS:
                granger = results.test_causality(caused, causing, kind="wald", signif=ALPHA)
                sensitivity_granger_rows.append({"zone": zone, "version": version, "causing": causing, "caused": caused,
                                                 "stat": float(granger.test_statistic), "df": int(granger.df),
                                                 "p_value": float(granger.pvalue)})

            # The responses of section 6, kept short: for every shock and every response, the largest response
            # in hours 1 to 48 (hour 0 is the shock itself) and its hour
            phi = results.irf(HORIZON).irfs
            shock_size = np.sqrt(np.diag(np.asarray(results.sigma_u)))
            for j, impulse in enumerate(VARIABLES):
                paths = {response: phi[:, i, j] * shock_size[j] for i, response in enumerate(VARIABLES)}
                paths[DA_BAL] = (phi[:, 2, j] + phi[:, 3, j]) * shock_size[j]   # the sum, as in section 6
                for response, path in paths.items():
                    h = 1 + int(np.argmax(np.abs(path[1:])))                    # the hour of the largest response
                    sensitivity_irf_rows.append({"zone": zone, "version": version, "impulse": impulse,
                                                 "response": response, "shock": float(shock_size[j]),
                                                 "peak": float(path[h]), "h": h})

    # -------------------------------------------------------------------
    # 8. SAVING
    # -------------------------------------------------------------------
    out = plot_dir / "var_step_3"
    out.mkdir(parents=True, exist_ok=True)
    # The model's variables, so the web knows what is in the model: the controls asked for (each zone uses the
    # ones that vary there; checks.csv has how many) and the calendar columns the dummies are made from.
    variables = {"endogenous": ", ".join(VARIABLES), "exogenous": ", ".join(CONTROLS), "dummies": ", ".join(CALENDAR)}
    pd.DataFrame([variables]).to_csv(out / "variables.csv", index=False)
    pd.DataFrame(gap_rows, columns=["zone", "column", "first", "last", "hours"]).to_csv(out / "gaps.csv", index=False)
    pd.DataFrame(order_rows).to_csv(out / "orders.csv", index=False)
    pd.DataFrame(check_rows).to_csv(out / "checks.csv", index=False)
    pd.DataFrame(dummy_rows).to_csv(out / "dummies.csv", index=False)
    pd.DataFrame(control_rows).to_csv(out / "controls.csv", index=False)
    pd.DataFrame(granger_rows).to_csv(out / "granger.csv", index=False)
    pd.DataFrame(irf_rows).to_csv(out / "irf.csv", index=False)
    pd.DataFrame(sensitivity_rows).to_csv(out / "sensitivity.csv", index=False)
    pd.DataFrame(sensitivity_granger_rows).to_csv(out / "sensitivity_granger.csv", index=False)
    pd.DataFrame(sensitivity_irf_rows).to_csv(out / "sensitivity_irf.csv", index=False)
