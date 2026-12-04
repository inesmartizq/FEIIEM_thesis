"""
build.py — the dashboard for the supervisors (the "web" step of main.py): a
folder of static files, web/<name>/, opened in a browser (index.html) and
shared as a zip. Nothing is uploaded anywhere. It reads the dataframe and the
outputs of the other steps and recomputes nothing, so it rebuilds in seconds:

    python main.py baseline_2025 --only web

FILES (web/<name>/)
    index.html, assets/   the page, its style (style.css), its logic (app.js)
                          and the chart library (plotly.min.js, from the
                          plotly Python package, so the page works offline)
    data/site.js          everything but the hourly values: sections, pipeline,
                          variables with their metadata and statistics
    data/series/<col>.js  the hourly values of one variable, loaded when it is
                          opened
The data are .js files (window.SITE = ...), not .json: a browser opening a
local file may refuse to read a .json file next to it, but runs a script.

SECTIONS, in three parts
  1 Hypothesis         step 1: the forecast errors (forecast_errors step): their size,
                       sign and repetition, hour by hour and summarised; step 2: what
                       the forecast errors do to the price spreads: an error and a spread
                       on one time axis, large errors by sign and the spread's mean in
                       them (error_spreads step). The shocks_and_breaks data are in
                       SITE.hypothesis, not shown
  2 VAR model
    Data overview      the model variables and their inputs, in folders by
                       theme: hourly series per zone (every value on hover),
                       source, definition, statistics (no CSV download: the
                       page may go online, and Nord Pool limits redistribution)
    Step-by-step VAR   the VAR built step by step with statsmodels (var_step_<n> steps):
                       the steps, the model, the code line by line, the model
                       tests, the results and the conclusions of each step. Each idea
                       is explained once, in the step that introduces it; the
                       stationarity tests (stationarity step) sit in step 0 (as the
                       series are) and step 2 (after the hour and month dummies)
    Testing the tests  the pause after step 0: why its tests cannot be read as they
                       are, in nine sections (assumptions, sample size, serial
                       correlation, tails, capping, the same hour, specification,
                       the reference studies, consequences). The charts and tables
                       come from the step 0 results; the other numbers are written
                       in index.html
    Choosing the model after testing the tests: is the loop open (Madsen 2008, ch. 8)
                       or closed (ch. 9)? Stationarity, pre-whitening, the loop test,
                       the sample, and the transfer-function model built next (the
                       open_loop step, SITE.loop)
    Findings so far    what each step changed, with the main numbers step by step
    First VARX         hidden until shown: the first full estimation, kept for
                       reference: the model, lag selection, residual checks (their
                       steps' CSV files), what the hypothesis expects
                       (expected_signs, from main.py), the main results, the
                       responses over time and the Granger decisions that change
                       with the lag structure; the rest folded under Details
  3 Next steps         the open questions (flags.py) and the next stage
The formulas are drawn by matplotlib's mathtext into data/math/<key>.svg, so
the page needs no maths library and no internet.
The notes in flags.py are shown as coloured numbered circles: learnings (green),
questions (blue) and limitations (yellow); hovering one shows its text.
"""

import json
import math
import shutil
from datetime import datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import matplotlib
import pandas as pd
from matplotlib.font_manager import FontProperties
from matplotlib.mathtext import math_to_image

from common import varies, zone_frame, zones
from dataframe.building import CALENDAR_PREFIX, DERIVED_FEATURES, PROJECT_ROOT, Spec, load_dataframe
from dataframe.documentation import LITERATURE, _MetadataResolver
from web.flags import LIMITATIONS, POINTS

FOLDERS = []  # writes web/<name>/, not plots/<name>/
WEB_DIR = PROJECT_ROOT / "web"
ASSETS = Path(__file__).resolve().parent / "assets"

# folders of the data overview: the first theme whose rule matches a column
THEMES = [
    ("Price spreads", lambda c: c.startswith("x_")),
    ("Prices and volumes", lambda c: c.startswith(("da_price", "id_", "b_"))),
    ("Wind", lambda c: c.startswith("c_wind")),
    ("Demand", lambda c: c.startswith("c_load")),
    ("Hydro", lambda c: c.startswith("c_reservoir")),
    ("Cross-border flows", lambda c: c.startswith("da_flow")),
    ("Calendar dummies", lambda c: c.startswith(CALENDAR_PREFIX)),
]
DECIMALS = 3  # hourly values in the data files

# the formulas of the page (matplotlib mathtext, a subset of LaTeX)
EQUATIONS = {
    "varx": r"y_t = c + \sum_{i=1}^{p} A_i\, y_{t-i} + B\, x_t + D\, d_t + u_t",
    "var": r"y_t = c + \sum_{i=1}^{p} A_i\, y_{t-i} + u_t",
    "var_exo": r"y_t = c + \sum_{i=1}^{p} A_i\, y_{t-i} + B\, x_t + u_t",
    "var_dum": r"y_t = c + \sum_{i=1}^{p} A_i\, y_{t-i} + D\, d_t + u_t",
    "var_dum_exo": r"y_t = c + \sum_{i=1}^{p} A_i\, y_{t-i} + D\, d_t + B\, x_t + u_t",
    # the step-by-step VAR: the Granger test (Wald) and the impulse responses
    "var_granger": r"H_0:\ a_{jk,1} = a_{jk,2} = \cdots = a_{jk,p} = 0",
    "var_wald": r"W = (C\hat{\beta})^{\prime}\,\left[C\,\hat{V}\,C^{\prime}\right]^{-1}(C\hat{\beta})\ \sim\ \chi^2(p)"
                r"\ \ \mathrm{under}\ H_0",
    "var_wald_ssr": r"W = (T - Kp - 1)\ \dfrac{SSR_r - SSR_u}{SSR_u}",
    "var_wald_ssr_exo": r"W = (T - Kp - 1 - m)\ \dfrac{SSR_r - SSR_u}{SSR_u}",
    "var_strength": r"\mathrm{strength} = \dfrac{W}{p},\qquad E[\,W\,] = p\ \ \mathrm{without\ causality}"
                    r"\ \ \Rightarrow\ \ \mathrm{strength} \approx 1",
    "var_irf": r"\Phi_0 = I,\qquad \Phi_h = \sum_{i=1}^{\min(h,\,p)} \Phi_{h-i}\, A_i,\qquad"
               r"r_{kj}(h) = \Phi_h[k,j]\;\sigma_j\ \pm\ 1.96\ \mathrm{se}",
    # testing the tests: the conditions behind the step 0 tests, and how our data are checked against them
    "tt_ols": r"\hat{\beta}_j = (X^{\prime}X)^{-1}X^{\prime}y_j,\qquad \hat{V}_j = \hat{\sigma}_j^2\,(X^{\prime}X)^{-1},"
              r"\qquad W \ \overset{a}{\sim}\ \chi^2(p)\ \ \mathrm{under}\ H_0",
    "tt_assume": r"\mathrm{(A1)}\ \ E[u_t\,u_s^{\prime}] = 0\ \ (s \neq t)\qquad"
                 r" \mathrm{(A2)}\ \ E[u_t\,u_t^{\prime} \mid y_{t-1}, y_{t-2}, \ldots] = \Sigma_u",
    "tt_regs": r"y_{j,t} = c_j + \sum_{m=1}^{K}\sum_{i=1}^{p} a_{jm,i}\, y_{m,t-i} + u_{j,t},\qquad"
               r" SSR_u = \sum_{t} \hat{u}_{j,t}^{2},\qquad SSR_r = \sum_{t} \tilde{u}_{j,t}^{2}",
    "tt_wald_delta": r"W = \dfrac{SSR_r - SSR_u}{\hat{\sigma}_j^{2}} = (T - Kp - 1)\,\Delta,\qquad"
                     r" \hat{\sigma}_j^{2} = \dfrac{SSR_u}{T - Kp - 1},\qquad \Delta = \dfrac{SSR_r - SSR_u}{SSR_u}",
    "tt_reject": r"\mathrm{reject}\ H_0\ \Leftrightarrow\ W > \chi^2_{0.95}(p)\ \Leftrightarrow\ "
                 r"\Delta > \dfrac{\chi^2_{0.95}(p)}{T - Kp - 1} = \dfrac{37.65}{8\,659} = 0.43\%",
    "tt_portmanteau": r"Q_h = T\sum_{i=1}^{h}\mathrm{tr}\left(\hat{C}_i^{\prime}\,\hat{C}_0^{-1}\,\hat{C}_i\,\hat{C}_0^{-1}\right)"
                      r"\ \overset{a}{\sim}\ \chi^2\left(K^2(h - p)\right),\qquad"
                      r" \hat{C}_i = \dfrac{1}{T}\sum_{t=i+1}^{T}\hat{u}_t\,\hat{u}_{t-i}^{\prime}",
    "tt_white_h0": r"H_0:\ C_1 = C_2 = \cdots = C_h = 0,\qquad C_i = E[\,u_t\,u_{t-i}^{\prime}\,]",
    "tt_white_reject": r"\mathrm{reject}\ H_0\ \Leftrightarrow\ Q_h > \chi^2_{0.95}\left(K^2(h - p)\right)"
                       r" = \chi^2_{0.95}(9 \times 24) = \chi^2_{0.95}(216) = 251.3",
    "tt_sandwich":r"\mathrm{Var}(\hat{\beta}_j \mid X) = (X^{\prime}X)^{-1}\left[\sum_{t=1}^{T}\sum_{s=1}^{T} x_t\,x_s^{\prime}\,"
                   r"E[u_{j,t}\,u_{j,s} \mid X]\right](X^{\prime}X)^{-1}",
    "tt_bartlett": r"\mathrm{Var}(\hat{b}) \approx \dfrac{\sigma_u^2}{T\,\sigma_x^2}\left[1 + 2\sum_{k=1}^{\infty}"
                   r"\rho_x(k)\,\rho_u(k)\right]",
    "tt_w_factor": r"W = \dfrac{\hat{b}^{2}}{\hat{V}(\hat{b})},\qquad \mathrm{Var}(\hat{b}) \approx f\,\hat{V}(\hat{b}),"
                   r"\qquad f = 1 + 2\sum_{k=1}^{\infty}\rho_x(k)\,\rho_u(k)\qquad \Rightarrow\qquad"
                   r" W_{\mathrm{correct}} \approx \dfrac{W}{f}",
    "tt_tails": r"\kappa = \dfrac{\frac{1}{T}\sum_t (x_t - \bar{x})^4}{\left(\frac{1}{T}\sum_t (x_t - \bar{x})^2\right)^2} - 3,"
                r"\qquad s_{1\%} = \dfrac{\sum_{t\,\in\,\mathrm{top}\ 1\%} (x_t - \bar{x})^2}{\sum_{t=1}^{T} (x_t - \bar{x})^2}",
    "tt_cap": r"\tilde{x}_t = \min\{\,\max\{x_t,\ q_{0.01}\},\ q_{0.99}\,\}",
    "tt_fwl": r"\hat{a}_{31,i} = \dfrac{\sum_t y^{\perp}_{3,t}\ y^{\perp}_{1,t-i}}{\sum_t (y^{\perp}_{1,t-i})^2},\qquad"
              r" \Delta = \dfrac{SSR_r - SSR_u}{SSR_u}",
    "tt_contemp": r"\hat{\rho}_{13} = \dfrac{\hat{\Sigma}_u[1,3]}{\sqrt{\hat{\Sigma}_u[1,1]\ \hat{\Sigma}_u[3,3]}},"
                  r"\qquad \Phi_0 = I_K",
    "tt_ic": r"\mathrm{AIC}(p) = \ln\left|\hat{\Sigma}_u(p)\right| + \dfrac{2\,pK^2}{T},\qquad"
             r" \mathrm{BIC}(p) = \ln\left|\hat{\Sigma}_u(p)\right| + \dfrac{\ln T\ \, pK^2}{T}",
    "tt_zero": r"x_t = (1 - D_t)\,y_t,\quad P(D_t = 1) = \pi,\quad E[y_t] = 0\ \ \Rightarrow\ \ "
               r"\dfrac{E[x_t^4]}{E[x_t^2]^2} = \dfrac{1}{1 - \pi}\;\dfrac{E[y_t^4]}{E[y_t^2]^2}",
    "tt_chol": r"\Theta_0 = P,\quad P\,P^{\prime} = \Sigma_u,\quad P\ \mathrm{lower\ triangular}\ \ \Rightarrow\ \ "
               r"\Theta_0[1,k] = 0\ \ (k > 1)",
    "tt_cumsum": r"c_t = c_{t-1} + \Delta c_t\ \ \Rightarrow\ \ \dfrac{\partial c_{t+h}}{\partial \varepsilon_t}"
                 r" = \sum_{i=0}^{h} \dfrac{\partial\,\Delta c_{t+i}}{\partial \varepsilon_t}",
    "tt_boot": r"y^{*}_{t} = x_t^{\prime}\hat{\beta} + \eta_{k(t)}\,\hat{u}_t,\quad \eta_k = \pm 1,\quad"
               r" \hat{\beta}^{*} = (X^{\prime}X)^{-1}X^{\prime}y^{*},\quad f = (\mathrm{se}^{*}\,/\,\mathrm{se})^{2}",
    # choosing the model (open_loop step): Madsen (2008), ch. 5, 6, 8, 9
    "cl_closed": r"Y_t = h_1(B)\,X_t + N_{1,t},\qquad X_t = h_2(B)\,Y_t + N_{2,t}",
    "cl_open": r"Y_t = \sum_{k=0}^{\infty} h_k\,X_{t-k} + N_t = h(B)\,X_t + N_t,\qquad"
               r" N_t\ \mathrm{uncorrelated\ with\ every}\ X_s",
    "cl_causal": r"\mathrm{open\ loop:}\quad h_2(B) = 0,\qquad h_k = 0\ \ \mathrm{for}\ k < 0",
    "cl_calendar": r"Y_t = \mu + \mu_{\mathrm{hour}(t)} + \mu_{\mathrm{month}(t)} + W_t",
    "cl_acfdecay": r"\rho(k) = A_1\,\lambda_1^{k} + \cdots + A_p\,\lambda_p^{k},\qquad"
                   r" |\lambda_1|, \ldots, |\lambda_p| < 1\ \ (\mathrm{stationary})",
    "cl_rawccf": r"\gamma_{XY}(-k) = \sum_{j=0}^{\infty} h_j\,\gamma_{XX}(k + j)\ \neq\ 0"
                 r"\qquad (k > 0,\ \mathrm{an\ autocorrelated\ input})",
    "cl_bartlett": r"\mathrm{Var}[\hat{\rho}_{XY}(k)] \approx \dfrac{1}{N}\left[1 + 2\sum_{h=1}^{\infty}"
                   r"\rho_{XX}(h)\,\rho_{YY}(h)\right]",
    "cl_ccf_avg": r"\hat{\rho}_{XY}(k) \approx \dfrac{1}{N}\sum_{t=1}^{N} x_t\,y_{t+k}",
    "cl_prod_cov": r"\mathrm{Cov}[x_t\,y_{t+k},\ x_{t+h}\,y_{t+h+k}] = \mathrm{E}[x_t\,x_{t+h}]"
                   r"\ \mathrm{E}[y_{t+k}\,y_{t+h+k}] = \rho_{XX}(h)\,\rho_{YY}(h)",
    "cl_var_sum": r"\mathrm{Var}[\hat{\rho}_{XY}(k)] \approx \dfrac{1}{N}\sum_{h=-\infty}^{\infty}\rho_{XX}(h)\,"
                  r"\rho_{YY}(h) = \dfrac{1}{N}\left[1 + 2\sum_{h=1}^{\infty}\rho_{XX}(h)\,\rho_{YY}(h)\right]",
    "cl_ar1": r"X,\ Y\ \mathrm{AR(1)\ with}\ \phi,\ \psi:\qquad 1 + 2\sum_{h=1}^{\infty}(\phi\psi)^h"
              r" = \dfrac{1 + \phi\psi}{1 - \phi\psi}",
    "cl_prewhiten": r"\pi(B)\,X_t = \alpha_t,\qquad \beta_t = \pi(B)\,Y_t = h(B)\,\alpha_t + \pi(B)\,N_t",
    "cl_hk": r"\rho_{\alpha\beta}(k) = h_k\,\dfrac{\sigma_\alpha}{\sigma_\beta}\qquad \Rightarrow\qquad"
             r" \mathrm{open\ loop:}\ \ \rho_{\alpha\beta}(k) = 0\ \ \mathrm{for}\ k < 0",
    "cl_q": r"Q_{-} = N\sum_{k=1}^{48}\hat{\rho}_{\alpha\beta}(-k)^2\ \ \overset{a}{\sim}\ \ \chi^2(48)"
            r"\quad \mathrm{in\ an\ open\ loop}",
    "cl_tf": r"Y_t = \dfrac{\omega(B)}{\delta(B)}\,B^b X_t + \dfrac{\theta(B)}{\varphi(B)}\,\varepsilon_t",
    "cl_polys": r"\omega(B) = \omega_0 + \omega_1 B + \cdots + \omega_s B^s,\qquad"
                r" \delta(B) = 1 + \delta_1 B + \cdots + \delta_r B^r,\qquad B\,X_t = X_{t-1}",
    "cl_impulse": r"h(B) = \dfrac{\omega(B)}{\delta(B)}\,B^b = h_0 + h_1 B + h_2 B^2 + \cdots,\qquad"
                  r" H(1) = \sum_{k=0}^{\infty} h_k = \dfrac{\omega(1)}{\delta(1)}",
    "cl_ftest": r"F = \dfrac{(S_1 - S_2)\,/\,(n_2 - n_1)}{S_2\,/\,(N - n_2)}\ \ \overset{a}{\sim}\ \ F(n_2 - n_1,\ N - n_2)",
    # the new model: the F-test written out, and the extreme hours
    "nm_f_h0": r"H_0:\ \omega_0 = \omega_1 = \omega_2 = 0\qquad (b = 0,\ r = 0,\ s = 2)",
    "nm_f_delta": r"F = \dfrac{N - n_2}{n_2 - n_1}\,\Delta,\qquad \Delta = \dfrac{S_1 - S_2}{S_2}",
    "nm_f_reject": r"\mathrm{reject}\ H_0\ \Leftrightarrow\ F > F_{0.95}(3,\ N - n_2) = 2.61\ \Leftrightarrow\ "
                   r"\Delta > \dfrac{2.61 \times 3}{8\,650} \approx 0.09\%",
    "nm_sandwich": r"\mathrm{Var}(\hat{\beta}) = (Z^{\prime}Z)^{-1}\,[\,\sum_{g} s_g\,s_g^{\prime}\,]\,(Z^{\prime}Z)^{-1},"
                   r"\qquad s_g = \sum_{t\,\in\,g} z_t\,\hat{\varepsilon}_t",
    "nm_huber": r"\min\ \sum_t w_t\,\varepsilon_t^{2},\qquad w_t = \min\{\,1,\ c\,\hat{s}\,/\,|\varepsilon_t|\,\},"
                r"\qquad c = 1.345",
    # the new model (tf_step_1 .. tf_step_6): the transfer function estimated step by step, the simplest version
    "tf_goal": r"Y_t = c + h_0\,X_t + h_1\,X_{t-1} + h_2\,X_{t-2} + \cdots + N_t",
    "tf_filter": r"\pi(B)\,X_t = X_t - c - \sum_{l} a_l\,X_{t-l} = \alpha_t\qquad"
                 r"(l = 1, \ldots, p;\ \ 24d, \ldots, 24d + p;\ \ 168, \ldots, 168 + p)",
    "tf_hk": r"\beta_t = \pi(B)\,Y_t,\qquad \hat{h}_k = r_{\alpha\beta}(k)\,\dfrac{s_\beta}{s_\alpha},\qquad"
             r"\mathrm{significant\ if}\ \ |r_{\alpha\beta}(k)| > \dfrac{2}{\sqrt{N}}",
    "tf_prelim": r"Y_t = c + \sum_{k=b}^{b+s} w_k\,X_{t-k} + N_t,\qquad \varphi(B)\,N_t = N_t - \sum_l \varphi_l\,N_{t-l}"
                 r" = \varepsilon_t",
    "tf_model": r"Y_t = c + \dfrac{\omega_0 + \omega_1 B + \cdots + \omega_s B^s}{1 + \delta_1 B}\,X_{t-b} + N_t,\qquad"
                r"\varphi(B)\,N_t = \varepsilon_t",
    "tf_pem": r"\varepsilon_t(\theta) = \varphi(B)\left[Y_t - c - \dfrac{\omega(B)}{\delta(B)}\,X_{t-b}\right],\qquad"
              r"\hat{\theta} = \mathrm{arg\,min}_{\theta}\ \sum_t \varepsilon_t(\theta)^2",
    "tf_lb": r"Q = N(N + 2)\sum_{k=1}^{m}\dfrac{r_{\varepsilon\varepsilon}(k)^2}{N - k}\ \ \overset{a}{\sim}\ \ "
             r"\chi^2(m - n_\varphi)",
    "tf_qx": r"Q_{+} = N\sum_{k=0}^{24} r_{\alpha\varepsilon}(k)^2\ \overset{a}{\sim}\ \chi^2(25 - n_\omega - r),\qquad"
             r"Q_{-} = N\sum_{k=1}^{24} r_{\alpha\varepsilon}(-k)^2\ \overset{a}{\sim}\ \chi^2(24)",
    "tf_fall": r"F = \dfrac{(S_0 - S_1)\,/\,q}{S_1\,/\,(N - n)}\ \overset{a}{\sim}\ F(q,\ N - n),\qquad"
               r"\mathrm{fall} = 1 - \dfrac{\hat{\sigma}^2_1}{\hat{\sigma}^2_0}",
    # the new model, step 4: one more response coefficient one day after the wind error
    "tf_day": r"\omega(B) = \omega_0 + \omega_1 B + \cdots + \omega_s B^s + \omega_{24}\,B^{24}",
    # choosing the model, section 10: the proposed threshold for a relevant effect, on Cohen's f^2
    "nm_relevance": r"f^2 = \dfrac{S_0 - S_1}{S_1} = \dfrac{\mathrm{fall}}{1 - \mathrm{fall}},\qquad"
                    r"F = f^2\,\dfrac{N - n}{q},\qquad \mathrm{relevant\ if}\ f^2 \geq 0.02",
    # the variability of the spreads (Part 5): the size of the prediction errors against the wind error by its sign
    # (step 21), and the swing of the imbalance price within the hour (step 22)
    "vol_size": r"|\hat{\varepsilon}_t| = \gamma_0 + \mu_{\mathrm{hour}(t)} + \mu_{\mathrm{month}(t)}"
                r" + \gamma^{+} X^{+}_t + \gamma^{-} X^{-}_t + v_t,\qquad X^{+}_t = \max(X_t, 0),\quad"
                r" X^{-}_t = \max(-X_t, 0)",
    "vol_swing": r"\mathrm{swing}_t = \sqrt{\frac{1}{4} \sum_{q=1}^{4} \left(P^{\mathrm{BAL}}_{t,q}"
                 r" - \bar{P}^{\mathrm{BAL}}_t\right)^2}",
    # the multiple-input model (step 17 on): one response per input, all estimated together (Madsen 2008, 8.5)
    "mtf_model": r"Y_t = c + \sum_{j} \dfrac{\omega_j(B)}{\delta_j(B)}\,X^{j}_{t-b_j}"
                 r" + \sum_{j} \sum_{k \geq 1} \omega^{j}_{-k}\,X^{j}_{t+k} + N_t,\qquad \phi(B)\,N_t = \varepsilon_t",
    "mtf_ftest": r"F_j = \dfrac{(S_{-j} - S)\,/\,q_j}{S\,/\,(N - n)},\qquad \mathrm{fall}_j = 1 - \dfrac{S}{S_{-j}},"
                 r"\qquad f^2_j = \dfrac{S_{-j}}{S} - 1",
    # the new model, step 15 (16 on the page): the fall on hours not used for estimation, group g of days left out
    "tf_holdout": r"\mathrm{MSE}_{j} = \dfrac{1}{N_g} \sum_{t\,\in\,g} \hat{\varepsilon}^{\,2}_{j,t}\ \ (\mathrm{fitted\ without}\ g),"
                  r"\qquad \mathrm{fall}_{\mathrm{out}} = 1 - \dfrac{\mathrm{MSE}_1}{\mathrm{MSE}_0}",
    # the new model, step 10 (11 on the page): the response may start one hour before the wind error (the lead)
    "tf_lead": r"Y_t = c + \dfrac{\omega(B)}{\delta(B)}\,X_{t-b} + \omega_{-1}\,X_{t+1} + N_t",
    # the new model, step 7: the wind error split by Energinet's 1-hour-ahead forecast, and the model with two inputs
    "tf_split": r"X_t = R_t + S_t,\quad R_t = F^{\mathrm{DA}}_t - F^{\mathrm{1h}}_t,\quad S_t = F^{\mathrm{1h}}_t - A_t,"
                r"\qquad Y_t = c + \dfrac{\omega_R(B)}{\delta_R(B)}\,R_{t-b} + \dfrac{\omega_S(B)}{\delta_S(B)}\,S_{t-b}"
                r" + N_t",
    # the new model, step 6: the response with the links of the failed open-loop tests added
    "tf_links": r"u_t = \dfrac{\omega(B)}{\delta(B)}\,X_{t-b} + \gamma_{-1}\,X_{t+1} + \gamma_{6}\,X_{t-6}"
                r" + \gamma_{24}\,X_{t-24}",
    # the new model, step 5: the bracket of Theorem 9.6 for the standard error of a response coefficient
    "tf_se_bracket": r"\hat{\theta}_j - \theta_j \approx -\dfrac{\sum_t g_t\,\varepsilon_t}{\sum_t g_t^2},\qquad"
                     r"\mathrm{bracket}_j = 1 + 2\sum_{h=1}^{200} r_{gg}(h)\,r_{\varepsilon\varepsilon}(h),\qquad"
                     r"\mathrm{se}_j^{\mathrm{memory}} = \mathrm{se}_j\,\sqrt{\mathrm{bracket}_j}",
    "cl_segment": r"Y_t = \mu_g(t) + \sum_{k=0}^{s}\omega_{g,k}\,X_{t-k} + N_t,\qquad \varphi_g(B)\,N_t = \varepsilon_t,"
                  r"\quad \mathrm{Var}(\varepsilon_t) = \sigma_g^2,\qquad t\ \mathrm{in\ segment}\ g",
    "cl_wls": r"\tilde{Y}_t = \dfrac{\hat{\varphi}_g(B)\,Y_t}{\hat{\sigma}_g},\qquad"
              r" \tilde{X}_{t-k} = \dfrac{\hat{\varphi}_g(B)\,X_{t-k}}{\hat{\sigma}_g}\qquad (t\ \mathrm{in\ segment}\ g)",
    "cl_h0seg": r"H_0:\ \omega_{A,k} = \omega_{B,k} = \omega_{C,k}\qquad \mathrm{for}\ k = 0, 1, \ldots, s",
    "cl_fseg": r"F = \dfrac{(S_{\mathrm{shared}} - S_{\mathrm{separate}})\,/\,((G - 1)(s + 1))}"
               r"{S_{\mathrm{separate}}\,/\,(N - n_{\mathrm{separate}})}\ \ \overset{a}{\sim}\ \ F((G - 1)(s + 1),\ N - n_{\mathrm{separate}})",
    "cl_aicbic": r"\mathrm{AIC} = N\log\hat{\sigma}^2 + 2\,n,\qquad \mathrm{BIC} = N\log\hat{\sigma}^2 + n\,\log N",
    "cl_miso": r"Y_t = \sum_{i=1}^{m}\dfrac{\omega_i(B)}{\delta_i(B)}\,B^{b_i}X_{i,t}"
               r" + \dfrac{\theta(B)}{\varphi(B)}\,\varepsilon_t",
    "cl_filter": r"X_t = \sum_{j=1}^{p} a_j\,X_{t-j} + \sum_{d=1}^{D}\sum_{j=0}^{p} a_{24d+j}\,X_{t-24d-j}"
                 r" + \sum_{j=0}^{p} a_{168+j}\,X_{t-168-j} + \alpha_t",
    "adf": r"\Delta y_t = \alpha + \gamma\, y_{t-1} + \sum_{j=1}^{k} \delta_j\, \Delta y_{t-j} + \varepsilon_t"
           r"\qquad H_0:\ \gamma = 0\ \ \mathrm{(unit\ root)}",
    "kpss": r"\eta = \dfrac{1}{T^2\,\hat{\sigma}^2_{LR}} \sum_{t=1}^{T} S_t^2,\quad S_t = \sum_{s=1}^{t} \hat{e}_s"
            r"\qquad H_0:\ \mathrm{stationary}",
    "lrv": r"\hat{\sigma}^2_{LR}(\ell) = \hat{\gamma}_0 + 2\sum_{j=1}^{\ell}\left(1 - \dfrac{j}{\ell + 1}\right)\hat{\gamma}_j,"
           r"\qquad \hat{\gamma}_j = \dfrac{1}{T}\sum_{t=j+1}^{T}\hat{e}_t\,\hat{e}_{t-j}",
    "decision": r"\mathrm{ADF\ rejects:}\ p_{\mathrm{ADF}} < \alpha,\qquad \mathrm{KPSS\ rejects:}\ p_{\mathrm{KPSS}} < \alpha",
    "dummies": r"y_t = \beta_0 + \sum_{h} \beta_h\, d^{hour}_{h,t} + \sum_{m} \beta_m\, d^{month}_{m,t} + e_t",
    "ic": r"\mathrm{IC}(p) = \ln\,|\hat{\Sigma}_u(p)| + \dfrac{c_T}{T}\, p K^2",
    "penalty": r"c_T = 2\ \ \mathrm{(AIC)},\qquad 2 \ln \ln T\ \ \mathrm{(HQ)},\qquad \ln T\ \ \mathrm{(BIC)}",
    "lm": r"\hat{u}_t = \Pi\, z_t + D_1 \hat{u}_{t-1} + \cdots + D_h \hat{u}_{t-h} + v_t"
          r"\qquad H_0:\ D_1 = \cdots = D_h = 0",
    "lm_robust": r"\mathrm{LM} = \left(\sum_t g_t\right)^{\prime}\left(\sum_t g_t\, g_t^{\prime}\right)^{-1}"
                 r"\left(\sum_t g_t\right),\qquad g_t = \hat{u}_t \otimes q_t",
    "lm_standard": r"\mathrm{LM}_{\mathrm{standard}} = T\,\left(K - \mathrm{tr}\left(\hat{\Sigma}_u^{-1}\,"
                   r"\hat{\Sigma}_v\right)\right)",
    "lm_limit": r"\chi^2_n = Z_1^2 + \cdots + Z_n^2,\quad Z_i \sim N(0, 1);\qquad"
                r" \mathrm{P}\left(\chi^2_{hK^2} > c\right) = 0.05;\qquad p = \mathrm{P}\left(\chi^2_{hK^2} \geq \mathrm{LM}\right)",
    "stability": r"\mathrm{det}(I_K - A_1 z - \cdots - A_p z^p) = 0\quad \mathrm{only\ for}\quad |z| > 1",
    "ramp": r"e_t - e_{t-1} = \Delta F_t - r_t,\qquad e_t = F_t - W_t,\quad r_t = W_t - W_{t-1}",
    "granger": r"y_{b,t} = c_b + \sum_{i=1}^{p}\sum_{k=1}^{K} a_{bk,i}\, y_{k,t-i} + \beta_b^{\prime} x_t"
               r" + \delta_b^{\prime} d_t + u_{b,t}\qquad H_0:\ a_{ba,1} = \cdots = a_{ba,p} = 0",
    "wald": r"W = (R\hat{\theta}_b)^{\prime}\,[R\hat{V}R^{\prime}]^{-1}\,(R\hat{\theta}_b),\qquad"
            r" \hat{V} = (X^{\prime}X)^{-1}\left(\sum_t x_t x_t^{\prime}\,\hat{u}_{b,t}^2\right)(X^{\prime}X)^{-1}",
    "bootstrap": r"y^{*}_{b,t} = x_{0,t}^{\prime}\hat{\theta}_0 + \eta_{k(t)}\,\hat{u}_{0,t},\quad \eta_k = \pm 1,"
                 r"\qquad p = \dfrac{1 + \#\{W^{*} \geq W\}}{B + 1}",
    "ma": r"y_t = \mu_t + \sum_{h=0}^{\infty} \Phi_h\, u_{t-h},\qquad \Phi_0 = I_K,\quad"
          r" \Phi_h = \sum_{i=1}^{\mathrm{min}(h,p)} \Phi_{h-i} A_i",
    "cholesky": r"\Sigma_u = P P^{\prime},\qquad \varepsilon_t = P^{-1} u_t,\qquad \Theta_h = \Phi_h P",
    "error": r"e_t = F_t - A_t\qquad F_t:\ \mathrm{day\ ahead\ forecast},\quad A_t:\ \mathrm{actual}",
    "spreads": r"S^{\mathrm{DA}-\mathrm{ID}}_t = P^{\mathrm{DA}}_t - P^{\mathrm{ID}}_t,\qquad"
               r" S^{\mathrm{ID}-\mathrm{BAL}}_t = P^{\mathrm{ID}}_t - P^{\mathrm{BAL}}_t,\qquad"
               r" S^{\mathrm{DA}-\mathrm{BAL}}_t = P^{\mathrm{DA}}_t - P^{\mathrm{BAL}}_t",
    "large_sign": r"\mathrm{large\ error:}\ |e_t| > Q_q(|e|)\qquad e_t > 0:\ \mathrm{over},\quad e_t < 0:\ \mathrm{under}",
    "around": r"\bar{s}_h = \dfrac{1}{n}\sum_{j=1}^{n} s_{t_j+h}\qquad"
              r" t_j:\ \mathrm{the\ first\ hour\ of\ run}\ j",
    "lag_corr": r"r_k = \mathrm{corr}\,(e_t,\ s_{t+k})",
    "tenths": r"\bar{s}_{g,k} = \mathrm{mean}\,\{\,s_{t+k}:\ e_t\ \mathrm{in\ decile}\ g\,\}",
    "normalised": r"\dfrac{e_t}{\bar{A}}\times 100\ \%,\qquad \bar{A} = \dfrac{1}{T}\sum_{t=1}^{T} A_t"
                  r"\ =\ \dfrac{\mathrm{total\ over\ the\ year}}{\mathrm{hours\ of\ the\ year}}",
    "robust_z": r"z_t =\dfrac{e_t - \mathrm{median}_r(e)}{1.4826\;\mathrm{MAD}_r(e)},\qquad"
                r" \mathrm{MAD}_r(e) = \mathrm{median}_r\,|e_t - \mathrm{median}_r(e)|,\qquad \mathrm{shock:}\ |z_t| > c",
    "cusum": r"\mathrm{CUSUM} = \max_k\ \dfrac{\left|\sum_{t=1}^{k}(x_t - \bar{x})\right|}{\sqrt{n\,\hat{\sigma}^2_{LR}}}",
    "event": r"D_h = \dfrac{1}{n}\sum_{k=1}^{n}\left(s_{t_k+h} - \bar{s}_{\mathrm{hour}(t_k+h)}\right)"
             r" \;\pm\; 1.96\,\dfrac{\mathrm{sd}_h}{\sqrt{n}}",
}
# the CSV files of the test steps, under plots/<name>/
TEST_FILES = {
    "levels": "stationarity_tests/levels.csv", "after": "stationarity_tests/after_dummies.csv",
    "robustness": "stationarity_tests/robustness.csv",
    "robustness_after": "stationarity_tests/robustness_after_dummies.csv", "criteria": "lag_selection/criteria.csv",
    "orders": "lag_selection/lag_orders.csv", "checks": "residual_checks/checks.csv",
    "variance": "residual_checks/variance.csv", "weekly": "residual_checks/weekly.csv",
    "quarters": "residual_checks/weekly_quarters.csv", "acf": "residual_checks/autocorrelation.csv",
}
# the CSV files of the varx step, under plots/<name>/
RESULT_FILES = {
    "models": "varx/models.csv", "equations": "varx/equations.csv", "correlations": "varx/correlations.csv",
    "granger": "varx/granger.csv", "structures": "varx/robustness_structures.csv",
    "irf_robustness": "varx/irf_robustness.csv", "irf": "varx/impulse_responses.csv",
}
# the CSV files of the step-by-step VAR, under plots/<name>/: one folder per step (var_step_0, var_step_1, ...),
# read together into one table per kind, with the step's name from its folder (var_step_0 -> "Step 0"). The page
# counts from 1 and shows "Step 0" as "Step 1" (app.js, stepLabel); the steps of the new model likewise as step + 1
VAR_FILES = {"steps": "var_step_*/variables.csv", "orders": "var_step_*/orders.csv",
             "checks": "var_step_*/checks.csv", "granger": "var_step_*/granger.csv", "responses": "var_step_*/irf.csv",
             "sensitivity": "var_step_*/sensitivity.csv", "sensitivity_granger": "var_step_*/sensitivity_granger.csv",
             "sensitivity_irf": "var_step_*/sensitivity_irf.csv", "controls": "var_step_*/controls.csv",
             "dummies": "var_step_*/dummies.csv"}
# the CSV files of the forecast_errors step, under plots/<name>/
ERROR_FILES = {
    "summary": "forecast_errors/summary.csv", "hour_month": "forecast_errors/hour_month.csv",
    "runs": "forecast_errors/runs.csv", "large": "forecast_errors/large_by_month.csv",
}
# the CSV files of the error_spreads step, under plots/<name>/
SPREAD_FILES = {"means": "error_spreads/spreads.csv", "around": "error_spreads/around.csv",
                "correlation": "error_spreads/correlation.csv", "tenths": "error_spreads/tenths.csv"}
# the CSV files of the shocks_and_breaks step, under plots/<name>/
HYPOTHESIS_FILES = {
    "hypothesis": "shocks_and_breaks/hypothesis.csv", "shocks": "shocks_and_breaks/shocks.csv",
    "regimes": "shocks_and_breaks/regimes.csv", "events": "shocks_and_breaks/event_study.csv",
    "effects": "shocks_and_breaks/effects.csv", "breaks": "shocks_and_breaks/breaks.csv",
    "segments": "shocks_and_breaks/segments.csv",
}
# the CSV files of the open_loop step (choosing the model), under plots/<name>/
LOOP_FILES = {"calendar": "open_loop/calendar.csv", "autocorrelation": "open_loop/autocorrelation.csv",
              "filters": "open_loop/filters.csv", "crosscorrelation": "open_loop/crosscorrelation.csv",
              "loop": "open_loop/loop.csv", "same_hour": "open_loop/same_hour.csv", "weekly": "open_loop/weekly.csv",
              "options": "open_loop/options.csv", "market_events": "open_loop/events.csv",
              "segments": "open_loop/segments.csv", "segment_tests": "open_loop/segment_tests.csv"}
# the CSV files of the tf_step_<n> steps (the new model, estimated step by step), under plots/<name>/
TF_FILES = {"means": "tf_step_1/calendar.csv", "spread_means": "tf_step_2/calendar.csv",
            "filter_candidates": "tf_step_1/candidates.csv", "filter": "tf_step_1/filter.csv",
            "filter_acf": "tf_step_1/acf.csv", "whiteness": "tf_step_1/whiteness.csv", "week": "tf_step_1/week.csv",
            "ccf": "tf_step_2/ccf.csv", "impulse": "tf_step_2/impulse.csv", "shape": "tf_step_2/shape.csv",
            "preliminary": "tf_step_3/preliminary.csv", "noise_candidates": "tf_step_3/candidates.csv",
            "noise": "tf_step_3/noise.csv", "noise_acf": "tf_step_3/acf.csv",
            "candidates": "tf_step_4/candidates.csv", "estimates": "tf_step_4/estimates.csv",
            "sensitivity": "tf_step_4/sensitivity.csv", "link": "tf_step_5/link.csv",
            "split_checks": "tf_step_5/split_checks.csv", "split_white": "tf_step_1/whiteness_split.csv",
            "quarter_ccf": "tf_step_5/quarter_ccf.csv", "quarter_tests": "tf_step_5/quarter_tests.csv",
            "quarter_resolution": "tf_step_5/quarter_resolution.csv",
            "segments": "tf_step_4/segments.csv", "segment_tests": "tf_step_4/segment_tests.csv",
            "typical": "tf_step_4/typical.csv",   # step 14 on the page: the Huber estimate and the capped spreads
            "check_acf": "tf_step_5/acf.csv", "check_ccf": "tf_step_5/ccf.csv", "checks": "tf_step_5/checks.csv",
            "response": "tf_step_6/response.csv", "effects": "tf_step_6/effects.csv",
            # step 13 on the page (code step 12): the block wild bootstrap (tf_bootstrap.py); None until it has run
            "boot_coefficients": "tf_bootstrap/coefficients.csv", "boot_response": "tf_bootstrap/response.csv",
            "boot_ftest": "tf_bootstrap/ftest.csv", "boot_segments": "tf_bootstrap/segment_tests.csv",
            # step 15 on the page: the tests of stages 2 and 5 and the links with the bootstrap's yardstick
            "boot_cross": "tf_bootstrap/cross_tests.csv", "boot_band": "tf_bootstrap/cross_band.csv",
            "boot_links": "tf_bootstrap/links.csv",
            "crossval": "tf_step_6/crossval.csv"}   # step 16 on the page: the hours not used for estimation
# the CSV files of the multiple-input model (mtf_step_<n>, mtf_bootstrap; from step 17 on the page)
MTF_FILES = {"filter": "mtf_step_1/filter.csv", "whiteness": "mtf_step_1/whiteness.csv",
             "inputs": "mtf_step_1/inputs.csv", "ccf": "mtf_step_2/ccf.csv", "shape": "mtf_step_2/shape.csv",
             "noise": "mtf_step_3/noise.csv", "candidates": "mtf_step_4/candidates.csv",
             "model": "mtf_step_4/model.csv", "estimates": "mtf_step_4/estimates.csv",
             "checks": "mtf_step_5/checks.csv", "check_ccf": "mtf_step_5/ccf.csv", "check_acf": "mtf_step_5/acf.csv",
             "response": "mtf_step_6/response.csv", "effects": "mtf_step_6/effects.csv",
             "crossval": "mtf_step_6/crossval.csv",
             "boot_coefficients": "mtf_bootstrap/coefficients.csv", "boot_response": "mtf_bootstrap/response.csv",
             "boot_ftest": "mtf_bootstrap/ftest.csv", "boot_cross": "mtf_bootstrap/cross_tests.csv",
             "boot_band": "mtf_bootstrap/cross_band.csv", "boot_links": "mtf_bootstrap/links.csv",
             # step 20 on the page: the market redesign (mtf_segments.py)
             "seg_tests": "mtf_segments/segment_tests.csv", "seg_estimates": "mtf_segments/segments.csv"}
# the variability of the spreads (Part 5; vol_errors.py, step 21 on the page, and vol_swing.py, step 22)
VOL_FILES = {"err_bins": "vol_errors/bins.csv", "err_tests": "vol_errors/tests.csv",
             "err_coefficients": "vol_errors/coefficients.csv", "swing_bins": "vol_swing/bins.csv",
             "swing_tests": "vol_swing/tests.csv", "swing_coefficients": "vol_swing/coefficients.csv"}


def _theme(col: str) -> str:
    return next((name for name, rule in THEMES if rule(col)), "Other")


def _label(col: str, meta: dict, literature_name: str) -> str:
    """The name in the folders: the model variable's name, else the column's short label in
    the documentation, else its meaning up to the first ': '."""
    return literature_name or meta.get("label") or meta.get("meaning", "").split(": ")[0] or col


def _raw_sources(col: str, resolver) -> list[str]:
    """The data sources a column comes from: its own, or those of its inputs, followed down to the raw columns."""
    inputs = DERIVED_FEATURES.get(col, {}).get("inputs", [])
    if not inputs:
        return [resolver.describe(col).get("source", "")]
    return list(dict.fromkeys(s for c in inputs for s in _raw_sources(c, resolver)))


def _number(x: float, digits: int = 4):
    """A JSON-safe number with `digits` significant digits (None for NaN)."""
    if x is None or not math.isfinite(x):
        return None
    return float(f"{x:.{digits}g}")


def _js(variable: str, value) -> str:
    return f"{variable} = {json.dumps(value, ensure_ascii=False, separators=(',', ':'))};\n"


# ---------------------------------------------------------------------------
# CONTENT
# ---------------------------------------------------------------------------
def variables(df: pd.DataFrame, spec: Spec) -> list[dict]:
    """One record per model variable and input: metadata, zones and statistics."""
    resolver = _MetadataResolver()
    records = []
    for col in spec.columns:
        meta, lit = resolver.describe(col), LITERATURE.get(col, {})
        record = {
            "id": col, "label": _label(col, meta, lit.get("name", "")), "role": spec.role(col),
            "theme": _theme(col), "unit": meta.get("unit", ""), "meaning": meta.get("meaning", ""),
            "sources": _raw_sources(col, resolver), "availability": meta.get("availability", ""),
            "definition": lit.get("definition", ""), "transformation": meta.get("transformation", ""),
            "deviation": lit.get("deviation", ""), "inputs": DERIVED_FEATURES.get(col, {}).get("inputs", []),
            "formation": meta.get("formation", []),
            "calendar": col in spec.calendar, "zones": [], "stats": {},
        }
        if not record["calendar"]:
            for zone in zones(df):
                s = zone_frame(df, zone)[col]
                if varies(s):
                    record["zones"].append(zone)
                    record["stats"][zone] = {"mean": _number(s.mean()), "sd": _number(s.std()),
                                             "median_abs": _number(s.abs().median()),  # the typical size of a value
                                             "min": _number(s.min()), "max": _number(s.max()),
                                             "missing_pct": round(100 * s.isna().mean(), 2)}
        records.append(record)
    return records


def series(df: pd.DataFrame, col: str, zone_names: list) -> dict:
    """The hourly values of one variable per zone, on the complete hourly grid."""
    out = {"step_ms": 3_600_000, "values": {}}
    for zone in zone_names:
        dz = zone_frame(df, zone)
        out["t0_ms"] = int(dz["datetime_utc"].iloc[0].timestamp() * 1000)
        out["values"][zone] = [None if pd.isna(v) else round(float(v), DECIMALS) for v in dz[col]]
    return out


def _records(table: pd.DataFrame) -> list[dict]:
    """Rows as JSON-safe dicts (NaN -> None)."""
    return table.astype(object).where(pd.notna(table), None).to_dict("records")


def _series(values, digits: int = 4) -> list:
    return [round(float(v), digits) for v in values]


def _series_with_gaps(values, digits: int = 4) -> list:
    """As _series, with None where a value is missing (e.g. an event study with fewer than two shocks)."""
    return [None if pd.isna(v) else round(float(v), digits) for v in values]


def results(plot_dir: Path, files: dict) -> dict:
    """The results of pipeline steps, from their CSV files; a missing file gives None (step not run yet).
    The long tables become one array per series: residual autocorrelations per (zone, system, equation),
    impulse responses per (zone, system, response, shock), event studies per (zone, error, spread, sign)."""
    out = {}
    for key, rel in files.items():
        paths = sorted(plot_dir.glob(rel))  # one file, or one per step of the step-by-step VAR (var_step_*)
        if not paths:
            out[key] = None
            continue
        tables = []
        for path in paths:
            table = pd.read_csv(path)
            if path.parent.name.startswith("var_step_"):  # the step-by-step VAR: the step from its folder name
                table.insert(0, "step", "Step " + path.parent.name.removeprefix("var_step_"))
            tables.append(table)
        table = pd.concat(tables, ignore_index=True)
        if key == "acf":
            out[key] = [{"zone": z, "system": s, "equation": e, "r": _series(g["r"])}
                        for (z, s, e), g in table.groupby(["zone", "system", "equation"], sort=False)]
        elif key == "irf":
            # other Cholesky orders have their own band (lower_<order>); other lag structures only an estimate
            orders = [c.removeprefix("lower_") for c in table.columns if c.startswith("lower_")]
            robust = [c for c in table.columns if c.startswith("estimate_") and c.removeprefix("estimate_") not in orders]
            out[key] = [{"zone": z, "system": s, "response": r, "shock": k,
                         **{c: _series(g[c]) for c in ("estimate", "lower", "upper")},
                         "robust": {c.removeprefix("estimate_").replace("_", " "): _series(g[c]) for c in robust},
                         "orders": {o.replace("_", " "): {c: _series(g[f"{c}_{o}"]) for c in ("estimate", "lower", "upper")}
                                    for o in orders}}
                        for (z, s, r, k), g in table.groupby(["zone", "system", "response", "shock"], sort=False)]
        elif key == "responses":  # step-by-step VAR: one array per (zone, step, lag order, impulse, response)
            out[key] = [{"zone": z, "step": s, "p": int(p), "chosen": bool(c), "impulse": i, "response": r,
                         "shock": float(g["shock"].iloc[0]),
                         **{col: _series_with_gaps(g[col]) for col in ("estimate", "lower", "upper")}}
                        for (z, s, p, c, i, r), g in table.groupby(["zone", "step", "p", "chosen", "impulse", "response"],
                                                                    sort=False)]
        elif key in ("autocorrelation", "crosscorrelation"):  # open_loop: one array of r per series, lag k in order
            group = [c for c in table.columns if c not in ("k", "r")]
            out[key] = [{**dict(zip(group, g_key)), "k": g["k"].astype(int).tolist(), "r": _series(g["r"])}
                        for g_key, g in table.groupby(group, sort=False)]
        elif key in ("events", "around"):
            out[key] = [{"zone": z, "error": e, "spread": s, "sign": int(k), "h": g["h"].tolist(),
                         **{c: _series_with_gaps(g[c]) for c in ("mean", "lower", "upper")},
                         "n": g["n"].astype(int).tolist(), **({"runs": int(g["runs"].iloc[0])} if "runs" in g else {})}
                        for (z, e, s, k), g in table.groupby(["zone", "error", "spread", "sign"], sort=False)]
        else:
            out[key] = _records(table)
    return out


def tests(plot_dir: Path) -> dict:
    return results(plot_dir, TEST_FILES)


def hypothesis(plot_dir: Path) -> dict:
    """The shocks_and_breaks results; breaks and regime levels only of the forecast errors and spreads."""
    out = results(plot_dir, HYPOTHESIS_FILES)
    if out["hypothesis"]:
        shown = {r["error"] for r in out["hypothesis"]} | {r["spread"] for r in out["hypothesis"]}
        for key in ("breaks", "segments"):
            out[key] = [r for r in out[key] or [] if r["column"] in shown]
    return out


def write_equations(out: Path) -> dict:
    """data/math/<key>.svg for every formula; {key: path relative to index.html}."""
    (out / "data" / "math").mkdir(parents=True, exist_ok=True)
    paths = {}
    with matplotlib.rc_context({"mathtext.fontset": "cm", "svg.fonttype": "path", "savefig.transparent": True}):
        for key, tex in EQUATIONS.items():
            rel = f"data/math/{key}.svg"
            math_to_image(f"${tex}$", out / rel, prop=FontProperties(size=17), format="svg", color="#0b0b0b")
            paths[key] = rel
    return paths


def library_versions(names=("statsmodels", "arch", "pandas", "numpy")) -> dict:
    """{library: installed version}, shown with the step-by-step VAR."""
    out = {}
    for lib in names:
        try:
            out[lib] = version(lib)
        except PackageNotFoundError:
            out[lib] = None
    return out


def pipeline_facts(df: pd.DataFrame, records: list) -> dict:
    """Key facts of the pipeline stages, shown on the overview."""
    hours = int(df["datetime_utc"].nunique())
    sources = sorted({s.split(" — ")[0] for r in records for s in r["sources"] if s and not s.startswith("Calendar")})
    return {
        "period": f"{df['datetime_utc'].min():%Y-%m-%d} to {df['datetime_utc'].max():%Y-%m-%d} (UTC)",
        "hours": hours, "zones": zones(df), "sources": sources,
        "counts": {role: sum(1 for r in records if r["role"] == role) for role in ("Endogenous", "Exogenous", "Input")},
    }


def write_overview(name: str | None, spec: Spec, records: list, plotted: set, folder: Path) -> dict | None:
    """The Data overview's own data: the hourly values of every plotted variable in dataframe `name`
    (data/overview/<col>.js, window.SITE_OVERVIEW) and its statistics (overview_stats in each record). None, and
    the folder removed, when no such dataframe is named or it cannot be read."""
    full = None
    if name:
        try:
            full = load_dataframe(name, spec)
        except (FileNotFoundError, ValueError) as e:
            print(f"  web: {e} The Data overview shows the pipeline's own dataframe instead.")
    if full is None:
        shutil.rmtree(folder, ignore_errors=True)
        return None
    folder.mkdir(parents=True, exist_ok=True)
    full_records = {r["id"]: r for r in variables(full, spec)}
    for r in records:
        r["overview_stats"] = full_records.get(r["id"], {}).get("stats", {})
    for col in plotted:
        zone_names = next(r["zones"] for r in records if r["id"] == col)
        (folder / f"{col}.js").write_text(
            "window.SITE_OVERVIEW = window.SITE_OVERVIEW || {};\n"
            + _js(f"SITE_OVERVIEW[{json.dumps(col)}]", series(full, col, zone_names)), encoding="utf-8")
    for old in folder.glob("*.js"):
        if old.stem not in plotted:
            old.unlink()
    print(f"  web: the Data overview shows {name}")
    return {"dataframe": name, **pipeline_facts(full, list(full_records.values()))}


# ---------------------------------------------------------------------------
# ENTRY POINT
# the page's own files, as index.html links them
PAGE_FILES = ("assets/style.css", "assets/plotly.min.js", "assets/app.js", "data/site.js")


def page(version: str) -> str:
    """index.html with the build's version on the links to its own files (style.css?v=...), so that a browser or
    a web host that kept an older copy of a file fetches the new one."""
    html = (ASSETS / "index.html").read_text(encoding="utf-8")
    for ref in PAGE_FILES:
        html = html.replace(f'"{ref}"', f'"{ref}?v={version}"')
    return html


# ---------------------------------------------------------------------------
def run(df: pd.DataFrame, spec: Spec, plot_dir, title: str = "Thesis dashboard",
        expected_signs: dict | None = None, overview: str | None = None) -> Path:
    """expected_signs: {error: {spread: +1 / -1}}, the sign the hypothesis expects for each spread's response
    to a positive forecast error (main.py's EXPECTED_SIGNS). overview: a dataframe (same spec) whose hours the
    Data overview shows instead, e.g. a longer period; every other page keeps the pipeline's own dataframe."""
    name = Path(plot_dir).name
    out = WEB_DIR / name
    series_dir = out / "data" / "series"
    series_dir.mkdir(parents=True, exist_ok=True)  # overwritten in place (OneDrive may hold the old files open)
    shutil.copytree(ASSETS, out / "assets", ignore=shutil.ignore_patterns("index.html"), dirs_exist_ok=True)
    (out / "index.html").write_text(page(f"{datetime.now():%Y%m%d%H%M%S}"), encoding="utf-8")
    try:
        import plotly
    except ImportError:
        raise ImportError("The web step needs the plotly package (its chart library): pip install plotly") from None
    shutil.copy(Path(plotly.__file__).parent / "package_data" / "plotly.min.js", out / "assets" / "plotly.min.js")

    records = variables(df, spec)
    plotted = {r["id"] for r in records if r["zones"]}
    for col in plotted:
        (series_dir / f"{col}.js").write_text(
            "window.SITE_SERIES = window.SITE_SERIES || {};\n"
            + _js(f"SITE_SERIES[{json.dumps(col)}]", series(df, col, next(r["zones"] for r in records if r["id"] == col))),
            encoding="utf-8")
    for old in series_dir.glob("*.js"):  # variables no longer in the dataframe
        if old.stem not in plotted:
            old.unlink()
    overview_info = write_overview(overview, spec, records, plotted, out / "data" / "overview")
    site = {
        "title": title, "dataframe": name, "generated": f"{datetime.now():%Y-%m-%d %H:%M}",
        "zones": zones(df), "themes": [t for t, _ in THEMES] + ["Other"],
        "facts": pipeline_facts(df, records), "variables": records,
        "errors": results(Path(plot_dir), ERROR_FILES), "spreads": results(Path(plot_dir), SPREAD_FILES),
        "hypothesis": hypothesis(Path(plot_dir)),
        "tests": tests(Path(plot_dir)), "var": results(Path(plot_dir), VAR_FILES), "libraries": library_versions(),
        "loop": results(Path(plot_dir), LOOP_FILES),
        "tf": results(Path(plot_dir), TF_FILES), "mtf": results(Path(plot_dir), MTF_FILES),
        "vol": results(Path(plot_dir), VOL_FILES),
        "results": results(Path(plot_dir), RESULT_FILES), "expected": expected_signs or {}, "math": write_equations(out),
        "flags": {"points": POINTS, "limitations": LIMITATIONS}, "overview": overview_info,
    }
    (out / "data" / "site.js").write_text(_js("window.SITE", site), encoding="utf-8")
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file()) / 1e6
    print(f"  wrote {out.relative_to(PROJECT_ROOT).as_posix()}/ ({size:.1f} MB): open index.html in a browser")
    return out
