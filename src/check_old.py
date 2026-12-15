"""Look inside one 2016-17 file and show which rows don't add up.

Usage:
    python src/check_old.py
"""
import zipfile

import numpy as np
import pandas as pd

from build_dataset_v11 import KNOWN_OLD_LAYOUTS, is_headerless
from config import RAW_DIR

path = sorted(RAW_DIR.glob("*Apr16*"))[0]
z = zipfile.ZipFile(path)
name = [n for n in z.namelist() if n.lower().endswith(".csv")][0]
df = pd.read_csv(z.open(name), header=None, dtype=str, encoding="utf-8-sig",
                 encoding_errors="replace", on_bad_lines="skip", engine="python")
df = df[df[0].map(is_headerless)].iloc[:, :71]
df.columns = KNOWN_OLD_LAYOUTS[71]

bands = [c for c in df.columns if c.startswith("Gt ")]
num_cols = bands + ["Total", "Patients with unknown clock start date", "Total All"]
num = df[num_cols].apply(lambda c: pd.to_numeric(c.astype(str).str.replace(",", "").str.strip(),
                                                 errors="coerce"))
df["band_sum"] = num[bands].sum(axis=1, min_count=1)
df["total_n"] = num["Total"]
df["unknown_n"] = num["Patients with unknown clock start date"]
df["total_all_n"] = num["Total All"]
df["blank_bands"] = num[bands].isna().all(axis=1)
df["adds_up"] = np.isclose(df["band_sum"].fillna(-1), df["total_n"].fillna(-2))

print(path.name, "rows:", len(df))
print("\nRows that add up, by part type:")
print(df.groupby("RTT Part Type")["adds_up"].agg(["count", "mean"]).round(3))
print("\nRows with all week columns blank, by part type:")
print(df.groupby("RTT Part Type")["blank_bands"].mean().round(3))

bad = df[~df["adds_up"] & ~df["blank_bands"]]
print(f"\nRows with numbers that don't add up: {len(bad)}")
cols = ["RTT Part Type", "Provider Org Code", "Treatment Function Code",
        "band_sum", "total_n", "unknown_n", "total_all_n", "Status"]
print(bad[cols].head(12).to_string())
if len(bad):
    print("\nTotal minus band_sum (most common differences):")
    print((bad["total_n"] - bad["band_sum"]).value_counts().head(8))
    print("\nFirst bad row, every value:")
    print(bad.iloc[0, :71].tolist())
