"""
transfer_function.py — The new model, applied: stage 1 of the plan, the Box–Jenkins transfer function with one input
(the "transfer_function" step of main.py).

This file is meant to be read from top to bottom, like a script. It follows Madsen (2008), Time Series Analysis
(Chapman & Hall), chapters 6 and 8. The web page "The new model, applied" explains each step; the page "The new model"
explains the theory, and "Choosing the model" the decisions taken before (open loop, no differencing, the filter,
the analysis year and its segments).

THE MODEL (Madsen eq. 8.37, one input), for each zone and spread, in each segment g of the analysis year:

    Y_t = mu_g(t) + [omega(B) / delta(B)] X_t + N_t,      phi_g(B) N_t = eps_t,      Var(eps_t) = sigma_g^2

    Y_t        the spread (EUR/MWh): DA-ID or ID-BAL
    X_t        the wind forecast error (MW): forecast minus actual, > 0 = less wind than forecast
    mu_g(t)    the calendar means of segment g: a constant, the hour of the day and the month (Madsen 5.6.4)
    omega(B)   omega_0 + omega_1 B + ... + omega_s B^s: the response in the hour of the error and the s hours after
    delta(B)   1 + delta_1 B + ... + delta_r B^r: how the response fades after that (r = 0: it stops after s hours)
    b          the delay, 0: the imbalance price is set for the hour of the error itself
    phi_g(B)   the noise model of segment g: an AR with daily and weekly seasonal lags (Madsen 6.5.1), chosen by BIC
    eps_t      white noise: the one-hour-ahead prediction error

The response omega(B)/delta(B) is shared by the three segments (pooled); the calendar means, the noise model and the
variance are not, since the rule changes changed them (Choosing the model, section 4). The impulse response is
h(B) = omega(B)/delta(B) = h_0 + h_1 B + ..., and the total effect H(1) = omega(1)/delta(1) (Madsen 8.10, 8.107).

WHAT THIS FILE DOES (for DK1 and DK2, DA-ID and ID-BAL)
    1. Data              as open_loop: gaps filled by linear interpolation; the analysis year and its three segments
    2. Identification    the pre-whitened cross-correlation on the analysis year, h_k = r_ab(k) s_b / s_a (eq. 8.69),
                         k = 0..24, with its band +-2/sqrt(N) (Madsen 8.4, Example 8.1)
    3. Noise model       per segment: a preliminary least-squares fit (calendar means and the wind error at lags
                         0..S_MAX), and the seasonal AR of lowest BIC for its residuals (Madsen 6.5.3, 6.5.1)
    4. Candidates        b = 0, r = 0..R_MAX, s = 0..S_MAX, each estimated per segment by the prediction error method
                         (Madsen 8.6.3): all parameters together, minimising the sum of squared one-hour-ahead
                         prediction errors. Compared by BIC = N log sigma^2 + n log N (eq. 6.103), summed over segments
    5. Pooled model      the chosen candidate with one response for the three segments: each segment's prediction errors
                         divided by its sigma_g from step 4 (weighted least squares, Madsen ch. 3)
    6. Uncertainty       the model's covariance sigma^2 (J'J)^-1 (Madsen 6.4.3: J the Jacobian of the prediction errors)
                         and the block sandwich (J'J)^-1 [sum_g s_g s_g'] (J'J)^-1, s_g = sum over block g of J_t eps_t,
                         with blocks of one hour and of one week (The new model, section 7)
    7. Model checking    the residual autocorrelation, lags 1..48 and the portmanteau test (Madsen 6.6.2), and the
                         cross-correlation between the residuals and the pre-whitened input, lags -48..48
                         (eqs. 8.64 and 8.65; the negative lags check the open loop once more)
    8. The effect        h_k and H(1) with standard errors (delta method); the F-test of omega = 0 (eq. 6.100); the Wald
                         test with the block sandwich, p-value by the block wild bootstrap (Shao 2010); the residual
                         variance without and with the wind error, per segment (Example 8.1)
    9. Robustness        the Huber estimate (Madsen 6.3.1; Huber 1964), the spreads capped at their 1st and 99th
                         percentiles, and one response per segment against the shared one (eq. 6.100, and the Wald test
                         with the sandwich of one-hour blocks)
    10. Cross-validation the weeks of the analysis year in FOLDS groups; the model is estimated without one group and
                         predicts it one hour ahead, with and without the wind error (Madsen 6.6.1)
    11. Saving           CSV files, read by the web step

OUTPUT (plots/<name>/transfer_function/)
    identification.csv  per zone and spread: lag k, the pre-whitened cross-correlation r, h_k per 100 MW and its band
    noise.csv           per zone, spread and segment: the noise model chosen by BIC
    candidates.csv      per zone, spread and candidate (r, s): parameters, BIC summed over the segments, the choice
    estimates.csv       per zone, spread, model (pooled, A, B, C, Huber, capped) and parameter: estimate and standard
                        errors (the model's, one-hour blocks, one-week blocks); omega per 100 MW of wind error
    response.csv        per zone, spread, model and hour k = 0..H_SHOW: h_k per 100 MW with its standard error
    effects.csv         per zone and spread: the chosen model, H(1), the F-test, the Wald test, the segment comparison
    variance.csv        per zone, spread and segment: the residual variance without and with the wind error
    checks.csv          per zone, spread and segment (and pooled): residual autocorrelation and the portmanteau tests
    check_series.csv    per zone, spread and kind (acf, ccf): lag k and r of the pooled residuals
    crossval.csv        per zone and spread: mean squared one-hour-ahead prediction error, in and out of the
                        estimation hours, with and without the wind error
"""

import numpy as np
import pandas as pd
from scipy.optimize import least_squares
from scipy.signal import lfilter
from scipy.stats import chi2, f as f_dist

from models.open_loop import (WIND, SPREADS, SERIES, ZONES, LOCAL, YEAR, SEGMENTS, CAP_QUANTILES, DA_PRICE,
                              autocorrelations, remove_calendar, seasonal_lags, filter_label, subset_ar, apply_filter,
                              calendar_matrix, window)

# main.py deletes these folders under plots/<name>/ before the step runs, so no old result is left behind
FOLDERS = ["transfer_function"]

# ---------------------------------------------------------------------------
# SETTINGS
# ---------------------------------------------------------------------------
S_MAX = 3            # the candidates: s = 0..S_MAX hours of direct response ...
R_MAX = 1            # ... and r = 0..R_MAX (r = 1: the response fades by the same factor every hour)
IDENT_LAGS = 24      # identification: the pre-whitened cross-correlation at lags 0..IDENT_LAGS
H_SHOW = 12          # the impulse response reported for hours 0..H_SHOW
CHECK_LAGS = 48      # model checking: residual autocorrelation at lags 1..48, cross-correlation at -48..48
WHITE_LAGS = (48, 168)  # the portmanteau test of the residuals at these m
CCF_M = 24           # eq. 8.65: Q = N sum_{k=0..m} r_ea(k)^2, chi-square(m - r - s)
NOISE_PLAIN = 48     # the noise candidates: AR(1)..AR(NOISE_PLAIN), and the seasonal ARs of open_loop's filter
NOISE_SHORT, NOISE_DAYS, NOISE_WEEK = range(1, 7), (0, 1, 2), (False, True)
FILTER_PLAIN = 60    # the pre-whitening filter: as open_loop (plain ARs up to 60 and the seasonal ones), by BIC
BURN = 336           # hours before a segment used to start the filter omega(B)/delta(B) X_t
WEEK = 168           # the block of the sandwich and of the bootstrap: one week
FOLDS = 4            # cross-validation: week w of the year goes to group w mod FOLDS
DRAWS = 9999         # block wild bootstrap draws for the p-value of the Wald test
HUBER_C = 1.345      # the Huber constant: residuals beyond 1.345 robust standard deviations get less weight
PER = 100.0          # omega and h_k are reported per 100 MW of wind error
SEED = 2025


# ---------------------------------------------------------------------------
# SMALL TOOLS
# ---------------------------------------------------------------------------
def noise_candidates() -> list:
    """The AR noise models compared by BIC: plain AR(q), and AR(q) with daily and weekly seasonal lags (Madsen 6.5.1)."""
    out = [(f"AR({q})", list(range(1, q + 1))) for q in range(1, NOISE_PLAIN + 1)]
    out += [(filter_label(q, d, wk), seasonal_lags(q, d, wk)) for q in NOISE_SHORT for d in NOISE_DAYS
            for wk in NOISE_WEEK if d or wk]
    return out


def choose_ar(x: np.ndarray, plain_max: int) -> tuple[str, list]:
    """The AR (plain or seasonal) of lowest BIC for x (Madsen 6.5.3), on one common sample (subset_ar)."""
    cands = [(f"AR({q})", list(range(1, q + 1))) for q in range(1, plain_max + 1)]
    cands += [(filter_label(q, d, wk), seasonal_lags(q, d, wk)) for q in NOISE_SHORT for d in NOISE_DAYS
              for wk in NOISE_WEEK if d or wk]
    _, name, lags = min((subset_ar(x, lags)[1], name, lags) for name, lags in cands)
    return name, lags


def robust_se(a: np.ndarray, e: np.ndarray, k: int) -> tuple[float, float]:
    """r = corr(a_t, e_t+k) and its standard error when the sizes of the products vary (heavy tails): sqrt(sum u^2 v^2)
    / sqrt(sum u^2 sum v^2), u, v the centred pairs. Under independence and finite fourth moments it is about
    1/sqrt(N), the book's band (Madsen 6.6.2, 8.64); when the large residuals fall in hours with large inputs, it is
    larger."""
    if k >= 0:
        u, v = a[:len(a) - k], e[k:]
    else:
        u, v = a[-k:], e[:len(e) + k]
    ok = np.isfinite(u) & np.isfinite(v)
    u, v = u[ok] - u[ok].mean(), v[ok] - v[ok].mean()
    den = np.sqrt((u * u).sum() * (v * v).sum())
    return float((u * v).sum() / den), float(np.sqrt((u * u * v * v).sum()) / den)


def sandwich(J: np.ndarray, e: np.ndarray, blocks: np.ndarray) -> np.ndarray:
    """(J'J)^-1 [sum_g s_g s_g'] (J'J)^-1, s_g = sum_{t in g} J_t e_t: the variance that the block wild bootstrap
    approximates by drawing (Shao 2010); blocks of one hour = heteroskedasticity-robust (White 1980)."""
    inv = np.linalg.pinv(J.T @ J)
    S = np.zeros((blocks.max() + 1, J.shape[1]))
    np.add.at(S, blocks, J * e[:, None])
    return inv @ (S.T @ S) @ inv, S @ inv   # the covariance, and each block's contribution to theta* - theta


# ---------------------------------------------------------------------------
# THE MODEL OF ONE SEGMENT: prediction errors and their Jacobian
# ---------------------------------------------------------------------------
class Segment:
    """Y_t = Z_t c + [omega(B)/delta(B)] X_t + N_t, N_t = u_t, eps_t = phi(B) u_t, on hours i0..i1-1 of the zone's series.
    theta = (c, omega_0..omega_s, delta_1..delta_r, a_l for the noise lags l): phi(B) = 1 - sum_l a_l B^l.
    s = None: no input (the model without the wind error). The first max(lags) hours of the segment only serve as the
    past of the noise filter, so eps_t exists for t = i0 + m .. i1 - 1."""

    def __init__(self, y_full, x_full, local, i0, i1, lags, s, r, cap=False):
        self.y = y_full[i0:i1].copy()
        if cap:
            self.y = np.clip(self.y, *np.quantile(self.y, CAP_QUANTILES))
        self.Z = calendar_matrix(local.iloc[i0:i1])
        self.xb = x_full[i0 - BURN:i1]                    # the input, with BURN hours before the segment
        self.lags, self.m = np.array(lags), max(lags)
        self.s, self.r = s, (r if s is not None else 0)
        self.n = i1 - i0
        self.kc = self.Z.shape[1]
        self.kw = 0 if s is None else s + 1
        self.k = self.kc + self.kw + self.r + len(lags)
        self.hours = np.arange(i0 + self.m, i1)           # the zone-series index of each eps_t

    def split(self, th):
        c = th[:self.kc]
        w = th[self.kc:self.kc + self.kw]
        d = th[self.kc + self.kw:self.kc + self.kw + self.r]
        a = th[self.kc + self.kw + self.r:]
        return c, w, d, a

    def phi(self, v, a):
        """phi(B) v_t = v_t - sum_l a_l v_t-l, for t = m..n-1 (v: one value per hour of the segment, or a matrix)."""
        out = v[self.m:].copy()
        for l, al in zip(self.lags, a):
            out -= al * v[self.m - l:self.n - l]
        return out

    def shifted(self, z, k):
        """z (computed on xb, BURN hours longer) at hour t - k, for the hours of the segment."""
        return z[BURN - k:BURN - k + self.n]

    def input_part(self, w, d):
        if self.s is None:
            return np.zeros(self.n)
        return self.shifted(lfilter(w, np.r_[1.0, d], self.xb), 0)

    def residuals(self, th):
        c, w, d, a = self.split(th)
        u = self.y - self.Z @ c - self.input_part(w, d)
        return self.phi(u, a)

    def jacobian(self, th):
        c, w, d, a = self.split(th)
        u = self.y - self.Z @ c - self.input_part(w, d)
        cols = [-self.phi(self.Z, a)]
        if self.s is not None:
            q = lfilter([1.0], np.r_[1.0, d], self.xb)                    # X_t / delta(B)
            cols.append(np.column_stack([-self.phi(self.shifted(q, k), a) for k in range(self.kw)]))
            if self.r:
                q2 = lfilter(w, np.convolve(np.r_[1.0, d], np.r_[1.0, d]), self.xb)   # omega(B)/delta(B)^2 X_t
                cols.append(np.column_stack([self.phi(self.shifted(q2, j), a) for j in range(1, self.r + 1)]))
        cols.append(np.column_stack([-u[self.m - l:self.n - l] for l in self.lags]))
        return np.column_stack(cols)

    def start(self):
        """Starting values: least squares with the wind error at lags 0..s, an AR for its residuals, least squares
        again on the filtered data (feasible GLS, Madsen 5.6.4); delta = 0."""
        X = np.column_stack([self.shifted(self.xb, k) for k in range(self.kw)]) if self.kw else np.zeros((self.n, 0))
        R = np.column_stack([self.Z, X])
        b, *_ = np.linalg.lstsq(R, self.y, rcond=None)
        u = self.y - R @ b
        A = np.column_stack([u[self.m - l:self.n - l] for l in self.lags])
        a, *_ = np.linalg.lstsq(A, u[self.m:], rcond=None)
        b, *_ = np.linalg.lstsq(self.phi(R, a), self.phi(self.y, a), rcond=None)
        return np.r_[b, np.zeros(self.r), a]


def fit_segment(seg: Segment, x0=None) -> dict:
    """The prediction error method (Madsen 8.6.3): theta minimising sum eps_t(theta)^2, by Levenberg–Marquardt."""
    res = least_squares(seg.residuals, seg.start() if x0 is None else x0, jac=seg.jacobian, method="lm")
    e = seg.residuals(res.x)
    S = float(e @ e)
    return {"theta": res.x, "e": e, "S": S, "N": len(e), "k": seg.k, "sigma2": S / (len(e) - seg.k),
            "bic": len(e) * np.log(S / len(e)) + seg.k * np.log(len(e)), "J": seg.jacobian(res.x)}


class Pooled:
    """The three segments with one shared response: theta = (c_g, a_g for each g) then (omega, delta); the prediction
    errors of segment g are divided by sigma_g (weighted least squares). mask: the hours whose errors are fitted."""

    def __init__(self, segs, sigmas, mask=None):
        self.segs, self.w = segs, 1 / np.sqrt(np.asarray(sigmas))
        self.kw, self.r = segs[0].kw, segs[0].r
        self.own = [g.kc + len(g.lags) for g in segs]
        self.k = sum(self.own) + self.kw + self.r
        self.hours = np.concatenate([g.hours for g in segs])
        self.mask = np.ones(len(self.hours), bool) if mask is None else mask

    def theta_of(self, th, i):
        start = sum(self.own[:i])
        g = self.segs[i]
        own = th[start:start + self.own[i]]
        shared = th[sum(self.own):]
        return np.r_[own[:g.kc], shared, own[g.kc:]]

    def residuals_all(self, th):
        return np.concatenate([w * g.residuals(self.theta_of(th, i)) for i, (g, w) in enumerate(zip(self.segs, self.w))])

    def residuals(self, th):
        return self.residuals_all(th)[self.mask]

    def jacobian(self, th):
        J = np.zeros((len(self.hours), self.k))
        row, start, shared = 0, 0, sum(self.own)
        for i, (g, w) in enumerate(zip(self.segs, self.w)):
            Jg = w * g.jacobian(self.theta_of(th, i))
            n = Jg.shape[0]
            J[row:row + n, start:start + g.kc] = Jg[:, :g.kc]
            J[row:row + n, shared:] = Jg[:, g.kc:g.kc + self.kw + self.r]
            J[row:row + n, start + g.kc:start + self.own[i]] = Jg[:, g.kc + self.kw + self.r:]
            row += n
            start += self.own[i]
        return J[self.mask]

    def start_from(self, thetas):
        """Each segment's own parameters from its separate fit; the shared response from their weighted average."""
        own, shared = [], []
        for g, th in zip(self.segs, thetas):
            own.append(np.r_[th[:g.kc], th[g.kc + self.kw + self.r:]])
            shared.append(th[g.kc:g.kc + self.kw + self.r])
        return np.r_[np.concatenate(own), np.mean(shared, axis=0)]


def fit_pooled(model: Pooled, x0, loss="linear", f_scale=1.0) -> dict:
    if loss == "linear":
        res = least_squares(model.residuals, x0, jac=model.jacobian, method="lm")
    else:
        res = least_squares(model.residuals, x0, jac=model.jacobian, method="trf", loss=loss, f_scale=f_scale)
    e = model.residuals(res.x)
    S = float(e @ e)
    return {"theta": res.x, "e": e, "S": S, "N": len(e), "k": model.k, "J": model.jacobian(res.x)}


def response(w, d, horizon=H_SHOW) -> np.ndarray:
    """h_0..h_horizon of omega(B)/delta(B) (b = 0): the impulse response, Madsen (8.10)."""
    imp = np.zeros(horizon + 1)
    imp[0] = 1.0
    return lfilter(w, np.r_[1.0, d], imp)


def response_cov(w, d, V, horizon=H_SHOW) -> tuple[np.ndarray, np.ndarray, float, float]:
    """h_k and H(1) = omega(1)/delta(1) with their standard errors by the delta method (numerical gradient), V the
    covariance of (omega, delta)."""
    p = np.r_[w, d]
    kw = len(w)

    def f(q):
        h = response(q[:kw], q[kw:], horizon)
        return np.r_[h, q[:kw].sum() / (1 + q[kw:].sum())]

    base = f(p)
    G = np.column_stack([(f(p + np.eye(len(p))[j] * 1e-6) - base) / 1e-6 for j in range(len(p))])
    C = G @ V @ G.T
    se = np.sqrt(np.clip(np.diag(C), 0, None))
    return base[:-1], se[:-1], float(base[-1]), float(se[-1])


# ---------------------------------------------------------------------------
def run(df: pd.DataFrame, spec, plot_dir, dataframe: str | None = None):
    """df: the hourly dataframe of every zone; plot_dir: plots/<name>/ (CSVs to transfer_function/). dataframe: the
    name of another dataframe to analyse instead (data/dataframes/<name>.csv: the analysis year), as open_loop."""
    if dataframe:
        from dataframe import building
        try:
            df = building.load_dataframe(dataframe, spec)
            print(f"  transfer_function: analysing {dataframe}")
        except (FileNotFoundError, ValueError) as e:
            print(f"  transfer_function: {e} Using the pipeline's own dataframe instead.")
    rows = {key: [] for key in ("identification", "noise", "candidates", "estimates", "response", "effects",
                                "variance", "checks", "check_series", "crossval")}
    rng = np.random.default_rng(SEED)

    for zone in ZONES:
        # ---------------------------------------------------------------
        # 1. DATA: as open_loop (and step 0): gaps filled by linear interpolation
        # ---------------------------------------------------------------
        hours = df[df["bidding_zone"] == zone].sort_values("datetime_utc").reset_index(drop=True)
        hours = hours[["datetime_utc", *SERIES, DA_PRICE]].copy()
        hours[SERIES] = hours[SERIES].interpolate(method="linear", limit_area="inside")
        hours = hours.dropna(subset=SERIES).reset_index(drop=True)
        hours["local"] = hours["datetime_utc"].dt.tz_convert(LOCAL)
        x_full = hours[WIND].to_numpy(float)
        local = hours["local"]
        in_year = ((local >= pd.Timestamp(YEAR[0], tz=LOCAL)) & (local < pd.Timestamp(YEAR[1], tz=LOCAL))).to_numpy()
        y0 = int(np.flatnonzero(in_year)[0])                 # the first hour of the analysis year
        bounds = []
        for name, first, after in SEGMENTS:
            idx = np.flatnonzero(((local >= pd.Timestamp(first, tz=LOCAL)) & (local < pd.Timestamp(after, tz=LOCAL))).to_numpy())
            bounds.append((name, int(idx[0]), int(idx[-1]) + 1))
        week_of = lambda i: (i - y0) // WEEK                 # the week of the analysis year of zone-series hour i

        # ---------------------------------------------------------------
        # 2. IDENTIFICATION: the pre-whitened cross-correlation on the analysis year (Madsen 8.4)
        # ---------------------------------------------------------------
        part = window(hours, *YEAR)
        adjusted = {col: remove_calendar(part[col], part["local"])[0] for col in SERIES}
        f_name, f_lags = choose_ar(adjusted[WIND], FILTER_PLAIN)
        f_phi = subset_ar(adjusted[WIND], f_lags)[0]
        alpha = apply_filter(adjusted[WIND], f_phi)          # the pre-whitened wind error, hours p..N-1 of the year
        alpha_full = np.full(len(hours), np.nan)
        alpha_full[y0 + len(f_phi) - 1:y0 + len(f_phi) - 1 + len(alpha)] = alpha

        for col in SPREADS:
            spread = SPREADS.index(col)
            y_full = hours[col].to_numpy(float)
            beta = apply_filter(adjusted[col], f_phi)
            scale = beta.std() / alpha.std() * PER             # eq. 8.69: h_k = r(k) s_beta / s_alpha
            band = 2 / np.sqrt(len(alpha))
            for k in range(IDENT_LAGS + 1):
                r = float(np.corrcoef(alpha[:len(alpha) - k], beta[k:])[0, 1])
                rows["identification"].append({"zone": zone, "spread": col, "k": k, "r": r, "h": r * scale,
                                               "band": band, "band_h": band * scale, "filter": f_name,
                                               "hours": len(alpha), "sd_alpha": float(alpha.std()),
                                               "sd_wind": float(part[WIND].std())})

            # -----------------------------------------------------------
            # 3. NOISE MODEL per segment: the seasonal AR of lowest BIC for the residuals of a preliminary fit
            # -----------------------------------------------------------
            noise = {}
            for name, i0, i1 in bounds:
                pre = Segment(y_full, x_full, local, i0, i1, [1], S_MAX, 0)
                X = np.column_stack([pre.shifted(pre.xb, k) for k in range(S_MAX + 1)])
                R = np.column_stack([pre.Z, X])
                b, *_ = np.linalg.lstsq(R, pre.y, rcond=None)
                n_name, n_lags = choose_ar(pre.y - R @ b, NOISE_PLAIN)
                noise[name] = (n_name, n_lags)
                rows["noise"].append({"zone": zone, "spread": col, "segment": name, "noise": n_name,
                                      "noise_params": len(n_lags), "max_lag": max(n_lags), "hours": i1 - i0})

            # -----------------------------------------------------------
            # 4. CANDIDATES: b = 0, r = 0..R_MAX, s = 0..S_MAX, per segment by the prediction error method; BIC
            # -----------------------------------------------------------
            fits = {}
            for r in range(R_MAX + 1):
                for s in range(S_MAX + 1):
                    segs = [Segment(y_full, x_full, local, i0, i1, noise[name][1], s, r) for name, i0, i1 in bounds]
                    fits[(r, s)] = (segs, [fit_segment(g) for g in segs])
            bic = {key: sum(f["bic"] for f in fs) for key, (_, fs) in fits.items()}
            r_ch, s_ch = min(bic, key=bic.get)
            for (r, s), value in bic.items():
                rows["candidates"].append({"zone": zone, "spread": col, "r": r, "s": s,
                                           "params": sum(f["k"] for f in fits[(r, s)][1]), "bic": value,
                                           "delta_bic": value - bic[(r_ch, s_ch)], "chosen": (r, s) == (r_ch, s_ch)})
            segs, sep = fits[(r_ch, s_ch)]
            kw, kr = s_ch + 1, r_ch
            print(f"  {zone} {col}: noise {', '.join(n for n, _ in noise.values())}; chosen r = {r_ch}, s = {s_ch}")

            # the model without the wind error, per segment (for Example 8.1 and the F-test)
            segs0 = [Segment(y_full, x_full, local, i0, i1, noise[name][1], None, 0) for name, i0, i1 in bounds]
            sep0 = [fit_segment(g) for g in segs0]

            # -----------------------------------------------------------
            # 5. POOLED MODEL: one response, each segment weighted by 1 / sigma_g (Madsen ch. 3)
            # -----------------------------------------------------------
            sigmas = [f["sigma2"] for f in sep]
            pooled = Pooled(segs, sigmas)
            pf = fit_pooled(pooled, pooled.start_from([f["theta"] for f in sep]))
            pooled0 = Pooled(segs0, sigmas)
            pf0 = fit_pooled(pooled0, pooled0.start_from([f["theta"] for f in sep0]))

            # -----------------------------------------------------------
            # 6. UNCERTAINTY: the model's covariance and the block sandwich (one hour, one week)
            # -----------------------------------------------------------
            sub = slice(sum(pooled.own), pooled.k)               # the shared response (omega, delta)
            J, e = pf["J"], pf["e"]
            V_model = pf["S"] / (pf["N"] - pf["k"]) * np.linalg.pinv(J.T @ J)
            V_hour, _ = sandwich(J, e, np.arange(len(e)))
            weeks = week_of(pooled.hours)
            V_week, contrib = sandwich(J, e, weeks - weeks.min())
            th = pf["theta"][sub]
            names = [f"omega_{k}" for k in range(kw)] + [f"delta_{j}" for j in range(1, kr + 1)]
            scale = np.r_[np.full(kw, PER), np.ones(kr)]

            def add_estimates(model, theta, covs):
                for j, nm in enumerate(names):
                    rows["estimates"].append({"zone": zone, "spread": col, "model": model, "parameter": nm,
                                              "estimate": theta[j] * scale[j],
                                              **{f"se_{key}": (np.sqrt(V[j, j]) * scale[j] if V is not None else None)
                                                 for key, V in covs.items()}})

            add_estimates("pooled", th, {"model": V_model[sub, sub], "hour": V_hour[sub, sub], "week": V_week[sub, sub]})
            h, h_se, H1, H1_se = response_cov(th[:kw], th[kw:], V_week[sub, sub])
            for k in range(H_SHOW + 1):
                rows["response"].append({"zone": zone, "spread": col, "model": "pooled", "k": k, "h": h[k] * PER,
                                         "se": h_se[k] * PER})
            # the response to a wind innovation alpha_t of 100 MW, as the wind error then persists: X_t = alpha_t /
            # pi(B) (the pre-whitening filter), so Y responds with g(B) = h(B) / pi(B). It is linear in omega (for
            # r = 0), so its standard error follows from V_week; the filter pi(B) is taken as known
            psi = lfilter([1.0], f_phi, np.r_[1.0, np.zeros(H_SHOW)])           # X_t+k after alpha_t = 1
            basis = np.column_stack([lfilter(np.eye(kw)[j], np.r_[1.0, th[kw:]], psi) for j in range(kw)])
            g = basis @ th[:kw]
            w_only = slice(sum(pooled.own), sum(pooled.own) + kw)           # omega within theta
            g_se = np.sqrt(np.einsum("ij,jk,ik->i", basis, V_week[w_only, w_only], basis))
            for k in range(H_SHOW + 1):
                rows["response"].append({"zone": zone, "spread": col, "model": "innovation", "k": k, "h": g[k] * PER,
                                         "se": g_se[k] * PER, "wind": psi[k]})

            # per segment (step 4's fits): estimates with the model's and the one-hour sandwich (few weeks per segment)
            seg_theta, seg_V = [], []
            for (name, i0, i1), g, f in zip(bounds, segs, sep):
                gs = slice(g.kc, g.kc + kw + kr)
                Vm = f["sigma2"] * np.linalg.pinv(f["J"].T @ f["J"])
                Vh, _ = sandwich(f["J"], f["e"], np.arange(len(f["e"])))
                seg_theta.append(f["theta"][gs])
                seg_V.append(Vh[gs, gs])
                add_estimates(name, f["theta"][gs], {"model": Vm[gs, gs], "hour": Vh[gs, gs], "week": None})
                hg, hg_se, _, _ = response_cov(f["theta"][gs][:kw], f["theta"][gs][kw:], Vh[gs, gs])
                for k in range(H_SHOW + 1):
                    rows["response"].append({"zone": zone, "spread": col, "model": name, "k": k, "h": hg[k] * PER,
                                             "se": hg_se[k] * PER})
                # Example 8.1: the residual variance without and with the wind error
                f0 = sep0[[b[0] for b in bounds].index(name)]
                rows["variance"].append({"zone": zone, "spread": col, "segment": name, "hours": f["N"],
                                         "var_without": f0["S"] / f0["N"], "var_with": f["S"] / f["N"],
                                         "fall": 1 - f["S"] / f0["S"]})

            # -----------------------------------------------------------
            # 7. MODEL CHECKING: residual autocorrelation and the cross-correlation with the pre-whitened input
            # -----------------------------------------------------------
            e_full = np.full(len(hours), np.nan)
            e_full[pooled.hours] = e
            check = {"zone": zone, "spread": col, "segment": "pooled", "hours": len(e)}
            n_noise = max(len(g.lags) for g in segs)
            acf = {k: robust_se(e_full, e_full, k) for k in range(1, max(WHITE_LAGS) + 1)}
            for m in WHITE_LAGS:
                q = len(e) * sum(acf[k][0] ** 2 for k in range(1, m + 1))
                qr = sum((acf[k][0] / acf[k][1]) ** 2 for k in range(1, m + 1))   # the same with robust variances
                check.update({f"q{m}": q, f"q{m}_df": m - n_noise, f"q{m}_p": float(chi2.sf(q, m - n_noise)),
                              f"q{m}_robust": qr, f"q{m}_robust_p": float(chi2.sf(qr, m - n_noise))})
            ccf = {k: robust_se(alpha_full, e_full, k) for k in range(-CHECK_LAGS, CHECK_LAGS + 1)}
            n_pairs = int(np.sum(np.isfinite(alpha_full) & np.isfinite(e_full)))
            band = 2 / np.sqrt(len(e))
            pos, neg = range(CCF_M + 1), range(-CHECK_LAGS, 0)
            q_pos = n_pairs * sum(ccf[k][0] ** 2 for k in pos)
            q_neg = n_pairs * sum(ccf[k][0] ** 2 for k in neg)
            qr_pos = sum((ccf[k][0] / ccf[k][1]) ** 2 for k in pos)
            qr_neg = sum((ccf[k][0] / ccf[k][1]) ** 2 for k in neg)
            df_pos = CCF_M - r_ch - s_ch
            check.update({"acf1": acf[1][0], "acf24": acf[24][0],
                          "outside_acf": int(sum(abs(acf[k][0]) > band for k in range(1, CHECK_LAGS + 1))),
                          "band": band, "qx_pos": q_pos, "qx_pos_df": df_pos, "qx_pos_p": float(chi2.sf(q_pos, df_pos)),
                          "qx_pos_robust": qr_pos, "qx_pos_robust_p": float(chi2.sf(qr_pos, df_pos)),
                          "qx_neg": q_neg, "qx_neg_df": CHECK_LAGS, "qx_neg_p": float(chi2.sf(q_neg, CHECK_LAGS)),
                          "qx_neg_robust": qr_neg, "qx_neg_robust_p": float(chi2.sf(qr_neg, CHECK_LAGS)),
                          "r_minus1": ccf[-1][0], "se_minus1": ccf[-1][1],
                          "outside_ccf": " ".join(str(k) for k, (v, _) in ccf.items() if abs(v) > band),
                          "outside_ccf_robust": " ".join(str(k) for k, (v, se) in ccf.items() if abs(v) > 2 * se)})
            rows["checks"].append(check)
            for k in range(1, CHECK_LAGS + 1):
                rows["check_series"].append({"zone": zone, "spread": col, "kind": "acf", "k": k, "r": acf[k][0],
                                             "band": band, "band_robust": 2 * acf[k][1]})
            for k, (v, se) in ccf.items():
                rows["check_series"].append({"zone": zone, "spread": col, "kind": "ccf", "k": k, "r": v,
                                             "band": band, "band_robust": 2 * se})
            for (name, _, _), f, g in zip(bounds, sep, segs):    # the same per segment, as the book does
                rs = autocorrelations(f["e"], max(WHITE_LAGS))[1:]
                row = {"zone": zone, "spread": col, "segment": name, "hours": f["N"], "acf1": rs[0], "acf24": rs[23],
                       "band": 2 / np.sqrt(f["N"]), "outside_acf": int(np.sum(np.abs(rs[:CHECK_LAGS]) > 2 / np.sqrt(f["N"])))}
                for m in WHITE_LAGS:
                    q = f["N"] * float(np.sum(rs[:m] ** 2))
                    qr = sum((v / se) ** 2 for v, se in (robust_se(f["e"], f["e"], k) for k in range(1, m + 1)))
                    row.update({f"q{m}": q, f"q{m}_df": m - len(g.lags), f"q{m}_p": float(chi2.sf(q, m - len(g.lags))),
                                f"q{m}_robust": qr, f"q{m}_robust_p": float(chi2.sf(qr, m - len(g.lags)))})
                rows["checks"].append(row)

            # -----------------------------------------------------------
            # 8. THE EFFECT: F-test of omega = 0 (eq. 6.100); Wald test with the weekly sandwich, bootstrap p-value
            # -----------------------------------------------------------
            S1, S2, n1, n2, N = pf0["S"], pf["S"], pf0["k"], pf["k"], pf["N"]
            F = ((S1 - S2) / (n2 - n1)) / (S2 / (N - n2))
            wsub = slice(sum(pooled.own), sum(pooled.own) + kw)  # omega only: delta is not defined when omega = 0
            Vw = V_week[wsub, wsub]
            W = float(th[:kw] @ np.linalg.solve(Vw, th[:kw]))
            A = contrib[:, wsub]                                  # each week's contribution to omega* - omega
            eta = rng.choice([-1.0, 1.0], size=(DRAWS, A.shape[0]))
            d = eta @ A
            W_star = np.einsum("ij,ij->i", d @ np.linalg.inv(Vw), d)
            p_boot = (1 + int(np.sum(W_star >= W))) / (DRAWS + 1)

            # segments: one response per segment (separate fits) against the shared one
            S_sep = sum(f["S"] / f["sigma2"] for f in sep)
            n_sep = sum(f["k"] for f in sep)
            df1 = (len(segs) - 1) * (kw + kr)
            F_seg = ((pf["S"] - S_sep) / df1) / (S_sep / (N - n_sep))
            dvec = np.concatenate([seg_theta[i] - seg_theta[i + 1] for i in range(len(segs) - 1)])
            q_ = kw + kr
            Vd = np.zeros((len(dvec), len(dvec)))
            for i in range(len(segs) - 1):
                Vd[i * q_:(i + 1) * q_, i * q_:(i + 1) * q_] = seg_V[i] + seg_V[i + 1]
                if i + 1 < len(segs) - 1:
                    Vd[i * q_:(i + 1) * q_, (i + 1) * q_:(i + 2) * q_] = -seg_V[i + 1]
                    Vd[(i + 1) * q_:(i + 2) * q_, i * q_:(i + 1) * q_] = -seg_V[i + 1]
            W_seg = float(dvec @ np.linalg.solve(Vd, dvec))

            # -----------------------------------------------------------
            # 9. ROBUSTNESS: the Huber estimate, and the spreads capped at their 1st and 99th percentiles
            # -----------------------------------------------------------
            s_hat = 1.4826 * float(np.median(np.abs(e - np.median(e))))
            hub = fit_pooled(pooled, pf["theta"], loss="huber", f_scale=HUBER_C * s_hat)
            add_estimates("Huber", hub["theta"][sub], {"model": None, "hour": None, "week": None})
            segs_c = [Segment(y_full, x_full, local, i0, i1, noise[name][1], s_ch, r_ch, cap=True) for name, i0, i1 in bounds]
            sep_c = [fit_segment(g) for g in segs_c]
            pooled_c = Pooled(segs_c, [f["sigma2"] for f in sep_c])
            cf = fit_pooled(pooled_c, pooled_c.start_from([f["theta"] for f in sep_c]))
            Vc, _ = sandwich(cf["J"], cf["e"], week_of(pooled_c.hours) - week_of(pooled_c.hours).min())
            add_estimates("capped", cf["theta"][sub], {"model": None, "hour": None, "week": Vc[sub, sub]})
            # the curtailment check: only the prediction errors of hours with a day-ahead price above zero are fitted
            # (wind farms curtail at prices at or below zero, the one way the spread could move the wind error:
            # Choosing the model, section 3)
            da = hours[DA_PRICE].to_numpy(float)
            above = da[pooled.hours] > 0
            pos_fit = fit_pooled(Pooled(segs, sigmas, mask=above), pf["theta"])
            wk_pos = week_of(pooled.hours[above])
            Vp, _ = sandwich(pos_fit["J"], pos_fit["e"], wk_pos - wk_pos.min())
            add_estimates("price above zero", pos_fit["theta"][sub], {"model": None, "hour": None, "week": Vp[sub, sub]})
            e_pos = np.full(len(hours), np.nan)
            e_pos[pooled.hours] = pooled.residuals_all(pos_fit["theta"])
            a_pos = alpha_full.copy()
            e_pos[da <= 0] = np.nan
            a_pos[da <= 0] = np.nan
            ccf_pos = {k: robust_se(a_pos, e_pos, k) for k in neg}
            n_pos = int(np.sum(np.isfinite(a_pos) & np.isfinite(e_pos)))
            q_neg_pos = n_pos * sum(v ** 2 for v, _ in ccf_pos.values())
            qr_neg_pos = sum((v / se) ** 2 for v, se in ccf_pos.values())
            rows["checks"].append({"zone": zone, "spread": col, "segment": "pooled, price above zero", "hours": n_pos,
                                   "band": 2 / np.sqrt(n_pos), "qx_neg": q_neg_pos, "qx_neg_df": CHECK_LAGS,
                                   "qx_neg_p": float(chi2.sf(q_neg_pos, CHECK_LAGS)), "qx_neg_robust": qr_neg_pos,
                                   "qx_neg_robust_p": float(chi2.sf(qr_neg_pos, CHECK_LAGS)),
                                   "r_minus1": ccf_pos[-1][0], "se_minus1": ccf_pos[-1][1]})
            hh = response(hub["theta"][sub][:kw], hub["theta"][sub][kw:])
            hc = response(cf["theta"][sub][:kw], cf["theta"][sub][kw:])
            for k in range(H_SHOW + 1):
                rows["response"].append({"zone": zone, "spread": col, "model": "Huber", "k": k, "h": hh[k] * PER, "se": None})
                rows["response"].append({"zone": zone, "spread": col, "model": "capped", "k": k, "h": hc[k] * PER, "se": None})

            rows["effects"].append({
                "zone": zone, "spread": col, "r": r_ch, "s": s_ch, "hours": N, "filter": f_name,
                "noise": "; ".join(f"{nm}: {noise[nm][0]}" for nm, _, _ in bounds),
                "H1": H1 * PER, "H1_se": H1_se * PER,
                "S_without": S1, "S_with": S2, "n_without": n1, "n_with": n2, "delta": (S1 - S2) / S2,
                "F": F, "F_df1": n2 - n1, "F_df2": N - n2, "F_p": float(f_dist.sf(F, n2 - n1, N - n2)),
                "F_crit": float(f_dist.ppf(0.95, n2 - n1, N - n2)),
                "W": W, "W_df": kw, "W_p": float(chi2.sf(W, kw)), "W_p_boot": p_boot, "weeks": A.shape[0],
                "seg_F": F_seg, "seg_F_df1": df1, "seg_F_df2": N - n_sep, "seg_F_p": float(f_dist.sf(F_seg, df1, N - n_sep)),
                "seg_W": W_seg, "seg_W_df": len(dvec), "seg_W_p": float(chi2.sf(W_seg, len(dvec))),
                "huber_scale": s_hat})

            # -----------------------------------------------------------
            # 10. CROSS-VALIDATION: estimate without one group of weeks, predict it one hour ahead (Madsen 6.6.1)
            # -----------------------------------------------------------
            fold = week_of(pooled.hours) % FOLDS
            sig = np.concatenate([np.full(len(g.hours), np.sqrt(s2)) for g, s2 in zip(segs, sigmas)])
            cv = {key: [] for key in ("in_with", "in_without", "out_with", "out_without")}
            for k in range(FOLDS):
                for label, model, full in (("with", pooled, pf), ("without", pooled0, pf0)):
                    trained = Pooled(model.segs, sigmas, mask=fold != k)
                    tf = fit_pooled(trained, full["theta"])
                    err = model.residuals_all(tf["theta"]) * sig   # back to EUR/MWh
                    cv[f"in_{label}"].append(err[fold != k])
                    cv[f"out_{label}"].append(err[fold == k])
            mse = {key: float(np.mean(np.concatenate(v) ** 2)) for key, v in cv.items()}
            mae = {key: float(np.mean(np.abs(np.concatenate(v)))) for key, v in cv.items()}
            rows["crossval"].append({"zone": zone, "spread": col, "folds": FOLDS,
                                     **{f"mse_{k}": v for k, v in mse.items()}, **{f"mae_{k}": v for k, v in mae.items()},
                                     "fall_in": 1 - mse["in_with"] / mse["in_without"],
                                     "fall_out": 1 - mse["out_with"] / mse["out_without"],
                                     "fall_out_mae": 1 - mae["out_with"] / mae["out_without"]})
            print(f"  {zone} {col}: omega = {np.round(th[:kw] * PER, 2)} per 100 MW (week se "
                  f"{np.round(np.sqrt(np.diag(V_week[sub, sub]))[:kw] * PER, 2)}), H(1) = {H1 * PER:.2f}, "
                  f"F = {F:.1f}, W p_boot = {p_boot:.4f}, segments p = {chi2.sf(W_seg, len(dvec)):.3f}, "
                  f"CV fall out {rows['crossval'][-1]['fall_out']:.2%}")

    # -------------------------------------------------------------------
    # 11. SAVING
    # -------------------------------------------------------------------
    out = plot_dir / "transfer_function"
    out.mkdir(parents=True, exist_ok=True)
    for key, table in rows.items():
        pd.DataFrame(table).to_csv(out / f"{key}.csv", index=False)
    print(f"  transfer_function: wrote {len(rows)} tables to {out}")
