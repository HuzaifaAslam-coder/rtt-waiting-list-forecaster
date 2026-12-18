# NHS Waiting List Forecaster

Forecasting the NHS England elective waiting list (Referral to Treatment, RTT) 12 months ahead, with uncertainty bands, "what if" scenarios and Greater Manchester trust views. Built on 127 months of public NHS England data (April 2016 to October 2026).

**[Live app](https://rtt-waiting-list-forecaster-nkkkujkhqewmgms5hrfsjm.streamlit.app/)** · [Model card](docs/model_card.md) · [Pipeline review](docs/critical-review.md)

![England waiting list forecast](reports/figures/11_england_forecast.png)

## Key results
- **The list is 62% bigger than before COVID:** 4.54m in February 2020, a peak of 7.80m in September 2023, and 7.37m in October 2026. Only **65.8%** wait under 18 weeks, against a 92% standard last met in February 2016.
- **A hidden flow explains much of it.** Each month some pathways leave the list without being reported as treated (validation, treatment elsewhere, no longer needed). Before COVID that was **6.7% of the list a month**; since 2022 it is about **3.3-3.7%**.
- **A stock-flow model beat five time-series models** in a 30-origin rolling backtest: **1.34%** mean error over 1-12 months, against 1.97% for a naive forecast and 4.35% for SARIMA.
- **Forecast:** about **7.83m by October 2027** (80% band 7.67-7.90m), around the 2023 record.
- **Scenarios:** 5% more treatment activity would mean about **776,000 fewer** pathways in a year, roughly enough to hold the list flat. Moving the removal rate halfway back to pre-COVID would mean about **1.04 million fewer** (illustrative).

## Why this matters
More than 7 million treatment pathways are waiting in England. Planners need to know where the list is heading and which levers move it most. This project shows that **modelling the list through its flows** (referrals in, treatments out, removals out) is both more accurate and more useful than forecasting the total alone.

## What's inside
| Step | Notebook / script | Output |
|---|---|---|
| 1. Data pipeline | `src/download_rtt.py`, `src/build_dataset.py` | Tidy monthly tables, validated against NHS England totals |
| 2. Exploratory analysis | `notebooks/02_eda.ipynb` | 10 charts and 7 findings |
| 3. Forecasting | `notebooks/03_forecasting.ipynb` | Backtest of 6 models, forecast with bands, scenarios, GM trusts |
| 4. App | `app.py` | Interactive forecast, scenario sliders, trust view |

## Exploratory findings
| | |
|---|---|
| ![](reports/figures/01_england_waiting_list.png) | ![](reports/figures/02_england_18_week_standard.png) |
| ![](reports/figures/04_referrals_vs_treatments.png) | ![](reports/figures/05b_implied_removals.png) |

- Year-long waits rose from about **1,800** (February 2020) to **437,324** (March 2021) and are **120,482** now.
- The list grows most in **April** and falls most in **November**.
- Worst specialties: **ENT (57% under 18 weeks)**, Gynaecology (60%) and Trauma & Orthopaedics (61%, the largest list at 839,549).
- In Greater Manchester, **Northern Care Alliance** has the lowest share under 18 weeks (55%), with 135,998 waiting and 5,190 over a year.

## Forecasting method
Six models were compared using a **rolling-origin backtest**: at every month from April 2024, each model forecast 1-12 months ahead using only the data available then.

| Model | 1 month | 6 months | 12 months | Mean 1-12 |
|---|---|---|---|---|
| **Stock-flow** | 0.55% | 1.45% | 2.13% | **1.34%** |
| Naive | 0.51% | 2.04% | 3.03% | 1.97% |
| ETS (recovery period) | 0.73% | 2.13% | 2.86% | 1.97% |
| Average (Drift + ETS + SARIMA) | 0.53% | 2.42% | 5.32% | 2.72% |
| Drift | 0.57% | 2.78% | 5.50% | 2.94% |
| SARIMA + COVID term | 0.65% | 3.86% | 8.79% | 4.35% |

![Backtest error by horizon](reports/figures/10_backtest_error_by_horizon.png)

- **Bands** come from the model's real backtest errors, not its own assumptions.
- **Bias adjustment:** the stock-flow model ran slightly low (−2.3% at 12 months), so the central forecast is corrected by the median error at each horizon.

![Scenarios](reports/figures/12_scenarios.png)

## Data pipeline highlights
- Handles **two NHS file layouts**. Files to November 2017 have a title block, no header row and a status column, and leave `Total` blank for waiting-list rows.
- **Missing trusts** are filled by carrying the last value forward (NHS England's method), and every estimate is flagged.
- **Greater Manchester mergers** (MFT 2017, North Manchester General 2021, Pennine Acute into NCA 2021) are mapped to the current trusts.
- England totals are **within 3% of 8 published NHS England figures** (2017-2026).
- The first real run turned up seven issues that mock data could not show. They are documented in [docs/critical-review.md](docs/critical-review.md).

## How to run
```bash
pip install -r requirements-dev.txt
python src/download_rtt.py        # ~127 monthly zips into data/raw (not committed)
python src/build_dataset.py       # tidy tables into data/processed
jupyter notebook                  # run notebooks/02_eda.ipynb, then 03_forecasting.ipynb
streamlit run app.py              # the app
```
Monthly update: `python src/download_rtt.py --refresh 3`, then rebuild and re-run.

## Project structure
```
├── app.py                     Streamlit app
├── src/
│   ├── config.py              settings, GM trusts, mergers, validation figures
│   ├── download_rtt.py        downloads NHS England monthly files
│   ├── build_dataset.py       cleans both file layouts into tidy tables
│   └── models.py              forecasting models (shared by notebook and app)
├── notebooks/
│   ├── 02_eda.ipynb
│   └── 03_forecasting.ipynb
├── data/processed/            small CSVs used by the app (raw zips not committed)
├── reports/figures/           all charts
└── docs/
    ├── model_card.md
    └── critical-review.md
```

## Limitations
- About four years of post-COVID data; forecasts beyond 12 months would be unreliable.
- Removals are inferred as a balancing figure, not reported directly.
- Recent England totals include carried-forward figures for trusts that did not report.
- Community services left RTT reporting in February 2024, and specialty codes were split in 2024.
- Policy changes (targets, funding, industrial action) are not modelled.

## Data and licence
Data: [NHS England RTT waiting times](https://www.england.nhs.uk/statistics/statistical-work-areas/rtt-waiting-times/), Open Government Licence v3.0. Code: MIT License.

## Author
Huzaifa Aslam · [LinkedIn](https://linkedin.com/in/huzaifa-aslam-data) · [GitHub](https://github.com/HuzaifaAslam-coder)
