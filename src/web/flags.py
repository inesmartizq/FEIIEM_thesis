"""
flags.py — notes shown on the dashboard as coloured, numbered circles; hovering one shows its text.

Written from Thesis Control Report 1 (2026-11-02, baseline_2025). The numbers in the texts are fixed
text: they do not update when the data change.

POINTS        what the first estimation taught (a green "learning" circle) and the question it raises
              (a blue "question" circle at the same place; all questions are also listed on the
              "Questions and next steps" page). A point with learning None has only the question, one
              with question None only the learning (the learnings of the step-by-step VAR, at the end; their
              "step" is the step they belong to, and they are shown only while that step is selected).
              status: where a question stands in the step-by-step process, [kind, text], shown on the
              "Next steps" page (kind: done, next, later, open, data or stage)
              The questions from testing the tests (one per condition of the step 0 tests that the data do not
              meet) have a step too: they sit on step 0's explanations of the tests and are shown only with
              step 0. The learnings of steps 1 to 3 are kept, but not shown while only step 0 is (app.js,
              SHOWN_STEPS).
LIMITATIONS   the limitations of the data and the model (yellow circles)

at: where the circles go: [selector, enclosing element to mark or None] pairs; the same note can sit in
several places. The elements must be static (not re-rendered), so the circles stay. On the step-by-step
VAR page an explanation is shown only in the step that introduces it, so a step's notes go on elements
that every step shows (the headings, the tables), not on the explanations.
"""

POINTS = [
    {
        "title": "The spreads",
        "learning": "In 2025 the DA-BAL spread is almost the same as the ID-BAL spread (correlation 0.99). ID-BAL "
                    "varies about eight times more than DA-ID, so DA-BAL, their sum, is driven almost entirely by its "
                    "balancing part. The scarcity of balancing resources therefore cannot be told apart from the "
                    "incentive to close an imbalance. Spodniak et al. (2021) ran into the same problem in a milder "
                    "form, and report only DA-ID and ID-RP.",
        "question": "Should the separate DA-BAL models be dropped, and one model per zone be estimated with both "
                    "steps, DA-ID and ID-BAL, so that the response along the full path is simply their sum?",
        "status": ["done", "Done: the step-by-step VAR has both spreads in one model"],
        "at": [["#results-answer h2", None]],
    },
    {
        "title": "Extreme hours",
        "learning": "Since March 2025 the imbalance price hits extreme values far more often than in the periods "
                    "Spodniak et al. and Nieminen studied, so neither a fixed price window nor a short list of known "
                    "events fits 2025 directly. The window of Spodniak et al. (2021), −150 to 400 EUR/MWh, would "
                    "remove 3.5 % of all hours. Checking the 110 hours above 800 or below −900 EUR/MWh (60 in DK1, "
                    "50 in DK2) against recorded outages and market incidents would show how many are genuine "
                    "events rather than normal market behaviour.",
        "question": "How should the extreme balancing prices enter the model: as they are, removed with the fixed "
                    "window of Spodniak et al., or capped at a high percentile, so that a few hours cannot dominate "
                    "the least-squares estimates?",
        "status": ["open", "To decide before the final model"],
        "at": [["#results-variance", None]],
    },
    {
        "title": "The ordering",
        "learning": "The same-hour results, and in DK2 also the wind effect one hour later, depend on the Cholesky "
                    "ordering. The ordering is easy to defend for the wind error, less so for the demand error, "
                    "because total load can include consumption that reacts to prices. Putting the demand error after "
                    "the spread, or splitting the forecast error by when the market learns about it, would make the "
                    "same-hour effect depend less on this choice.",
        "question": "Which ordering should carry the main results: ours (wind error, demand error, spread), the "
                    "spread first as in the reference studies, or the demand error after the spread (wind error, "
                    "spread, demand error), which lets consumption react to prices within the hour? The other two "
                    "would then serve as checks.",
        "status": ["next", "Revising the tests"],
        "at": [["#answer-irf", ".card"]],
    },
    {
        "title": "The demand error",
        "learning": "The demand error is not a clean measure of the forecast deviation. Actual demand is a computed total load and can "
                    "include consumption that reacts to prices. It also keeps a weekly pattern that 25 lags miss, and "
                    "adding lags at one and two weeks changes two Granger decisions.",
        "question": "Should the main model include lags at one and two weeks, even though AIC only compares unbroken "
                    "runs of lags? Or should it stay as it is?",
        "status": ["later", "When the build resumes"],
        "at": [["#results-weekly", None]],
    },
    {
        "title": "The wind error",
        "learning": "In DK1 the day-ahead wind forecast is on average 17 % below actual production, and the error "
                    "correlates −0.82 with production. So a large DK1 error mostly just means a windy hour. Keeping "
                    "only the part of the error that the forecast could not have predicted would separate the real "
                    "unanticipated deviation from this bias.",
        "question": "Should the DK1 wind forecast be corrected for its bias before the error is computed, as "
                    "Spodniak et al. (2021) do for Finland with a 30-day rolling regression of actual on forecast "
                    "production? The error would then measure unanticipated deviations rather than the bias.",
        "status": ["data", "Data to fix"],
        "at": [["#results-irf h2", None]],
    },
    {
        "title": "The wind ramp",
        "learning": "The actual ramp of the previous hour brings part of the wind error's past back into the model, so "
                    "the Granger test may understate a delayed wind effect. The forecast ramp, known the day before, "
                    "measures the expected change in output without containing actual production, and could "
                    "replace it.",
        "question": "Should the forecast ramp of the same hour replace the actual ramp of the previous hour as the "
                    "ramping control?",
        "status": ["later", "When the build resumes"],
        "at": [["#results-ramp", None]],
    },
    {
        "title": "The market redesigns",
        "learning": "The imbalance price changed character after the mFRR energy activation market started in March "
                    "2025, and from 19 March Energinet also lets the aFRR price set it. Estimating the model before "
                    "and after the redesign, and with the 15-minute imbalance price, would show whether the effects "
                    "changed with the new market.",
        "question": "Should the sample be split at March 2025, even though only two months come before the redesign, "
                    "or let a single model's links change after March?",
        "status": ["later", "After the tests are revised"],
        "at": [["#results-h", ".intro"]],
    },
    {
        "title": "The intraday price",
        "learning": "The intraday price used here averages the whole trading session, and many trades happen long before "
                    "delivery, before the forecast error is known. That may dilute the link with the forecast errors. "
                    "The price of the last three hours of trading (VWAP3H) is a natural check.",
        "question": "Should the model switch to VWAP3H or VWAP1H? Or model the intraday auctions instead, now that "
                    "their data are available, even though the earlier studies do not?",
        "status": ["data", "Data to fix"],
        "at": [["#data-h", ".intro"]],
    },
    {
        "title": "The daily profile",
        "learning": "The model assumes the same daily profile in every month. Checking the residuals for a daily "
                    "profile that changes with the season would show whether this assumption matters.",
        "question": "Are the dummies well chosen and correctly applied? Would a different set describe the daily "
                    "and seasonal pattern better?",
        "status": ["later", "When the build resumes"],
        "at": [["img[data-math='dummies']", "figure"]],
    },
    {
        "title": "Linearity",
        "learning": "A linear model shows where an effect lies, but it cannot size it for large errors or extreme "
                    "spreads. The generalized additive model and quantile regression are designed for exactly that.",
        "question": "Should the next stage first correct the VARX along the points above, or move on to the "
                    "generalized additive model and quantile regression with the current specification?",
        "status": ["stage", "Next stage"],
        "at": [["img[data-math='varx']", "figure"]],
    },
    {
        "title": "Intraday capacity",
        "learning": None,
        "question": "Are the Nordic intraday capacities recalculated or cut during the day after a big forecast "
                    "change, or are they fixed after the ATC extraction? If they are recalculated, intraday trades "
                    "would not share a big error as easily as the Hypothesis page assumes.",
        "status": ["open", "Background to the hypothesis"],
        "at": [["#fx-intraday", None]],
    },
    # testing the tests: one question per condition of the step 0 tests that the data do not meet, in the order of
    # the sections of that page, placed where step 0 explains the test concerned (Granger, Wald, impulse responses,
    # extreme hours)
    {
        "title": "Significance and relevance",
        "learning": None,
        "question": "With 8,735 hours, a link is significant as soon as its lags improve the forecast by more than "
                    "0.43 % (Δ); the main link, wind forecast error → ID-BAL, has Δ ≈ 1 %. Should the results be judged "
                    "by Δ and by the size of the impulse responses, with a threshold for relevance set in advance, "
                    "rather than by the p-value? (Testing the tests, section 2)",
        "status": ["next", "Revising the tests"],
        "step": "Step 0",
        "at": [["#var-wald-size-h", None]],
    },
    {
        "title": "The reverse link",
        "learning": None,
        "question": "ID-BAL → wind forecast error is significant in both zones (p = 2.8·10⁻⁵ in DK1, 0.0019 in DK2), "
                    "with Δ = 0.74 % and 0.58 %. Is this a real effect, through wind farms that reduce their output "
                    "when the balancing price is low, or a result of the sample size and the violated assumptions? "
                    "Could curtailment data tell the two apart? (Choosing the model, section 3)",
        "status": ["next", "Revising the tests"],
        "step": "Step 0",
        "at": [["#var-granger", ".card"]],
    },
    {
        "title": "Serial correlation",
        "learning": None,
        "question": "The portmanteau test finds a pattern left in the residuals at every lag order in step 0 (Q = 340 "
                    "against 251 in DK1). The OLS estimate of uncertainty, used for the Wald test and for the bands of "
                    "the impulse responses, is then too optimistic, and because the regressors are lags of the "
                    "variables themselves, the coefficients may be biased as well. Which estimate of uncertainty, or "
                    "which resampling method, should the revised tests use? (Testing the tests, section 3)",
        "status": ["next", "Revising the tests"],
        "step": "Step 0",
        "at": [["img[data-math='var_wald']", "figure"], ["#var .irf-guide", None]],
    },
    {
        "title": "Heavy tails and changing variance",
        "learning": None,
        "question": "The ID-BAL spread has an excess kurtosis of 198 in DK1, 21 hours carry half of its total squared "
                    "deviation, and the extreme hours come in clusters. Can W still be compared with the χ²(p) "
                    "distribution under these conditions, and how can the influence of a few dozen hours on "
                    "the estimates be assessed? (Testing the tests, section 4)",
        "status": ["next", "Revising the tests"],
        "step": "Step 0",
        "at": [["#var-wald-chart", ".card"], ["#var-sensitivity-intro", None]],
    },
    {
        "title": "Capping the extreme hours",
        "learning": None,
        "question": "Capping the spreads at their 1st and 99th percentiles raises the Wald statistic of wind → ID-BAL "
                    "by 37 % but lowers the response by 28 % (DK1), and the top 1 % of hours still carry 29 % of the "
                    "variation. The capped hours are those with the highest balancing costs. Should the extreme hours "
                    "be modelled explicitly instead of capped, and if they are capped, how should the cut-off be "
                    "chosen? (Testing the tests, section 4)",
        "status": ["next", "Revising the tests"],
        "step": "Step 0",
        "at": [["#var-caps", ".card"]],
    },
    {
        "title": "The relation within the hour",
        "learning": None,
        "question": "The residuals of the wind forecast error and of ID-BAL are correlated within the same hour (−0.088 "
                    "in DK1, −0.123 in DK2), about as strongly as the predictive power of all 25 lags together. The "
                    "Granger test leaves this out, and the step 0 impulse responses set it to zero (Φ0 = I). Which "
                    "assumption about the ordering within the hour should be used to measure it? (Testing the tests, "
                    "section 5)",
        "status": ["next", "Revising the tests"],
        "step": "Step 0",
        "at": [["img[data-math='var_granger']", "figure"], ["img[data-math='var_irf']", "figure"]],
    },
    {
        "title": "Lag order",
        "learning": None,
        "question": "AIC selects 25 lags, BIC and HQ 2 or 3. The extra lags mostly describe the daily cycle, and they "
                    "spread the Granger test over coefficients that are probably zero (W / p for wind → ID-BAL in DK1: "
                    "29.0 with 2 lags, 3.7 with 25). Should the order be chosen by BIC, together with a daily seasonal "
                    "term, or set from the market mechanism? (Testing the tests, section 6)",
        "status": ["next", "Revising the tests"],
        "step": "Step 0",
        "at": [[".granger-explainer", None]],
    },
    # the step-by-step VAR (learnings only, one set per step; short: the point first, then why)
    {
        "title": "Filling the gaps",
        "learning": "The wind error is missing 123 hours, mostly whole days. We fill each gap with a straight line. "
                    "Cutting those hours out instead would break the hour-by-hour sequence the model needs.",
        "question": None,
        "step": "Step 0",
        "at": [["#var-variables-h", None]],
    },
    {
        "title": "Leftover pattern",
        "learning": "The residuals still follow a pattern two days and one week back, which 25 lags cannot reach. "
                    "Price spikes also make this test fail more easily.",
        "question": None,
        "step": "Step 0",
        "at": [["#var-checks-h", None]],
    },
    {
        "title": "Wind moves balancing",
        "learning": "Wind errors help predict the ID-BAL spread, not the DA-ID spread: wind forecast errors show up in "
                    "balancing, not in intraday. It takes two lags, because ID-BAL reacts to the change in the error.",
        "question": None,
        "step": "Step 0",
        "at": [["#var-granger-h", None]],
    },
    {
        "title": "The strongest links",
        "learning": "In DK1 the strongest link is wind error → ID-BAL; in DK2 it is ID-BAL → DA-ID. Overall, the "
                    "ID-BAL spread is the best predictor of the others.",
        "question": None,
        "step": "Step 0",
        "at": [["#var-granger", ".card"]],
    },
    {
        "title": "Significant but small",
        "learning": "With 8,700 hours, even a small effect is significant. The strongest link explains only about 1 % "
                    "of what is otherwise left unexplained. Significant means the effect exists, not that it is big.",
        "question": None,
        "step": "Step 0",
        "at": [["#var-ranking-h", None]],
    },
    {
        "title": "How big the wind effect is",
        "learning": "A typical wind forecast error lowers ID-BAL by about 12 EUR/MWh one hour later, a third of a normal "
                    "hour. It fades within a few hours. DA-ID barely moves.",
        "question": None,
        "step": "Step 0",
        "at": [["#var-irf-h", None]],
    },
    {
        "title": "Spikes",
        "learning": "About 90 hours of price spikes carry most of the ID-BAL variance. Without them the wind link is "
                    "clearer but smaller. The main result holds either way.",
        "question": None,
        "step": "Step 0",
        "at": [["#var-sensitivity-h", None]],
    },
    # step 1: what changed from step 0, and what it means
    {
        "title": "Demand gaps",
        "learning": "The demand error adds only 10 missing hours, filled the same way.",
        "question": None,
        "step": "Step 1",
        "at": [["#var-variables-h", None]],
    },
    {
        "title": "Lag order: same",
        "learning": "Still 25 lags, and HQ now agrees with AIC. With demand in the model, the same hour the day before "
                    "matters more.",
        "question": None,
        "step": "Step 1",
        "at": [["#var-lags-h", None]],
    },
    {
        "title": "A weekly pattern appears",
        "learning": "The leftover pattern now also sits one week back. It comes from the demand error: demand has a "
                    "weekly rhythm that lags of up to 25 hours cannot catch.",
        "question": None,
        "step": "Step 1",
        "at": [["#var-checks-h", None]],
    },
    {
        "title": "Demand does not move the spreads",
        "learning": "Demand errors predict neither spread, while wind errors still predict ID-BAL as before. So the "
                    "wind effect of step 0 was not demand in disguise.",
        "question": None,
        "step": "Step 1",
        "at": [["#var-granger-h", None]],
    },
    {
        "title": "The errors predict each other",
        "learning": "New in this step: the wind and demand errors predict each other, among the strongest links. "
                    "Possible reasons are shared weather, or the way actual demand is measured.",
        "question": None,
        "step": "Step 1",
        "at": [["#var-granger", ".card"]],
    },
    {
        "title": "Below the line",
        "learning": "Demand → ID-BAL adds 0.3 % to the unexplained part, while significance needs 0.44 %. Wind → "
                    "ID-BAL still adds about 1 %.",
        "question": None,
        "step": "Step 1",
        "at": [["#var-ranking-h", None]],
    },
    {
        "title": "Demand forecast errors do little",
        "learning": "A demand forecast error moves ID-BAL by about 3 EUR/MWh at most, in no clear direction, while the wind "
                    "response is unchanged. Balancing prices react to wind forecast errors, not to demand forecast errors.",
        "question": None,
        "step": "Step 1",
        "at": [["#var-irf-h", None]],
    },
    {
        "title": "Fragile demand links",
        "learning": "The demand links change when the spikes are capped, so they rest on a few extreme hours. The "
                    "wind → ID-BAL link holds either way.",
        "question": None,
        "step": "Step 1",
        "at": [["#var-sensitivity-h", None]],
    },
    {
        "title": "Step 1 confirms step 0",
        "learning": "The wind results move by 3 % or less, and the spreads are explained no better. Adding demand "
                    "confirms step 0 rather than changing it.",
        "question": None,
        "step": "Step 1",
        "at": [[".var-conclusions[data-step='Step 1'] .var-compare", ".card"]],
    },
    # step 2: what changed from step 1, and what it means
    {
        "title": "The dummies",
        "learning": "Step 2 adds 34 dummies: 23 for the hour of the day and 11 for the month. They come from the "
                    "clock, so they have no gaps.",
        "question": None,
        "step": "Step 2",
        "at": [["#var-variables-h", None]],
    },
    {
        "title": "HQ needs fewer lags",
        "learning": "AIC still picks 25 lags, but HQ drops from 25 to 2 or 3: the lags of the day before were copying "
                    "the daily pattern, which the dummies now carry.",
        "question": None,
        "step": "Step 2",
        "at": [["#var-lags-h", None]],
    },
    {
        "title": "Less pattern left",
        "learning": "The leftover pattern shrinks and shocks fade faster. What is left is mostly weekly, because the "
                    "dummies cannot tell weekdays from weekends.",
        "question": None,
        "step": "Step 2",
        "at": [["#var-checks-h", None]],
    },
    {
        "title": "The wind link holds",
        "learning": "Wind → ID-BAL is as strong as in step 1, so it is not a time-of-day effect.",
        "question": None,
        "step": "Step 2",
        "at": [["#var-granger-h", None]],
    },
    {
        "title": "A calendar link goes",
        "learning": "The demand error no longer predicts the wind error. In step 1 that link was just the two errors' "
                    "shared daily shape.",
        "question": None,
        "step": "Step 2",
        "at": [["#var-granger", ".card"]],
    },
    {
        "title": "Still well above the line",
        "learning": "Wind → ID-BAL still adds about 1 % to the unexplained part; significance needs 0.44 %.",
        "question": None,
        "step": "Step 2",
        "at": [["#var-ranking-h", None]],
    },
    {
        "title": "Same wind response",
        "learning": "A typical wind forecast error lowers ID-BAL by about 13 EUR/MWh, as in step 1. Demand forecast errors now "
                    "push ID-BAL in the expected direction, but only weakly.",
        "question": None,
        "step": "Step 2",
        "at": [["#var-irf-h", None]],
    },
    {
        "title": "Where the calendar sits",
        "learning": "The demand error has a strong daily shape: every hour differs from midnight. The spreads hardly "
                    "do, once their own past is in the model.",
        "question": None,
        "step": "Step 2",
        "at": [["#var-dummies-h", None]],
    },
    {
        "title": "Spikes: fewer changes",
        "learning": "Capping the spikes changes two conclusions, one fewer than in step 1. The wind → ID-BAL link "
                    "holds either way.",
        "question": None,
        "step": "Step 2",
        "at": [["#var-sensitivity-h", None]],
    },
    {
        "title": "The calendar was not the wind effect",
        "learning": "The dummies leave the hypothesis result as it was. They remove part of the link between the two "
                    "errors and much of the leftover pattern. From here on, every effect is measured beyond the time "
                    "of day and the month.",
        "question": None,
        "step": "Step 2",
        "at": [[".var-conclusions[data-step='Step 2'] .var-compare", ".card"]],
    },
    # step 3: what changed from step 2, and what it means
    {
        "title": "The controls",
        "learning": "Step 3 adds 9 controls in DK1 and 7 in DK2 on top of the dummies: the wind ramp, hydro levels and "
                    "cross-border flows. Cables a zone does not have are left out.",
        "question": None,
        "step": "Step 3",
        "at": [["#var-variables-h", None]],
    },
    {
        "title": "Lag order: same",
        "learning": "Still 25 lags in both zones; the controls do not change the lag choice.",
        "question": None,
        "step": "Step 3",
        "at": [["#var-lags-h", None]],
    },
    {
        "title": "Pattern still left",
        "learning": "Slightly more pattern is left than in step 2. The controls have no lags, so they cannot remove "
                    "the weekly pattern.",
        "question": None,
        "step": "Step 3",
        "at": [["#var-checks-h", None]],
    },
    {
        "title": "The wind link halves",
        "learning": "Wind → ID-BAL is half as strong, but still significant. The wind ramp takes over part of it, "
                    "because the ramp carries the hour-to-hour change in wind, which is what ID-BAL reacts to.",
        "question": None,
        "step": "Step 3",
        "at": [["#var-granger-h", None]],
    },
    {
        "title": "New ranking",
        "learning": "Links that start from ID-BAL are now the strongest. Wind → ID-BAL drops from first to sixth place "
                    "in DK1.",
        "question": None,
        "step": "Step 3",
        "at": [["#var-granger", ".card"]],
    },
    {
        "title": "Just above the line",
        "learning": "Wind → ID-BAL now adds about 0.55 % to the unexplained part, against the 0.44 % significance "
                    "needs. Still there, but small.",
        "question": None,
        "step": "Step 3",
        "at": [["#var-ranking-h", None]],
    },
    {
        "title": "Half the wind response",
        "learning": "A typical wind forecast error now lowers ID-BAL by about 6 EUR/MWh, half as much as in step 2, and in "
                    "DK1 it bounces back the next hour. Demand forecast errors still do little.",
        "question": None,
        "step": "Step 3",
        "at": [["#var-irf-h", None]],
    },
    {
        "title": "Which controls matter",
        "learning": "The wind ramp matters for ID-BAL in both zones: rising wind output raises the spread. More export "
                    "to Germany lowers it. Hydro levels hardly matter hour by hour.",
        "question": None,
        "step": "Step 3",
        "at": [["#var-controls-h", None]],
    },
    {
        "title": "Spikes, again",
        "learning": "As in step 2, the same two links depend on the spikes, and the wind → ID-BAL link holds either "
                    "way.",
        "question": None,
        "step": "Step 3",
        "at": [["#var-sensitivity-h", None]],
    },
    {
        "title": "Part of the wind effect is the ramp",
        "learning": "The controls barely improve the fit, yet they halve the wind effect, with or without the dummies. "
                    "Part of what the earlier steps called a wind effect is the ramp. Whether the ramp is a control or "
                    "part of the forecast error is now the key question (question 6).",
        "question": None,
        "step": "Step 3",
        "at": [[".var-conclusions[data-step='Step 3'] .var-compare", ".card"]],
    },
]

LIMITATIONS = [
    {
        "title": "Linearity",
        "text": "The VARX is linear and symmetric: a forecast error of 1,000 MW has ten times the effect of one of 100 MW, "
                "and a shortfall mirrors an equal surplus. Balancing prices probably do not behave like that. Bids are "
                "activated in price order, so large imbalances reach the expensive bids, and up- and down-regulation "
                "are priced separately.",
        "at": [["img[data-math='varx']", "figure"]],
    },
    {
        "title": "Constant coefficients",
        "text": "One set of coefficients covers a year with two market redesigns: the mFRR energy activation market "
                "in March, and 15-minute day-ahead products in October. The month dummies shift the level of each "
                "series, but not the strength of the links between them.",
        "at": [["#results-h", ".intro"]],
    },
    {
        "title": "Changing variance",
        "text": "The bootstrap allows the residual variance to change, but the one-standard-deviation shocks are "
                "averages over the year. The demand error changes most: its standard deviation jumps on 5 March 2025 "
                "in both zones, the day after the mFRR energy activation market started, and rises again in November "
                "and December. Neither the forecast nor the actual demand becomes more variable; they just agree "
                "less. Why is still an open question.",
        "at": [["#results-variance", None]],
    },
    {
        "title": "Leftover autocorrelation",
        "text": "The LM test rejects \"no residual autocorrelation\" in every model, in both its forms. Most of the "
                "pattern sits at lag 1 in the wind-error equation, and more lags do not remove it. The bootstrap keeps "
                "the pattern in the Granger p-values and response bands, but the coefficients may still be biased.",
        "at": [["#results-lm", None]],
    },
    {
        "title": "Sample length",
        "text": "The model uses one year of hourly data, against five years in Spodniak et al. A year holds only "
                "about 26 two-week blocks, which limits how precisely the bootstrap can measure uncertainty. BIC and "
                "HQ would need one to three years of data to settle on the order AIC picks.",
        "at": [["#results-lags h2", None]],
    },
    {
        "title": "Many tests",
        "text": "The Granger evidence comes from many tests at once. Even without any real link, about 1 test in 20 "
                "is significant by chance, and no significant link survives a Bonferroni correction.",
        "at": [["#answer-granger", ".card"]],
    },
    {
        "title": "Solar left out",
        "text": "The model leaves out the solar forecast error, as the reference studies do, which keeps the results "
                "comparable. Adding it as a fourth endogenous variable would also double the number of Granger tests "
                "in each model, from six to twelve.",
        "at": [["#varx-roles", None]],
    },
    {
        "title": "The controls",
        "text": "The cross-border flows are scheduled in the same day-ahead auction that sets the day-ahead price in "
                "the DA-ID and DA-BAL spreads, so they are not fully independent of the spreads. Viking Link (DK1 to "
                "Great Britain) is missing from the flow data. The weekly reservoir value is used for every hour of "
                "its week, so the early hours of a week see a value that was published later. We assume that wind "
                "curtailment at very low prices is small.",
        "at": [["#varx-roles", None]],
    },
    {
        "title": "Wind forecast timing",
        "text": "The wind forecast is the one published at 18:00 on the day before delivery, six hours after the "
                "day-ahead auction closes. So the wind error only picks up deviations that arise after 18:00, which may "
                "understate its link with the DA-ID and DA-BAL spreads.",
        "at": [["#data-h", ".intro"]],
    },
    {
        "title": "Demand data",
        "text": "Actual demand is the TSO's total load (net generation minus exports plus imports minus storage), "
                "not metered consumption. Errors in measured generation, wind included, therefore end up in the "
                "demand error. We assume that the stored forecast is the day-ahead version and that any later update "
                "is small.",
        "at": [["#data-h", ".intro"]],
    },
    {
        "title": "Whose forecast",
        "text": "The forecast errors are the TSOs' misses, not those of the market participants, who bid with their own "
                "forecasts. The TSO forecasts are close to the inputs of the flow-based capacity calculation, but not "
                "exactly those inputs: the domain is published by 11:00 on the day before delivery, while the wind "
                "forecast used here is published at 18:00 that day. The results describe how the TSOs' misses relate "
                "to the spreads, not how each participant's own misses do.",
        "at": [["img[data-math='error']", "figure"]],
    },
    {
        "title": "Imbalance price",
        "text": "The balancing spreads use the imbalance price, the price a party pays or receives for its imbalance. "
                "Until 18 March 2025 it was the mFRR price in the dominating direction; from 19 March Energinet also "
                "lets the aFRR price set it, which happened in about 40 % of the quarter-hours from March to "
                "December. Since March 2025 the imbalance price is set for every quarter-hour, and in 68 % of the "
                "hours after March the hourly mean mixes quarter-hours with different regulation states. That makes "
                "the balancing spreads noisy and hard to explain with any model of hourly averages.",
        "at": [["#data-h", ".intro"]],
    },
]
