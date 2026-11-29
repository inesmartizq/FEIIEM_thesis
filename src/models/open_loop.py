"""
open_loop.py — Choosing the model: is the system open or closed? (the "open_loop" step of main.py)

This file is meant to be read from top to bottom, like a script. It does not estimate a model yet. It
answers the questions that decide WHICH model to estimate, following Madsen (2008), Time Series Analysis
(Chapman & Hall), chapters 5, 6, 8 and 9. The page "Choosing the model" of the dashboard explains each one.

THE QUESTION: OPEN OR CLOSED LOOP?
    The VAR of step 0 treats the wind forecast error and the two spreads as one system in which every variable
    may affect every other (a closed loop, Madsen ch. 9):
        spread_t = h1(B) wind_t + N1_t
        wind_t   = h2(B) spread_t + N2_t          (feedback from the spread to the wind error)
    Our hypothesis runs in one direction only: the wind error moves the spreads. If the spreads do not feed
    back into the wind error, h2 = 0 and the system is an open loop (Madsen ch. 8):
        spread_t = h(B) wind_t + N_t,   N_t independent of the wind error
    h(B) = h_0 + h_1 B + h_2 B^2 + ... is the impulse response: h_k is how much the spread moves k hours after
    a wind error of 1 MW (B is the backshift operator: B wind_t = wind_(t-1)).

    In an open loop the spread cannot respond BEFORE the wind error happens: h_k = 0 for k < 0 (causality,
    Madsen 8.1). After pre-whitening (below), the cross-correlation at negative lags estimates exactly these
    h_k, so the open loop can be checked with the data, except at lag 0, where a correlation has no direction.

WHAT THIS FILE DOES (the same for DK1 and DK2, and for each sample)
    1. Data             the three columns of step 0; gaps filled by linear interpolation, as in step 0
    2. Samples          the analysis year, 19 March 2025 to 18 March 2026 (local time; as far as the data reach),
                        and all the data as a comparison
    3. Calendar means   hour-of-day and month means removed by least squares (Madsen 5.6.4: a time-varying
                        mean, not a unit root); R² = the share of each series the calendar explains
    4. Autocorrelation  of each series, lags 0 to 168, as observed and after the calendar means: does it die
                        out quickly (no differencing, Madsen 6.3.1)?
    5. Pre-whitening    a filter phi(B) for the wind error: an AR with daily and weekly seasonal lags, chosen by
                        BIC (Madsen 6.5.3: AIC accepts too many parameters for large N; seasonal terms as in
                        6.5.1 and Example 8.1). Its residuals alpha_t = phi(B) wind_t should be white (checked:
                        Madsen 6.6.2). The plain AR chosen by AIC and the plain AR chosen by BIC are comparisons
    6. Cross-correlation corr(wind_t, spread_t+k) for k = -48..48, first as the series are (calendar means
                        removed), then pre-whitened: corr(alpha_t, beta_t+k), beta_t = phi(B) spread_t
                        (Madsen 8.4). The Bartlett factor 1 + 2 sum rho_x(h) rho_y(h) (Madsen Theorem 9.6)
                        says how much wider than 1/N the variance of a cross-correlation really is
    7. Loop test        Q = N * sum of the squared pre-whitened cross-correlations at lags -1..-48; in an
                        open loop approximately chi-square(48) (Madsen Theorem 6.2). Also with the spreads
                        capped at their 1st and 99th percentiles, to see whether a few hours drive it
    8. Same hour        the pre-whitened correlation at lag 0, in all hours and split by whether the
                        day-ahead price is above zero or not (wind farms only curtail at low prices, the one
                        way the spread could move the wind error within the hour)
    9. Regimes          the weekly standard deviation of the spreads over the year, and the statistics of
                        the candidate samples (the market changes of 2025 as boundaries)
    10. Segments        the analysis year is split at the two rule changes inside it (2 June 2025: mFRR
                        deadband; 1 October 2025: 15-minute day-ahead). The same transfer function, with
                        b = 0, r = 0 and s = RESPONSE_LAGS (provisional: read from the cross-correlations of
                        section 6, to be confirmed by the identification), is estimated in each segment:
                            Y_t = calendar means + w_0 X_t + w_1 X_t-1 + ... + w_s X_t-s + N_t,
                            N_t an AR(p) process, p chosen by AIC
                        by feasible generalised least squares (Madsen 5.6.4): least squares, an AR(p) for its
                        residuals, then least squares again on the data filtered with that AR(p), twice.
                        The segments are compared by weighted least squares (Madsen ch. 3), each segment
                        weighted by 1 / its residual variance, and the F-test for a lower model order (Madsen
                        eq. 6.100): one shared set of w's (restricted) against one set per segment
                        (unrestricted). If the test does not reject, the year can be pooled
    11. Saving          CSV files, read by the web step

All the autoregressions are fitted with statsmodels (statsmodels.tsa.ar_model.AutoReg, least squares).

OUTPUT (plots/<name>/open_loop/)
    calendar.csv          per zone, sample and series: hours, R² of the hour and month means
    autocorrelation.csv   per zone, sample, series and version (observed / calendar removed): lag k, r
    filters.csv           per zone and sample: the filter used (BIC with seasonal lags), the plain AR orders of AIC
                          and BIC, and for each of the three filters (used_*, aic_*, bic_*) the residual check, the
                          Bartlett factor with each spread and the loop test; bartlett_raw_* before any filter
    crosscorrelation.csv  per zone, sample, spread and version (raw / pre-whitened / pre-whitened, capped):
                          lag k from -48 to 48, r
    loop.csv              per zone, sample, spread and version: N, band, Q at negative lags and its p-value,
                          the negative lags outside the band, Q at lags 0..48 and its p-value
    same_hour.csv         per zone, sample, spread and group of hours: hours, share, r at lag 0
    weekly.csv            per zone, spread and week of 2025: hours, mean, standard deviation
    options.csv           per zone and candidate sample: hours, standard deviation and kurtosis of the spreads,
                          share of the squared deviation of ID-BAL in its top 1 % of hours, the median absolute
                          deviation of ID-BAL and the share of hours without regulation
    events.csv            the market changes used as sample boundaries
    segments.csv          per zone, spread, version (as observed / capped) and segment: period, hours, AR order of
                          the noise, residual standard deviation, residual check, w_0..w_s with standard errors
    segment_tests.csv     per zone, spread, version and set of segments compared: F, degrees of freedom, p-value,
                          and the pooled w_0..w_s (one set for all the segments compared) with standard errors
"""

import numpy as np
import pandas as pd
from scipy.stats import chi2, f as f_dist
from statsmodels.tsa.ar_model import AutoReg, ar_select_order

# main.py deletes these folders under plots/<name>/ before the step runs, so no old result is left behind
FOLDERS = ["open_loop"]

# ---------------------------------------------------------------------------
# SETTINGS
# ---------------------------------------------------------------------------
WIND = "c_wind_total_err"   # the input:  forecast minus actual (MW), > 0 = less wind than forecast
DA_ID = "x_da_id_spread"    # an output:  day-ahead price minus intraday price (EUR/MWh)
ID_BAL = "x_id_bal_spread"  # an output:  intraday price minus imbalance price (EUR/MWh)
SPREADS = [DA_ID, ID_BAL]
SERIES = [WIND, DA_ID, ID_BAL]
DA_PRICE = "da_price"       # for the same-hour check: wind farms curtail when the price is at or below zero

ZONES = ["DK1", "DK2"]
LOCAL = "Europe/Copenhagen"  # the market's clock: hours, months and market changes are in local time

# The market changes (local dates, first day of the new rule), used as sample boundaries. Sources: Energinet,
# eSett and Nord Pool announcements (see the page "Choosing the model", section 5).
EVENTS = [
    ("2025-03-04", "mFRR energy activation market", "Balancing energy is activated and priced per 15 minutes (Nordic mFRR EAM)"),
    ("2025-03-19", "aFRR in the imbalance price",
     "The imbalance price becomes the higher (up) or lower (down) of the mFRR and the volume-weighted aFRR price"),
    ("2025-06-02", "mFRR deadband of ±25 MW",
     "An mFRR need of 25 MW or less is rounded down to zero; activation algorithms adjusted"),
    ("2025-10-01", "15-minute day-ahead market", "The day-ahead auction moves to 15-minute products"),
]

# The analysis year: from the day the imbalance price took its current form to the day before the next announced
# change to it could take effect (Energinet's consultation on the dominant direction ran until 31 March 2026).
# Its segments: split at the two rule changes inside it. (first local day, first local day after)
YEAR = ("2025-03-19", "2026-03-19")
SEGMENTS = [("A", "2025-03-19", "2025-06-02"), ("B", "2025-06-02", "2025-10-01"), ("C", "2025-10-01", "2026-03-19")]
COMPARISONS = [("A", "B", "C"), ("A", "B"), ("B", "C")]  # the sets of segments tested for one shared response

# The samples of sections 3 to 8, in this order (the first is the main one); None = the edge of the data.
SAMPLES = {"Analysis year": YEAR, "All data": (None, None)}
# The candidate samples compared on the page: the periods between the market changes.
OPTIONS = {
    "Before the new balancing market": (None, "2025-03-04"),
    "The first two weeks": ("2025-03-04", "2025-03-19"),
    "Segment A": SEGMENTS[0][1:],
    "Segment B": SEGMENTS[1][1:],
    "Segment C": SEGMENTS[2][1:],
    "A and B": ("2025-03-19", "2025-10-01"),
    "Analysis year": YEAR,
    "All data": (None, None),
}
RESPONSE_LAGS = 2           # s in w(B) = w_0 + w_1 B + ... + w_s B^s (provisional, from the cross-correlations)
MAX_NOISE_ORDER = 48        # the AR orders AIC chooses from for the noise N_t

MAX_ACF_LAG = 168           # autocorrelations up to one week back
CCF_LAG = 48                # cross-correlations from 48 hours before to 48 hours after the wind error
MAX_FILTER_ORDER = 60       # the plain AR orders AIC and BIC choose from
FILTER_SHORT = range(1, 7)  # seasonal filters: AR(p) for the last hours, p = 1..6, plus the same p + 1 lags
FILTER_DAYS = (0, 1, 2)     # ... one day back (24..24+p) and two days back (48..48+p),
FILTER_WEEK = (False, True)  # ... and one week back (168..168+p)
FILTER_START = 200          # every candidate is fitted on the hours from here on, so their BIC compare
WHITENESS_LAGS = 168        # the residual check of the filter: autocorrelations at lags 1..168
BARTLETT_LAGS = 200         # the sum in the Bartlett factor
ALPHA = 0.05
CAP_QUANTILES = (0.01, 0.99)


# ---------------------------------------------------------------------------
# SMALL TOOLS (each one formula)
# ---------------------------------------------------------------------------
def autocorrelations(x: np.ndarray, max_lag: int) -> np.ndarray:
    """r(k) for k = 0..max_lag: sum (x_t - mean)(x_t+k - mean) / sum (x_t - mean)^2   (Madsen 6.1-6.2)."""
    d = x - x.mean()
    total = (d * d).sum()
    return np.array([1.0] + [(d[k:] * d[:-k]).sum() / total for k in range(1, max_lag + 1)])


def crosscorrelation(x: np.ndarray, y: np.ndarray, k: int) -> float:
    """r_xy(k) = corr(x_t, y_t+k), Madsen (6.13) and (6.17): k > 0 = y after x, k < 0 = y before x."""
    dx, dy = x - x.mean(), y - y.mean()
    n = len(x)
    s = (dx[:n - k] * dy[k:]).sum() if k >= 0 else (dx[-k:] * dy[:n + k]).sum()
    return s / n / (dx.std() * dy.std())


def bartlett_factor(x: np.ndarray, y: np.ndarray) -> float:
    """N * Var[r_xy(k)] for two mutually uncorrelated series: 1 + 2 sum_h rho_x(h) rho_y(h) (Madsen Theorem 9.6).
    1 when one of the two is white noise (Madsen Theorem 6.2)."""
    rx, ry = autocorrelations(x, BARTLETT_LAGS)[1:], autocorrelations(y, BARTLETT_LAGS)[1:]
    return float(1 + 2 * (rx * ry).sum())


def remove_calendar(s: pd.Series, local: pd.Series) -> tuple[np.ndarray, float]:
    """The series minus its hour-of-day and month means (least squares on 23 + 11 dummies and a constant),
    and the R² of those means: Madsen 5.6.4, Y_t = sum_k mu_k f_k(t) + W_t."""
    labels = pd.DataFrame({"hour": local.dt.hour.astype(str), "month": local.dt.month.astype(str)})
    X = pd.get_dummies(labels, drop_first=True).astype(float).to_numpy()
    X = np.column_stack([np.ones(len(X)), X])
    y = s.to_numpy(float)
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ coef
    return resid, float(1 - (resid ** 2).sum() / ((y - y.mean()) ** 2).sum())


def ar_filter(x: np.ndarray, p: int) -> np.ndarray:
    """phi(B) = 1 - a_1 B - ... - a_p B^p from the least-squares AR(p) fit of x (Madsen 8.4 a)."""
    fit = AutoReg(x, lags=p, trend="c").fit()
    return np.r_[1.0, -fit.params[1:]]


def seasonal_lags(p: int, days: int, week: bool) -> list:
    """The lags of an AR with seasonal terms: 1..p, 24k..24k+p for k = 1..days, and 168..168+p for a week (the
    non-multiplicative version of (1 - a(B))(1 - A B^24)...; Madsen 6.5.1)."""
    lags = set(range(1, p + 1)) | {24 * k + j for k in range(1, days + 1) for j in range(p + 1)}
    return sorted(lags | ({168 + j for j in range(p + 1)} if week else set()))


def filter_label(p: int, days: int, week: bool) -> str:
    return " + ".join([f"AR({p})"] + ([f"{days} day{'s' if days > 1 else ''}"] if days else []) + (["1 week"] if week else []))


def subset_ar(x: np.ndarray, lags: list) -> tuple[np.ndarray, float]:
    """Least squares x_t = c + sum_l a_l x_(t-l) + alpha_t on t >= FILTER_START: phi(B) = 1 - sum a_l B^l and
    BIC = N log sigma^2 + n log N (Madsen 6.103), n = the number of parameters."""
    X = np.column_stack([np.ones(len(x) - FILTER_START)] + [x[FILTER_START - l:len(x) - l] for l in lags])
    y = x[FILTER_START:]
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ b
    phi = np.zeros(max(lags) + 1)
    phi[0] = 1.0
    phi[lags] = -b[1:]
    return phi, len(e) * np.log(e @ e / len(e)) + (len(lags) + 1) * np.log(len(e))


def apply_filter(x: np.ndarray, phi: np.ndarray) -> np.ndarray:
    """phi(B) x_t for t = p+1..N (the first p hours have no complete past): Madsen 8.4 b and c."""
    return np.convolve(x - x.mean(), phi)[len(phi) - 1:len(x)]


def excess_kurtosis(x: np.ndarray) -> float:
    d = x - x.mean()
    return float((d ** 4).mean() / (d ** 2).mean() ** 2 - 3)


def top_share(x: np.ndarray, share: float = 0.01) -> float:
    """The share of sum (x_t - mean)^2 that comes from the top 1 % of hours (s_1% on Testing the tests)."""
    d2 = np.sort((x - x.mean()) ** 2)[::-1]
    return float(d2[:int(np.ceil(share * len(d2)))].sum() / d2.sum())


def period_label(part: pd.DataFrame) -> str:
    """'19 March – 31 December 2025', or with both years when the period crosses a new year."""
    a, b = part["local"].iloc[0], part["local"].iloc[-1] - pd.Timedelta("1h")  # the day of the last full hour
    return (f"{a.day} {a:%B} – {b.day} {b:%B %Y}" if a.year == b.year
            else f"{a.day} {a:%B %Y} – {b.day} {b:%B %Y}")


def plain_filter(x: np.ndarray, phi: np.ndarray) -> np.ndarray:
    """phi(B) x_t for t = p+1..N, without removing the mean (for regressors and the constant)."""
    return np.convolve(x, phi)[len(phi) - 1:len(x)]


def calendar_matrix(local: pd.Series) -> np.ndarray:
    """A constant and the hour-of-day and month dummies (the calendar means of Madsen 5.6.4)."""
    labels = pd.DataFrame({"hour": local.dt.hour.astype(str), "month": local.dt.month.astype(str)})
    d = pd.get_dummies(labels, drop_first=True).astype(float).to_numpy()
    return np.column_stack([np.ones(len(d)), d])


def gls_fit(y: np.ndarray, Z: np.ndarray, iterations: int = 2) -> dict:
    """Feasible generalised least squares for Y = Z beta + N, N an AR(p) (Madsen 5.6.4): least squares, an AR(p)
    for the residuals (p by AIC), then least squares on y and Z filtered with that AR(p); repeated."""
    beta, *_ = np.linalg.lstsq(Z, y, rcond=None)
    for _ in range(iterations):
        w = y - Z @ beta
        p = max(ar_select_order(w, maxlag=MAX_NOISE_ORDER, ic="aic", trend="n").ar_lags or [1])
        phi = np.r_[1.0, -AutoReg(w, lags=p, trend="n").fit().params]
        ys = plain_filter(y, phi)
        Zs = np.column_stack([plain_filter(Z[:, j], phi) for j in range(Z.shape[1])])
        beta, *_ = np.linalg.lstsq(Zs, ys, rcond=None)
    resid = ys - Zs @ beta
    k = Zs.shape[1]
    sigma2 = float(resid @ resid / (len(ys) - k))
    cov = sigma2 * np.linalg.pinv(Zs.T @ Zs)
    return {"p": p, "ys": ys, "Zs": Zs, "beta": beta, "resid": resid, "sigma2": sigma2, "cov": cov, "k": k}


def window(hours: pd.DataFrame, first, after) -> pd.DataFrame:
    """The rows from local day `first` up to (not including) local day `after`; None = the edge of the data."""
    keep = pd.Series(True, index=hours.index)
    if first:
        keep &= hours["local"] >= pd.Timestamp(first, tz=LOCAL)
    if after:
        keep &= hours["local"] < pd.Timestamp(after, tz=LOCAL)
    return hours[keep].reset_index(drop=True)


# ---------------------------------------------------------------------------
def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """df: the hourly dataframe of every zone; spec: its variables; plot_dir: plots/<name>/ (CSVs to open_loop/).
    dataframe: the name of another dataframe to analyse instead (data/dataframes/<name>.csv, the analysis year), so the
    dashboard of one dataframe can show this step for a longer period; df is used when that file does not exist."""
    if dataframe:
        from dataframe import building
        try:
            df = building.load_dataframe(dataframe, spec)
            print(f"  open_loop: analysing {dataframe} ({df['datetime_utc'].min():%Y-%m-%d} to {df['datetime_utc'].max():%Y-%m-%d})")
        except (FileNotFoundError, ValueError) as e:
            print(f"  open_loop: {e} Using the pipeline's own dataframe instead.")
    rows = {key: [] for key in ("calendar", "autocorrelation", "filters", "crosscorrelation", "loop", "same_hour",
                                "weekly", "options", "segments", "segment_tests")}

    for zone in ZONES:
        # ---------------------------------------------------------------
        # 1. DATA: the three columns of step 0 and the day-ahead price, gaps filled as in step 0
        # ---------------------------------------------------------------
        hours = df[df["bidding_zone"] == zone].sort_values("datetime_utc").reset_index(drop=True)
        hours = hours[["datetime_utc", *SERIES, DA_PRICE, "b_imbalance_price"]].copy()
        hours[SERIES + [DA_PRICE]] = hours[SERIES + [DA_PRICE]].interpolate(method="linear", limit_area="inside")
        hours = hours.dropna().reset_index(drop=True)
        hours["local"] = hours["datetime_utc"].dt.tz_convert(LOCAL)

        # ---------------------------------------------------------------
        # 9a. REGIMES: the weekly standard deviation of each spread over the whole year, and the candidate samples
        # ---------------------------------------------------------------
        week = hours["local"].dt.tz_localize(None).dt.to_period("W-SUN").dt.start_time
        for col in SPREADS:
            for start, g in hours.groupby(week)[col]:
                rows["weekly"].append({"zone": zone, "spread": col, "week": start.strftime("%Y-%m-%d"),
                                       "hours": len(g), "mean": g.mean(), "sd": g.std()})
        for name, (first, after) in OPTIONS.items():
            part = window(hours, first, after)
            bal, daid = part[ID_BAL].to_numpy(float), part[DA_ID].to_numpy(float)
            rows["options"].append({"zone": zone, "sample": name, "first": first or "", "after": after or "",
                                    "period": period_label(part) if len(part) else "", "hours": len(part), "id_bal_sd": bal.std(ddof=1), "da_id_sd": daid.std(ddof=1),
                                    "id_bal_mean": bal.mean(), "id_bal_kurtosis": excess_kurtosis(bal),
                                    "id_bal_top1": top_share(bal), "wind_sd": part[WIND].std(),
                                    # the typical hour: the median absolute deviation from the median (not driven by the
                                    # extremes), and the share of hours without regulation (imbalance price = day-ahead)
                                    "id_bal_mad": float(np.median(np.abs(bal - np.median(bal)))),
                                    "no_regulation": float((part["b_imbalance_price"] == part[DA_PRICE]).mean())})

        for role, (first, after) in SAMPLES.items():
            part = window(hours, first, after)
            n_hours = len(part)
            sample = period_label(part)  # the sample as far as the data reach, e.g. 19 March – 31 December 2025

            # -----------------------------------------------------------
            # 3. CALENDAR MEANS: what the clock explains is not a surprise, so it is taken out first
            # -----------------------------------------------------------
            adjusted = {}
            for col in SERIES:
                adjusted[col], r2 = remove_calendar(part[col], part["local"])
                rows["calendar"].append({"zone": zone, "sample": sample, "role": role, "series": col,
                                         "hours": n_hours, "r2": r2})

                # -------------------------------------------------------
                # 4. AUTOCORRELATION, as observed and after the calendar means (Madsen 6.3.1)
                # -------------------------------------------------------
                for version, values in (("observed", part[col].to_numpy(float)), ("calendar removed", adjusted[col])):
                    for k, r in enumerate(autocorrelations(values, MAX_ACF_LAG)):
                        rows["autocorrelation"].append({"zone": zone, "sample": sample, "series": col,
                                                        "version": version, "k": k, "r": r})

            # -----------------------------------------------------------
            # 5. PRE-WHITENING FILTER for the wind error (the input): BIC, with daily and weekly seasonal lags
            # -----------------------------------------------------------
            x = adjusted[WIND]
            aic = max(ar_select_order(x, maxlag=MAX_FILTER_ORDER, ic="aic").ar_lags or [1])
            bic = max(ar_select_order(x, maxlag=MAX_FILTER_ORDER, ic="bic").ar_lags or [1])
            # BIC over the plain ARs and the seasonal ones, on one common sample (Madsen 6.5.3 and 6.5.1)
            candidates = [(f"AR({q})", list(range(1, q + 1))) for q in range(1, MAX_FILTER_ORDER + 1)]
            candidates += [(filter_label(q, d, wk), seasonal_lags(q, d, wk)) for q in FILTER_SHORT
                           for d in FILTER_DAYS for wk in FILTER_WEEK if d or wk]
            scored = [(subset_ar(x, lags)[1], name, lags) for name, lags in candidates]
            _, used_name, used_lags = min(scored)
            phi = subset_ar(x, used_lags)[0]
            alpha = apply_filter(x, phi)                      # the pre-whitened wind error
            filter_row = {"zone": zone, "sample": sample, "hours": n_hours, "order_aic": aic, "order_bic": bic,
                          "used_filter": used_name, "used_params": len(used_lags) + 1, "used_maxlag": max(used_lags),
                          "white_hours": len(alpha), "band": 2 / np.sqrt(len(alpha)),
                          "acf_lag1_before": autocorrelations(x, 1)[1], "acf_lag24_before": autocorrelations(x, 24)[24]}
            # the residual check (Madsen 6.6.2), the bracket and the loop test of each filter: the one used and
            # the two plain ARs, to show what the choice of filter changes
            filters = {"used": (phi, len(used_lags)), "aic": (ar_filter(x, aic), aic), "bic": (ar_filter(x, bic), bic)}
            for name, (f_phi, n_par) in filters.items():
                res = apply_filter(x, f_phi)
                r_res = autocorrelations(res, WHITENESS_LAGS)[1:]
                q = len(res) * (r_res ** 2).sum()             # Madsen (6.107): chi-square(m - number of lags)
                filter_row.update({
                    f"{name}_acf_lag1": r_res[0], f"{name}_acf_lag24": r_res[23],
                    f"{name}_share_outside": float((np.abs(r_res) > 2 / np.sqrt(len(res))).mean()),
                    f"{name}_max_abs": float(np.abs(r_res).max()), f"{name}_max_lag": int(np.abs(r_res).argmax() + 1),
                    f"{name}_q": q, f"{name}_q_df": WHITENESS_LAGS - n_par,
                    f"{name}_q_p": float(chi2.sf(q, WHITENESS_LAGS - n_par))})
                for col in SPREADS:
                    b_f = apply_filter(adjusted[col], f_phi)
                    neg = np.array([crosscorrelation(res, b_f, -k) for k in range(1, CCF_LAG + 1)])
                    q_neg = len(res) * (neg ** 2).sum()
                    filter_row.update({f"{name}_bracket_{col}": bartlett_factor(res, b_f),
                                       f"{name}_loop_q_{col}": q_neg,
                                       f"{name}_loop_p_{col}": float(chi2.sf(q_neg, CCF_LAG))})

            for col in SPREADS:
                y = adjusted[col]
                beta = apply_filter(y, phi)                   # the spread filtered with the SAME filter
                lo, hi = np.quantile(y, CAP_QUANTILES)
                beta_capped = apply_filter(np.clip(y, lo, hi), phi)
                filter_row[f"bartlett_raw_{col}"] = bartlett_factor(x, y)
                filter_row[f"bartlett_white_{col}"] = bartlett_factor(alpha, beta)

                # -------------------------------------------------------
                # 6. CROSS-CORRELATIONS: raw, pre-whitened, pre-whitened with the spread capped
                # -------------------------------------------------------
                versions = {"raw": (x, y), "pre-whitened": (alpha, beta), "pre-whitened, capped": (alpha, beta_capped)}
                for version, (a, b) in versions.items():
                    r = {k: crosscorrelation(a, b, k) for k in range(-CCF_LAG, CCF_LAG + 1)}
                    for k, v in r.items():
                        rows["crosscorrelation"].append({"zone": zone, "sample": sample, "spread": col,
                                                         "version": version, "k": k, "r": v})

                    # ---------------------------------------------------
                    # 7. LOOP TEST: in an open loop the pre-whitened cross-correlation is zero at negative lags
                    # ---------------------------------------------------
                    n = len(a)
                    band = 2 / np.sqrt(n)
                    neg = np.array([r[-k] for k in range(1, CCF_LAG + 1)])
                    pos = np.array([r[k] for k in range(0, CCF_LAG + 1)])
                    q_neg, q_pos = n * (neg ** 2).sum(), n * (pos ** 2).sum()
                    rows["loop"].append({
                        "zone": zone, "sample": sample, "spread": col, "version": version, "n": n, "band": band,
                        "q_negative": q_neg, "df_negative": CCF_LAG, "p_negative": float(chi2.sf(q_neg, CCF_LAG)),
                        "outside_negative": " ".join(str(-k) for k in range(1, CCF_LAG + 1) if abs(r[-k]) > band),
                        "q_positive": q_pos, "df_positive": CCF_LAG + 1, "p_positive": float(chi2.sf(q_pos, CCF_LAG + 1)),
                        "r0": r[0], "max_negative": float(np.abs(neg).max())})

                # -------------------------------------------------------
                # 8. SAME HOUR: the lag-0 correlation, split by the day-ahead price of the hour
                # -------------------------------------------------------
                da = part[DA_PRICE].to_numpy(float)[len(phi) - 1:]   # aligned with alpha and beta
                groups = {"All hours": np.ones(len(da), bool), "Day-ahead price above zero": da > 0,
                          "Day-ahead price at or below zero": da <= 0}
                for group, mask in groups.items():
                    rows["same_hour"].append({"zone": zone, "sample": sample, "spread": col, "group": group,
                                              "hours": int(mask.sum()), "share": float(mask.mean()),
                                              "r0": float(np.corrcoef(alpha[mask], beta[mask])[0, 1])})
            rows["filters"].append(filter_row)
            print(f"  {zone} {sample}: {used_name} filter (plain AR: AIC {aic}, BIC {bic}); "
                  + "; ".join(f"{r['spread']} {r['version']} p_neg={r['p_negative']:.3f}" for r in rows["loop"]
                              if r["zone"] == zone and r["sample"] == sample))

        # ---------------------------------------------------------------
        # 10. SEGMENTS: the same transfer function in each segment, then one shared response or one per segment
        # ---------------------------------------------------------------
        lags = np.column_stack([hours[WIND].shift(k).to_numpy(float) for k in range(RESPONSE_LAGS + 1)])
        for col in SPREADS:
            for version in ("as observed", "capped"):
                fits = {}
                for name, first, after in SEGMENTS:
                    keep = ((hours["local"] >= pd.Timestamp(first, tz=LOCAL)) & (hours["local"] < pd.Timestamp(after, tz=LOCAL))
                            ).to_numpy() & ~np.isnan(lags).any(axis=1)
                    if keep.sum() < 24 * 30:          # a segment the data do not reach (yet)
                        continue
                    part = hours[keep]
                    y = part[col].to_numpy(float)
                    if version == "capped":
                        y = np.clip(y, *np.quantile(y, CAP_QUANTILES))
                    Z = np.column_stack([calendar_matrix(part["local"]), lags[keep]])
                    fit = gls_fit(y, Z)
                    fits[name] = fit
                    m = RESPONSE_LAGS + 1
                    r_res = autocorrelations(fit["resid"], 24)[1:]
                    q24 = len(fit["resid"]) * (r_res ** 2).sum()
                    rows["segments"].append({
                        "zone": zone, "spread": col, "version": version, "segment": name, "period": period_label(part),
                        "hours": int(keep.sum()), "noise_order": fit["p"], "sigma": np.sqrt(fit["sigma2"]),
                        "resid_acf1": r_res[0], "q24": q24, "q24_p": float(chi2.sf(q24, 24)),
                        **{f"w{k}": fit["beta"][-m + k] for k in range(m)},
                        **{f"se{k}": np.sqrt(fit["cov"][-m + k, -m + k]) for k in range(m)}})
                # the F-test (Madsen eq. 6.100) on the data weighted by 1 / sigma of each segment (Madsen ch. 3)
                m = RESPONSE_LAGS + 1
                for names in COMPARISONS:
                    if not all(n in fits for n in names):
                        continue
                    w = {n: 1 / np.sqrt(fits[n]["sigma2"]) for n in names}
                    ys = np.concatenate([fits[n]["ys"] * w[n] for n in names])
                    ssr_u = sum(float(fits[n]["resid"] @ fits[n]["resid"]) * w[n] ** 2 for n in names)
                    n_u = sum(fits[n]["k"] for n in names)
                    # restricted: each segment keeps its own calendar means, the response columns are shared
                    blocks, start = [], 0
                    widths = [fits[n]["k"] - m for n in names]
                    N = len(ys)
                    Zr = np.zeros((N, sum(widths) + m))
                    row = 0
                    for n, width in zip(names, widths):
                        Zs = fits[n]["Zs"] * w[n]
                        Zr[row:row + len(Zs), start:start + width] = Zs[:, :-m]
                        Zr[row:row + len(Zs), -m:] = Zs[:, -m:]
                        row += len(Zs)
                        start += width
                    beta_r, *_ = np.linalg.lstsq(Zr, ys, rcond=None)
                    res_r = ys - Zr @ beta_r
                    ssr_r = float(res_r @ res_r)
                    n_r = Zr.shape[1]
                    df1, df2 = n_u - n_r, N - n_u
                    F = ((ssr_r - ssr_u) / df1) / (ssr_u / df2)
                    cov_r = ssr_r / (N - n_r) * np.linalg.pinv(Zr.T @ Zr)
                    rows["segment_tests"].append({
                        "zone": zone, "spread": col, "version": version, "segments": ", ".join(names),
                        "hours": N, "F": F, "df1": df1, "df2": df2, "p": float(f_dist.sf(F, df1, df2)),
                        **{f"w{k}": beta_r[-m + k] for k in range(m)},
                        **{f"se{k}": np.sqrt(cov_r[-m + k, -m + k]) for k in range(m)}})
                print(f"  {zone} {col} {version}: segments {list(fits)}; "
                      + "; ".join(f"{r['segments']} F={r['F']:.2f} p={r['p']:.3f}" for r in rows["segment_tests"]
                                  if r["zone"] == zone and r["spread"] == col and r["version"] == version))

    # -------------------------------------------------------------------
    # 11. SAVING
    # -------------------------------------------------------------------
    out = plot_dir / "open_loop"
    out.mkdir(parents=True, exist_ok=True)
    for key, table in rows.items():
        pd.DataFrame(table).to_csv(out / f"{key}.csv", index=False)
    pd.DataFrame(EVENTS, columns=["date", "event", "description"]).to_csv(out / "events.csv", index=False)
    print(f"  wrote {out}")
