# Critical review of the Day 1 pipeline (v1 → v2)

Before running any models, the first version of the data pipeline was reviewed. The code ran without errors, but four design problems would have produced misleading forecasts. This note records what was found and what changed.

## Problems found in v1

| # | Problem | Why it matters | Fix in v2 |
|---|---|---|---|
| 1 | Greater Manchester trusts merged (MFT formed in Oct 2017; North Manchester General moved to MFT in Apr 2021; Pennine Acute joined Salford Royal to form NCA in Oct 2021) | A trust series jumps on the merger date. A model would read that as real growth. | Old codes added into their successor; merger dates flagged; GM system series added |
| 2 | England total summed only the trusts that reported that month | Some trusts miss months, and St George's missed almost three years. The total shows fake drops. | Missing trust-months estimated by carrying the last value forward; flagged `imputed`; checked against published totals |
| 3 | Only the waiting list (Part_2) was kept | The list = last month + referrals − treatments. Dropping the flows throws away the drivers and rules out activity scenarios. | All part types kept: new periods, admitted and non-admitted completions, waiting with a decision to admit |
| 4 | No handling of COVID | Elective care stopped in 2020 and then restarted. A model fit across that break is distorted. | Every month labelled pre-COVID, COVID or recovery, for EDA and model dummies |

## Smaller issues fixed
- NHS England revises recent months. The downloader now has `--refresh N`.
- The README said the 18-week standard was "not met since 2016". It was last met in February 2016.

## Still open
- The North Manchester General split (April 2021) can't be separated at trust level from the public data. It is documented as a known step.
- v1 was written without access to a real file. Column names follow the published layout; the first real run is the real test.

## What the first real run found (v2 → v12)
The first run on the real NHS files turned up problems that mock data could not show:

| Problem | Effect | Fix |
|---|---|---|
| Part codes written in capitals (`PART_2`, not `Part_2`) | No waiting-list rows matched, so every total was 0 | Codes are normalised before matching |
| Files to Nov 2017 have a title block and no header row | 20 months failed to load | Title rows are skipped; columns named by position |
| Those files have a 71st column (`PUBLIC`) | Layout not recognised | Layout confirmed from a real row and written into the code |
| Their waiting-list rows leave `Total` blank and fill `Total All` | A check reported only ~40% of rows adding up | Check compares with `Total All` when `Total` is blank |
| Feb22 and Mar22 zips (~110 MB) also hold other months | Months would be double counted | Each zip keeps only its own month |
| Dates parsed row by row | Build was very slow | Each date parsed once per file |
| Feb 2018 reference used the reporting-trusts-only figure (3.76m) | Validation flagged a false error | Replaced with the estimate including missing trusts (4.0m) |

Lesson: test against real files early, and make the pipeline print enough detail (column names, a sample row, how often totals add up) to diagnose a failure in one step.
