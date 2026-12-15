# RTT Waiting List Forecaster

Forecasting NHS elective waiting lists (Referral to Treatment, RTT) for England and Greater Manchester, using public NHS England data.

> Work in progress. Day 1 of 4: data pipeline done (v2, after a critical review — see [docs/critical-review.md](docs/critical-review.md)).

## Why this matters
More than 7 million treatment pathways are on the NHS waiting list. The constitutional standard says 92% of patients should wait under 18 weeks. England last met it in February 2016. Trusts need to know where their list is heading so they can plan capacity.

## Questions
1. How has the waiting list changed since 2016, and how much is seasonal?
2. Which Greater Manchester trusts are furthest from the 18-week standard?
3. What will the list look like over the next 12 months, and how sure can we be?
4. How much extra activity would it take to bring the list down?

## Data
- Source: [NHS England RTT waiting times](https://www.england.nhs.uk/statistics/statistical-work-areas/rtt-waiting-times/), monthly "Full CSV data file", April 2016 onwards.
- Licence: Open Government Licence v3.0.

## How to run
```bash
pip install -r requirements.txt
python src/download_rtt.py              # monthly zips into data/raw
python src/download_rtt.py --refresh 3  # later: re-fetch the 3 latest months (NHS revises them)
python src/build_dataset.py             # tidy tables into data/processed
```

## Method
- **Waiting list and flows.** The waiting list is a stock: each month it grows with new referrals (clock starts) and shrinks with completed treatment. The pipeline keeps all three, so Day 3 can model the flows, not only the list.
- **Missing trusts.** When a trust skips a month, its last reported figures are carried forward, which is how NHS England builds its own estimates. Every estimated row is flagged `imputed`. Trusts that stop for good (closed or merged) are not carried forward.
- **Mergers.** Greater Manchester trusts merged during the period. Old codes are added into the trust that took them over (RW3 and RM2 into MFT, RW6 into NCA), and the dates of each step are flagged in `merger_event`. A GM-wide system series is also built, and mergers do not affect it.
- **COVID.** Every month is labelled `pre_covid`, `covid` (Mar 2020 to Mar 2022) or `recovery`.
- **Two file layouts.** Files up to November 2017 have a title block, no header row and a status column; their waiting-list rows leave `Total` blank and fill `Total All`. The build script recognises both layouts and checks that the week bands add up to the total in every file.
- **Validation.** The build script compares the England estimates with totals from NHS England's press notices (8 check points, 2017 to 2026). All fall within 3%; ours run slightly lower because NHS England's estimates for missing trusts use a slightly different method.

## Outputs
| File | Contents |
|---|---|
| `data/processed/rtt_waiting_provider.parquet` | Waiting list by month, trust and specialty, with week bands |
| `data/processed/rtt_flows_provider.parquet` | Referrals in and treatments out, same grain |
| `data/processed/trust_panel.parquet` | All-specialty totals per trust per month, gaps estimated |
| `data/processed/england_monthly.csv` | England: estimated and reported-only totals, flows, phase |
| `data/processed/gm_trusts_monthly.csv` | Greater Manchester trusts, merger-adjusted |
| `data/processed/gm_system_monthly.csv` | Greater Manchester as one system |

## Known limitations
- North Manchester General moved from Pennine Acute to MFT in April 2021. Before that date its patients count under NCA, so MFT and NCA each show a step in April 2021. The GM system series is not affected.
- Older files stop at a "52+ weeks" band, so the 65, 78 and 104-week counts are blank for those months.
- Community services left RTT reporting in February 2024, and specialty codes were split in 2024. Forecasts use all-specialty totals; specialties are used only for description.
- Carrying the last value forward is a simple estimate. A trust that is missing for a long time gets a flat line.

## Project plan
- [x] Day 1: download, clean, merger and missing-trust handling
- [ ] Day 2: exploratory analysis
- [ ] Day 3: forecasting models, backtesting, activity scenarios
- [ ] Day 4: Streamlit app, model card, final README

## Author
Huzaifa Aslam · [LinkedIn](https://linkedin.com/in/huzaifa-aslam-data) · [GitHub](https://github.com/HuzaifaAslam-coder)
