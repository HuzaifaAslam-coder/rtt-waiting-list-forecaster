# Model card: NHS RTT waiting list forecaster

## Purpose
Forecast the size of the NHS England consultant-led elective waiting list (Referral to Treatment, RTT incomplete pathways) 12 months ahead, and estimate how changes in activity or removals would change it. Also gives rough 12-month forecasts for seven Greater Manchester acute trusts.

**Intended users:** analysts, planners and students who want a transparent, reproducible view of where the list is heading.
**Not intended for:** decisions about individual patients, trust performance management, or forecasts more than 12 months ahead.

## Data
- **Source:** NHS England RTT waiting times, monthly "Full CSV data file", April 2016 to October 2026 (127 months). Open Government Licence v3.0.
- **Target:** incomplete pathways (patients waiting at month end), summed across commissioners for each trust.
- **Flows:** new RTT periods (referrals in), completed admitted and non-admitted pathways (treatments out). **Removals** are inferred as the balancing figure: (referrals − completions) − change in the list.
- **Processing:** two file layouts are handled (headerless files to November 2017). Missing trust-months are filled by carrying the last value forward, as NHS England does for its own estimates. Greater Manchester predecessor trusts are mapped to their successors.
- **Validation:** England totals are within 3% of 8 published NHS England figures (2017-2026).

## Models compared
| Model | Description |
|---|---|
| Naive | Next month = this month |
| Drift | Average monthly change of the last 24 months, continued |
| ETS | Exponential smoothing, damped additive trend, additive monthly seasonality; trained on April 2022 onwards |
| SARIMA | ARIMA(1,1,1)(0,1,1,12) on log list size with a COVID dummy; trained on all data |
| Average | Mean of Drift, ETS and SARIMA |
| **Stock-flow** (selected) | List(t+1) = List(t) + referrals − completions − removal rate × List(t). Referrals and completions forecast as the same month last year × recent annual growth (capped at ±10%); removal rate = mean of the last 12 months |

## Evaluation
Rolling-origin backtest: 30 forecast origins (April 2024 to September 2026), each forecasting 1-12 months ahead using only data available at that origin. 1,764 forecast-vs-actual pairs.

**Mean absolute percentage error (%), England:**

| Model | 1 month | 3 months | 6 months | 12 months | Mean 1-12 |
|---|---|---|---|---|---|
| **Stock-flow** | 0.55 | 0.98 | 1.45 | 2.13 | **1.34** |
| Naive | 0.51 | 1.20 | 2.04 | 3.03 | 1.97 |
| ETS | 0.73 | 1.46 | 2.13 | 2.86 | 1.97 |
| Average | 0.53 | 1.27 | 2.42 | 5.32 | 2.72 |
| Drift | 0.57 | 1.47 | 2.78 | 5.50 | 2.94 |
| SARIMA | 0.65 | 1.88 | 3.86 | 8.79 | 4.35 |

**Bias:** the stock-flow model's median error was −0.3% at 1 month and −2.3% at 12 months (it ran slightly low). The published central forecast is adjusted by the median error at each horizon.

**Uncertainty:** 80% and 90% bands are the 10th-90th and 5th-95th percentiles of the model's backtest errors at each horizon, so they show how wrong the model has actually been.

**Greater Manchester trusts:** each trust uses whichever of Naive, Drift or ETS had the lowest backtest error. Errors were 2.5-10% (mean 1-12 months), much higher than for England.

## Results (October 2026 data)
- England forecast for October 2027: **7.83m** (80% band 7.67-7.90m; 90% band 7.60-8.00m), +6.2% on October 2026.
- Scenarios (stock-flow, change by October 2027 vs baseline): +5% completions −776k; removal rate halfway back to pre-COVID (3.7% → 5.2% a month) −1.04m (illustrative); both −1.75m.

## Limitations
- Only about four years of post-COVID data; the backtest covers about two and a half years.
- Bands are based on 30 overlapping origins, so they are themselves uncertain.
- Removals are a balancing figure. They include validation and treatment elsewhere, but also reporting effects (for example community services leaving RTT reporting in February 2024).
- Recent England totals include carried-forward figures for trusts that did not report.
- The model assumes recent trends in referrals and completions continue. Policy changes, funding, industrial action or new targets are not modelled.
- Trust-level forecasts ignore cross-trust patient flows and are noisy for small trusts (The Christie).

## Ethical considerations
- Uses only published, aggregate statistics: no patient-level or personal data.
- A waiting list number stands for people waiting for care. Forecasts should support planning, not be used to rank or blame individual trusts, whose case mix and roles differ (for example, a specialist cancer trust).
- Scenarios about "removals" must not be read as a target to remove patients: validation should only remove pathways that are genuinely closed.

## Maintenance
Re-run monthly after NHS England publishes new data:
`python src/download_rtt.py --refresh 3`, `python src/build_dataset.py`, then the notebooks. Re-check the backtest when new data arrive.

*Author: Huzaifa Aslam, December 2026.*
