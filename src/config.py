"""Shared settings for the RTT waiting list forecaster."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"

# NHS England RTT statistics landing page. Each financial year has its own page.
RTT_INDEX_URL = "https://www.england.nhs.uk/statistics/statistical-work-areas/rtt-waiting-times/"
YEAR_PAGE_URL = RTT_INDEX_URL + "rtt-data-{start}-{end}/"

# Financial years to download (start year). 2016 = April 2016 to March 2017.
FIRST_FY = 2016
LAST_FY = 2026

# RTT part types in the full CSV file, and the names we give them.
PART_NAMES = {
    "Part_2": "waiting",                  # incomplete pathways: still waiting at month end
    "Part_2A": "waiting_with_dta",        # still waiting, with a decision to admit
    "Part_1A": "completed_admitted",      # treatment started as an inpatient/day case
    "Part_1B": "completed_nonadmitted",   # pathway ended without admission
    "Part_3": "new_periods",              # new RTT clock starts (referrals in)
}
INCOMPLETE_PART = "Part_2"
ALL_SPECIALTIES = "C_999"  # treatment function code for "all specialties"

# ---- Greater Manchester trusts and mergers -------------------------------
# Current acute trusts (provider org codes).
GM_TRUSTS = {
    "R0A": "Manchester University NHS FT",
    "RM3": "Northern Care Alliance NHS FT",
    "RWJ": "Stockport NHS FT",
    "RMP": "Tameside and Glossop Integrated Care NHS FT",
    "RRF": "Wrightington, Wigan and Leigh NHS FT",
    "RMC": "Bolton NHS FT",
    "RBV": "The Christie NHS FT",
}
# Old codes -> the trust that took them over. Used to build merger-adjusted series.
PREDECESSORS = {
    "RW3": "R0A",  # Central Manchester University Hospitals -> MFT (Oct 2017)
    "RM2": "R0A",  # University Hospital of South Manchester -> MFT (Oct 2017)
    "RW6": "RM3",  # Pennine Acute -> NCA (Oct 2021). NMGH went to MFT in Apr 2021, see below.
}
GM_ALL_CODES = set(GM_TRUSTS) | set(PREDECESSORS)

# Dates when trust-level series have a step caused by a merger, not by real change.
# Day 3 models use these as intervention dummies.
MERGER_EVENTS = {
    "2017-10-01": ("R0A", "MFT formed from CMFT (RW3) and UHSM (RM2)"),
    "2021-04-01": ("R0A", "North Manchester General moves from Pennine Acute (RW6) to MFT"),
    "2021-10-01": ("RM3", "Pennine Acute (RW6) dissolved; Salford Royal renamed Northern Care Alliance"),
}

# ---- Missing-trust estimates ---------------------------------------------
# A trust that skips months gets its last reported value carried forward (NHS England
# does the same for its published estimates). A trust that stopped reporting more
# than this many months before the latest month is treated as closed/merged, not missing.
ACTIVE_WINDOW_MONTHS = 6

# ---- COVID phases (for EDA colouring and Day 3 intervention dummies) -----
COVID_START = "2020-03-01"
RECOVERY_START = "2022-04-01"

STANDARD_18W = 0.92  # constitutional standard: 92% waiting under 18 weeks

# Published England totals (incl. NHS estimates for missing trusts), from NHS England
# statistical press notices. Used only to sanity-check our own estimates.
PUBLISHED_ENGLAND_WAITING = {
    "2017-11-01": 4.0e6,   # Nov17 press notice: "may have been 4.0 million"
    "2018-02-01": 4.0e6,   # Feb18 press notice: "may have been 4.0 million"
    "2018-03-01": 4.1e6,   # 2017-18 annual report: "may have been 4.1 million"
    "2025-02-01": 7.4e6,   # Feb25 press notice
    "2026-05-01": 7.3e6,
    "2026-06-01": 7.3e6,
    "2026-08-01": 7.4e6,
    "2026-09-01": 7.4e6,
}
VALIDATION_TOLERANCE = 0.03  # 3%; press-notice figures are rounded
