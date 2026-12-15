"""Turn the raw RTT zips into tidy monthly tables.

Outputs (in data/processed):
    rtt_waiting_provider.parquet   waiting list by month x trust x specialty, with week bands
    rtt_flows_provider.parquet     referrals in (new periods) and treatments out, same grain
    trust_panel.parquet            all-specialty totals per trust per month, gaps estimated
    england_monthly.csv            England: reported-only and estimated totals, flows, phase
    gm_trusts_monthly.csv          Greater Manchester trusts, merger-adjusted
    gm_system_monthly.csv          Greater Manchester as one system (not affected by mergers)

Usage:
    python src/build_dataset.py
"""
import re
import warnings
from functools import lru_cache
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from config import (ACTIVE_WINDOW_MONTHS, ALL_SPECIALTIES, COVID_START, GM_ALL_CODES, GM_TRUSTS,
                    INCOMPLETE_PART, MERGER_EVENTS, PART_NAMES, PREDECESSORS, PROCESSED_DIR,
                    PUBLISHED_ENGLAND_WAITING, RAW_DIR, RECOVERY_START, VALIDATION_TOLERANCE)

warnings.filterwarnings("ignore", category=pd.errors.PerformanceWarning)

BAND_RANGE = re.compile(r"^Gt (\d+) To (\d+) Weeks SUM 1$")
BAND_OPEN = re.compile(r"^Gt (\d+) Weeks SUM 1$")  # the last, open-ended band
KEYS = ["Period", "Provider Org Code", "Provider Org Name",
        "Treatment Function Code", "Treatment Function Name"]
THRESHOLDS = [18, 52, 65, 78, 104]
FLOW_COLS = list(PART_NAMES.values())
PANEL_COLS = ["total_waiting", "over_18w", "over_52w"] + [c for c in FLOW_COLS if c != "waiting"]


# ---------------------------------------------------------------- reading --
@lru_cache(maxsize=None)  # each file has only one or two period values; parse each once
def parse_period(value: str) -> pd.Timestamp:
    """'RTT-September-2025', 'Sep-16', 'September 2016' -> first day of that month."""
    m = re.search(r"([A-Za-z]{3,9})[-_ ]?(\d{4}|\d{2})\b", str(value))
    if not m:
        return pd.NaT
    year = int(m.group(2))
    year = year + 2000 if year < 100 else year
    for fmt in ("%B %Y", "%b %Y"):
        try:
            return pd.to_datetime(f"{m.group(1).title()} {year}", format=fmt)
        except ValueError:
            continue
    return pd.NaT


def canonical(col: str) -> str:
    """Map the different header spellings used over the years to one set of names."""
    raw = col.replace("\ufeff", "").strip()
    k = re.sub(r"[^a-z0-9]", "", raw.lower())
    band = re.match(r"gt(\d+)to(\d+)weeks", k)
    if band:
        return f"Gt {int(band.group(1)):02d} To {int(band.group(2)):02d} Weeks SUM 1"
    band = re.match(r"gt(\d+)weeks", k)
    if band:
        return f"Gt {int(band.group(1))} Weeks SUM 1"
    if k == "period":
        return "Period"
    if "parent" not in k and "commissioner" not in k and k.startswith("provider"):
        if k.endswith("code"):
            return "Provider Org Code"
        if k.endswith("name"):
            return "Provider Org Name"
    if k.startswith("treatmentfunction"):
        if k.endswith("code"):
            return "Treatment Function Code"
        if k.endswith("name") or k.endswith("description"):
            return "Treatment Function Name"
    if k in ("rttparttype", "parttype"):
        return "RTT Part Type"
    if k == "total":
        return "Total"
    if k == "totalall":
        return "Total All"
    if "unknownclockstart" in k:
        return "Patients with unknown clock start date"
    return raw


def band_columns(columns) -> dict[str, int]:
    """Map each week-band column to its lower bound in weeks."""
    bands = {}
    for c in columns:
        m = BAND_RANGE.match(c) or BAND_OPEN.match(c)
        if m:
            bands[c] = int(m.group(1))
    return bands


MONTH_IN_NAME = re.compile(r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[-_]?(\d{2,4})", re.I)


def file_month(path: Path) -> pd.Timestamp:
    """Month in a file name like Full-CSV-data-file-Feb22-revised-ZIP-...zip -> 2022-02-01."""
    m = MONTH_IN_NAME.search(path.name)
    if not m:
        return pd.NaT
    year = int(m.group(2))
    year = year + 2000 if year < 100 else year
    return pd.to_datetime(f"{m.group(1)[:3]} {year}", format="%b %Y")


def header_row(raw_head: bytes) -> int:
    """Index of the line that holds the column names (older files may have title lines)."""
    lines = raw_head.decode("utf-8", errors="ignore").splitlines()
    for i, line in enumerate(lines[:30]):
        if "period" in line.lower() and "," in line:
            return i
    return 0


OLD_ID_COLS = ["Financial Year", "Month Name",
               "Provider Parent Org Code", "Provider Parent Name",
               "Provider Org Code", "Provider Org Name",
               "Commissioner Parent Org Code", "Commissioner Parent Name",
               "Commissioner Org Code", "Commissioner Org Name",
               "RTT Part Type", "RTT Part Description",
               "Treatment Function Code", "Treatment Function Name"]


def is_headerless(first_line: str) -> bool:
    """Files up to Nov 2017 have no header: the first cell is a year like '2016-17'.
    Takes the first cell (already split by pandas)."""
    if not isinstance(first_line, str):  # empty cell (NaN)
        return False
    cell = first_line.replace("\ufeff", "").strip().strip('"').strip()
    return bool(re.match(r"^\d{4}-\d{2}$", cell))


# Confirmed from a real Apr 2016 row: 14 id columns, 53 week bands (0-1 ... 51-52, 52+),
# Total, unknown clock start, Total All, and (in 71-column files) a status like 'PUBLIC'.
OLD_BANDS = [f"Gt {i:02d} To {i + 1:02d} Weeks SUM 1" for i in range(52)] + ["Gt 52 Weeks SUM 1"]
OLD_TOTALS = ["Total", "Patients with unknown clock start date", "Total All"]
KNOWN_OLD_LAYOUTS = {
    70: OLD_ID_COLS + OLD_BANDS + OLD_TOTALS,
    71: OLD_ID_COLS + OLD_BANDS + OLD_TOTALS + ["Status"],
}


def old_names(sample: pd.DataFrame) -> list[str]:
    """Column names for a headerless file: the known layout, else work it out from the sums."""
    n = sample.shape[1]
    if n in KNOWN_OLD_LAYOUTS:
        names = KNOWN_OLD_LAYOUTS[n]
        # Sanity check only: Total should equal the sum of the week bands.
        vals = sample.iloc[:, 14:14 + 54].apply(
            lambda c: pd.to_numeric(c.astype(str).str.replace(",", "").str.strip(), errors="coerce")
        ).fillna(0).to_numpy(dtype=float)
        # In these files the waiting-list rows leave 'Total' blank and fill 'Total All'.
        raw = sample.iloc[:, 14:14 + 56].apply(
            lambda c: pd.to_numeric(c.astype(str).str.replace(",", "").str.strip(), errors="coerce")
        ).to_numpy(dtype=float)
        band_sum = np.nan_to_num(raw[:, :53]).sum(axis=1)
        total = np.where(np.isnan(raw[:, 53]), raw[:, 55], raw[:, 53])
        total = np.nan_to_num(total)
        has = band_sum > 0
        frac = float(np.isclose(total[has], band_sum[has]).mean()) if has.any() else float("nan")
        if frac >= 0.9:
            print(f"    headerless layout: known {n}-column layout; Total (or Total All) = sum of bands on {frac:.0%} of rows")
            return names
        print(f"    known {n}-column layout does not add up ({frac:.0%}); working it out from the sums")
        try:
            return detect_old_names(sample)
        except ValueError:
            # The layout was confirmed from a real row, so use it and say so.
            print(f"    WARNING: using the known {n}-column layout although sums matched on only {frac:.0%} of rows")
            return names
    return detect_old_names(sample)


def detect_old_names(sample: pd.DataFrame) -> list[str]:
    """Name the columns of a headerless file by checking the arithmetic in the data.

    After the id columns come week bands, then 'Total' (= sum of the bands), and usually
    'Patients with unknown clock start date' and 'Total All' (= Total + unknown). The number
    of id columns, bands and extra columns can differ, so find them from the numbers.
    A layout is accepted when the sums hold on at least 90% of rows that have patients.
    """
    vals = sample.apply(lambda c: pd.to_numeric(c.astype(str).str.replace(",", "").str.strip(),
                                                errors="coerce"))
    # The bands start where the text id columns end: first mostly-numeric column after
    # a mostly-text one (codes like 'C_330' or 'Q70' are text).
    numeric = vals.notna().mean().to_numpy()
    starts = [i for i in range(10, 20) if numeric[i] >= 0.95 and numeric[i - 1] < 0.5]
    best = None
    for start in starts or range(10, 20):            # first band column
        num = vals.iloc[:, start:].fillna(0).to_numpy()
        cum = num.cumsum(axis=1)
        for t in range(20, num.shape[1]):            # candidate 'Total', relative to start
            has = cum[:, t - 1] > 0
            if has.sum() < 5:
                continue
            frac = np.isclose(num[has, t], cum[has, t - 1]).mean()
            if frac >= 0.9 and (best is None or frac > best[2] + 1e-9):
                best = (start, t, frac)
            if frac >= 0.9:
                break                                # first matching column for this start
    if best is None:
        first = sample.iloc[0].tolist()
        raise ValueError(f"headerless file with {sample.shape[1]} columns: could not find the Total "
                         f"column. First data row: {first}")
    start, total_at, frac = best
    num = vals.iloc[:, start:].fillna(0).to_numpy()
    ids = OLD_ID_COLS + [f"id_extra_{i}" for i in range(max(0, start - len(OLD_ID_COLS)))]
    ids = ids[:start]
    bands = [f"Gt {i:02d} To {i + 1:02d} Weeks SUM 1" for i in range(total_at - 1)] + [f"Gt {total_at - 1} Weeks SUM 1"]
    names = ids + bands + ["Total"]
    rest = num.shape[1] - total_at - 1
    banded = num[num[:, total_at] > 0]
    if rest >= 2 and len(banded) and np.isclose(banded[:, total_at + 2],
                                                banded[:, total_at] + banded[:, total_at + 1]).mean() >= 0.9:
        names += ["Patients with unknown clock start date", "Total All"]
        rest -= 2
    names += [f"extra_{i}" for i in range(rest)]
    print(f"    headerless layout: {start} id cols, {total_at} week bands, total in column "
          f"{start + total_at + 1}, {len(names)} columns, sums hold on {frac:.0%} of rows")
    return names


def old_period(year: pd.Series, month: pd.Series) -> pd.Series:
    """('2016-17', 'APRIL') -> 'RTT-April-2016'; Jan-Mar fall in the second year."""
    start = year.str.strip().str[:4].astype(int)
    name = month.str.strip().str.title()
    second = name.isin(["January", "February", "March"])
    return "RTT-" + name + "-" + (start + second.astype(int)).astype(str)


def read_zip(path: Path) -> pd.DataFrame:
    """Read every CSV in the zip, keeping only rows for the zip's own month.

    A few zips (e.g. Feb22, Mar22) are ~100 MB because they also hold other months.
    Those months have their own files, so keeping only the file's month avoids
    double counting and keeps memory use low. Read in chunks for the same reason.
    """
    month = file_month(path)
    frames = []
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if not name.lower().endswith(".csv"):
                continue
            with z.open(name) as f:
                head = f.read(20_000)
            # Look at the first rows as plain values (pandas removes quotes and the BOM).
            # Old files (to Nov 2017) start with a multi-line title block and blank rows,
            # then data rows with no header. A data row starts with a year like '2016-17'.
            peek = pd.read_csv(z.open(name), header=None, nrows=30, dtype=str,
                               encoding="utf-8-sig", encoding_errors="replace",
                               on_bad_lines="skip", engine="python")
            year_rows = peek.index[peek[0].astype(str).map(is_headerless)]
            headerless = len(year_rows) > 0
            if headerless:
                n_cols = int(peek.loc[year_rows[0]].last_valid_index()) + 1
                sample = pd.read_csv(z.open(name), header=None, nrows=5000, dtype=str,
                                     encoding="utf-8-sig", encoding_errors="replace",
                                     usecols=list(range(n_cols)), on_bad_lines="skip", engine="python")
                sample = sample[sample[0].map(is_headerless)]
                read_args = dict(header=None, names=old_names(sample), usecols=list(range(n_cols)),
                                 on_bad_lines="skip")
            else:
                read_args = dict(skiprows=header_row(head))
            with z.open(name) as f:
                reader = pd.read_csv(f, dtype=str, low_memory=False, chunksize=200_000,
                                     encoding="utf-8-sig", encoding_errors="replace", **read_args)
                for chunk in reader:
                    if headerless:
                        # drop the title block, blank rows and any footer
                        chunk = chunk[chunk["Financial Year"].astype(str).map(is_headerless)].copy()
                        if chunk.empty:
                            continue
                        chunk["Period"] = old_period(chunk["Financial Year"], chunk["Month Name"])
                    chunk.columns = [canonical(c) for c in chunk.columns]
                    missing = [c for c in KEYS + ["RTT Part Type"] if c not in chunk]
                    if missing:
                        raise ValueError(f"missing {missing}. First line of file: {head[:150]!r}")
                    if pd.notna(month):
                        periods = chunk["Period"].map(parse_period)
                        if periods.notna().any():
                            chunk = chunk[periods == month]
                        else:  # period text we can't read: trust the file name
                            chunk = chunk.assign(Period=f"RTT-{month:%B-%Y}")
                    if not chunk.empty:
                        frames.append(chunk)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def summarise(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    """Return (waiting with week bands, flows by part). Both summed across commissioners."""
    bands = band_columns(df.columns)
    totals = [c for c in ["Total", "Patients with unknown clock start date", "Total All"] if c in df]
    num = list(bands) + totals
    df = df.copy()
    df[num] = df[num].apply(lambda s: pd.to_numeric(s.str.replace(",", ""), errors="coerce"))
    df[KEYS + ["RTT Part Type"]] = df[KEYS + ["RTT Part Type"]].apply(lambda s: s.str.strip())
    # Older files may write 'Part 2' / 'part_2a' and '999' instead of 'Part_2' / 'C_999'.
    df["RTT Part Type"] = df["RTT Part Type"].str.replace(
        r"(?i)^part[ _]?(\w+)$", lambda m: "Part_" + m.group(1).upper(), regex=True)
    df["Treatment Function Code"] = df["Treatment Function Code"].str.replace(
        r"^(\d+)$", r"C_\1", regex=True)

    # Some parts (e.g. new periods) have no week bands, so 'Total' may be blank there.
    total = df["Total"] if "Total" in df else pd.Series(np.nan, index=df.index)
    fallback = df["Total All"] if "Total All" in df else total
    df["_total"] = total.where(total.notna() & (total > 0), fallback).fillna(0)

    # --- waiting list with week bands (Part_2 only)
    w = df[df["RTT Part Type"] == INCOMPLETE_PART]
    g = w.groupby(KEYS, as_index=False)[num + ["_total"]].sum(min_count=1)
    waiting = g[KEYS].copy()
    # Prefer the published 'Total'; if it is missing or zero, the week bands add up to it.
    band_sum = g[list(bands)].fillna(0).sum(axis=1)
    reported = g["Total"] if "Total" in g else g["_total"]
    waiting["total_waiting"] = reported.where(reported > 0, band_sum).fillna(band_sum)
    waiting["unknown_clock_start"] = g.get("Patients with unknown clock start date", 0)
    max_band = max(bands.values()) if bands else 0
    for t in THRESHOLDS:
        cols = [c for c, lo in bands.items() if lo >= t]
        # Older files stop at "52+ weeks", so longer thresholds can't be measured.
        waiting[f"over_{t}w"] = g[cols].fillna(0).sum(axis=1) if t <= max_band else np.nan
    waiting["within_18w"] = waiting["total_waiting"] - waiting["over_18w"]
    waiting["pct_within_18w"] = np.where(waiting["total_waiting"] > 0,
                                         waiting["within_18w"] / waiting["total_waiting"], np.nan)

    # --- flows: one total per part type, as columns
    f = df.groupby(KEYS + ["RTT Part Type"], as_index=False)["_total"].sum()
    flows = f.pivot_table(index=KEYS, columns="RTT Part Type", values="_total",
                          aggfunc="sum").reset_index()
    flows.columns.name = None
    flows = flows.rename(columns=PART_NAMES)
    for c in FLOW_COLS:
        if c not in flows:
            flows[c] = np.nan
    unknown = sorted(set(df["RTT Part Type"].dropna()) - set(PART_NAMES))
    if not totals:
        unknown.append("NO TOTAL COLUMN FOUND - run src/debug_rtt.py")
    return waiting, flows[KEYS + FLOW_COLS], unknown


def tidy(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns={
        "Provider Org Code": "provider_code", "Provider Org Name": "provider_name",
        "Treatment Function Code": "specialty_code", "Treatment Function Name": "specialty_name",
    })
    df.insert(0, "month", df.pop("Period").map(parse_period))
    df = df.sort_values(["month", "provider_code", "specialty_code"])
    dupes = df.duplicated(["month", "provider_code", "specialty_code"]).sum()
    if dupes:
        print(f"  warning: {dupes} duplicate rows (same month downloaded twice?), keeping last")
        df = df.drop_duplicates(["month", "provider_code", "specialty_code"], keep="last")
    return df.reset_index(drop=True)


# ------------------------------------------------------- trust panel -------
def build_panel(waiting: pd.DataFrame, flows: pd.DataFrame) -> pd.DataFrame:
    """All-specialty totals per trust per month, with missing months estimated."""
    w = waiting.loc[waiting["specialty_code"] == ALL_SPECIALTIES,
                    ["month", "provider_code", "provider_name", "total_waiting", "over_18w", "over_52w"]]
    f = flows.loc[flows["specialty_code"] == ALL_SPECIALTIES,
                  ["month", "provider_code"] + [c for c in FLOW_COLS if c != "waiting"]]
    panel = w.merge(f, on=["month", "provider_code"], how="outer")

    months = pd.DatetimeIndex(sorted(panel["month"].unique()))
    wide = {c: panel.pivot_table(index="month", columns="provider_code", values=c, aggfunc="sum")
                    .reindex(months) for c in PANEL_COLS}
    reported = wide["total_waiting"].notna()

    # Which empty cells to fill: gaps between a trust's first and last report, plus the
    # latest months for trusts that are still active (reported within the window).
    first = reported.idxmax()
    last = reported[::-1].idxmax()
    cutoff = months[-1] - pd.DateOffset(months=ACTIVE_WINDOW_MONTHS)
    still_active = (last > cutoff) & ~last.index.isin(list(PREDECESSORS))  # merged codes never roll on
    idx = pd.DataFrame(np.tile(months.values[:, None], (1, reported.shape[1])),
                       index=months, columns=reported.columns)
    in_life = idx.ge(first, axis=1) & (idx.le(last, axis=1) | still_active)
    fill = in_life & ~reported

    long = []
    for c, p in wide.items():
        s = p.where(~fill, p.ffill()).where(in_life).stack(future_stack=True).rename(c)
        long.append(s)
    out = pd.concat(long, axis=1).dropna(how="all").reset_index()
    out.columns = ["month", "provider_code"] + PANEL_COLS
    flag = fill.stack(future_stack=True).rename("imputed").reset_index()
    flag.columns = ["month", "provider_code", "imputed"]
    out = out.merge(flag, on=["month", "provider_code"], how="left")
    names = waiting.drop_duplicates("provider_code", keep="last").set_index("provider_code")["provider_name"]
    out.insert(2, "provider_name", out["provider_code"].map(names))
    return out.sort_values(["month", "provider_code"]).reset_index(drop=True)


def add_phase(df: pd.DataFrame) -> pd.DataFrame:
    df["phase"] = np.select(
        [df["month"] < COVID_START, df["month"] < RECOVERY_START],
        ["pre_covid", "covid"], default="recovery")
    return df


def rollup(panel: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    agg = panel.groupby(by)[PANEL_COLS].sum(min_count=1).reset_index()
    agg["pct_within_18w"] = 1 - agg["over_18w"] / agg["total_waiting"]
    agg["completed_total"] = agg[["completed_admitted", "completed_nonadmitted"]].sum(axis=1, min_count=1)
    agg["net_change_flows"] = agg["new_periods"] - agg["completed_total"]
    return agg


def england_table(panel: pd.DataFrame) -> pd.DataFrame:
    est = rollup(panel, ["month"])
    rep = panel[~panel["imputed"]].groupby("month")["total_waiting"].sum().rename("total_waiting_reported_only")
    counts = panel.groupby("month").agg(n_trusts_reported=("imputed", lambda s: (~s).sum()),
                                        n_trusts_imputed=("imputed", "sum"))
    eng = est.merge(rep, on="month").merge(counts, on="month")
    return add_phase(eng)


def gm_tables(panel: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    gm = panel[panel["provider_code"].isin(GM_ALL_CODES)].copy()
    gm["trust_code"] = gm["provider_code"].replace(PREDECESSORS)
    trusts = rollup(gm, ["month", "trust_code"])
    trusts.insert(2, "trust", trusts["trust_code"].map(GM_TRUSTS))
    # Flag months right after a merger step for that trust.
    trusts["merger_event"] = ""
    for d, (code, text) in MERGER_EVENTS.items():
        trusts.loc[(trusts["month"] == d) & (trusts["trust_code"] == code), "merger_event"] = text
    system = rollup(gm, ["month"])
    return add_phase(trusts), add_phase(system)


# --------------------------------------------------------------- checks ----
def validate(eng: pd.DataFrame) -> None:
    print("\nCheck against NHS England published totals (incl. their estimates):")
    e = eng.set_index("month")
    for d, published in PUBLISHED_ENGLAND_WAITING.items():
        d = pd.Timestamp(d)
        if d not in e.index:
            continue
        ours = e.loc[d, "total_waiting"]
        diff = ours / published - 1
        status = "ok" if abs(diff) <= VALIDATION_TOLERANCE else "CHECK"
        print(f"  {d:%b %Y}: ours {ours/1e6:.2f}m vs published {published/1e6:.2f}m ({diff:+.1%}) {status}")


def main() -> None:
    print("build_dataset v12")
    zips = sorted(RAW_DIR.glob("*.zip"))
    if not zips:
        raise SystemExit(f"No zip files in {RAW_DIR}. Run download_rtt.py first.")

    waits, flows, unknown_parts = [], [], set()
    for z in zips:
        try:
            raw = read_zip(z)
            if raw.empty:
                print(f"  empty {z.name}")
                continue
            w, f, unk = summarise(raw)
            waits.append(w)
            flows.append(f)
            unknown_parts |= set(unk)
            print(f"  ok   {z.name}")
        except Exception as e:  # keep going if one month is odd
            print(f"  FAIL {z.name}: {e}")
    if unknown_parts:
        print(f"  note: part types not in config.PART_NAMES were ignored: {sorted(unknown_parts)}")

    waiting = tidy(pd.concat(waits, ignore_index=True))
    flows = tidy(pd.concat(flows, ignore_index=True))
    panel = build_panel(waiting, flows)
    eng = england_table(panel)
    gm_trusts, gm_system = gm_tables(panel)

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    waiting.to_parquet(PROCESSED_DIR / "rtt_waiting_provider.parquet", index=False)
    flows.to_parquet(PROCESSED_DIR / "rtt_flows_provider.parquet", index=False)
    panel.to_parquet(PROCESSED_DIR / "trust_panel.parquet", index=False)
    eng.to_csv(PROCESSED_DIR / "england_monthly.csv", index=False)
    gm_trusts.to_csv(PROCESSED_DIR / "gm_trusts_monthly.csv", index=False)
    gm_system.to_csv(PROCESSED_DIR / "gm_system_monthly.csv", index=False)

    print("\nSummary")
    print(f"  months: {eng['month'].min():%b %Y} to {eng['month'].max():%b %Y} ({len(eng)})")
    print(f"  trusts ever reporting: {panel['provider_code'].nunique()}, "
          f"specialties: {waiting['specialty_code'].nunique()}")
    print(f"  trust-months estimated (carried forward): {int(panel['imputed'].sum())}")
    last = eng.iloc[-1]
    print(f"  latest England list: {last.total_waiting:,.0f} estimated "
          f"({last.total_waiting_reported_only:,.0f} reported), "
          f"{last.pct_within_18w:.1%} within 18 weeks")
    missing = set(GM_TRUSTS) - set(gm_trusts["trust_code"])
    if missing:
        print(f"  GM trust codes not found: {sorted(missing)} - check provider names in trust_panel")
    validate(eng)


if __name__ == "__main__":
    main()
