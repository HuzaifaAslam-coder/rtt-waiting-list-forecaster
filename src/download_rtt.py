"""Download the monthly RTT 'Full CSV data file' zips from NHS England.

Usage:
    python src/download_rtt.py               # all years in config, skip files you have
    python src/download_rtt.py --first 2022  # from April 2022 onwards
    python src/download_rtt.py --refresh 3   # also re-download the 3 latest months
                                             # (NHS England sometimes revises recent data)
"""
import argparse
import re
import time
from datetime import date
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from config import FIRST_FY, LAST_FY, RAW_DIR, RTT_INDEX_URL, YEAR_PAGE_URL

HEADERS = {"User-Agent": "Mozilla/5.0 (rtt-waiting-list-forecaster; portfolio project)"}
ZIP_PATTERN = re.compile(r"full[-_]?csv[-_]?data[-_]?file", re.I)
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def month_of(url: str) -> date:
    """Read the month from a file name like ...Full-CSV-data-file-Sep26-ZIP...zip."""
    name = url.rsplit("/", 1)[-1].lower()
    m = re.search(r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[-_]?(\d{2,4})", name)
    if not m:
        return date(1900, 1, 1)
    year = int(m.group(2))
    year = year + 2000 if year < 100 else year
    return date(year, MONTHS[m.group(1)], 1)


def year_pages(first: int, last: int) -> list[str]:
    """Find the yearly data pages: links on the index page plus the usual URL pattern."""
    pages = set()
    try:
        html = requests.get(RTT_INDEX_URL, headers=HEADERS, timeout=30).text
        for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
            m = re.search(r"rtt-data-(\d{4})-(\d{2})", a["href"])
            if m and first <= int(m.group(1)) <= last:
                pages.add(urljoin(RTT_INDEX_URL, a["href"]))
    except requests.RequestException as e:
        print(f"Could not read index page ({e}); using URL pattern only.")
    for y in range(first, last + 1):
        pages.add(YEAR_PAGE_URL.format(start=y, end=str(y + 1)[-2:]))
    return sorted({p.rstrip("/") + "/" for p in pages})


def zip_links(page_url: str) -> list[str]:
    resp = requests.get(page_url, headers=HEADERS, timeout=30)
    if resp.status_code != 200:
        print(f"  skip {page_url} (HTTP {resp.status_code})")
        return []
    soup = BeautifulSoup(resp.text, "html.parser")
    links = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if href.lower().endswith(".zip") and (ZIP_PATTERN.search(href) or ZIP_PATTERN.search(a.get_text())):
            links.append(urljoin(page_url, href))
    return sorted(set(links))


def download(url: str, force: bool = False) -> None:
    name = url.rsplit("/", 1)[-1]
    target = RAW_DIR / name
    if target.exists() and not force:
        return
    with requests.get(url, headers=HEADERS, timeout=120, stream=True) as r:
        r.raise_for_status()
        tmp = target.with_suffix(".part")
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
        tmp.replace(target)
    print(f"  {'refreshed' if force else 'got'} {name}")
    time.sleep(1)  # be polite to the server


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--first", type=int, default=FIRST_FY)
    ap.add_argument("--last", type=int, default=LAST_FY)
    ap.add_argument("--refresh", type=int, default=0, help="re-download the N latest months")
    args = ap.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    links = []
    for page in year_pages(args.first, args.last):
        found = zip_links(page)
        print(f"{page} -> {len(found)} files")
        links += found
    links = sorted(set(links), key=month_of)

    refresh = set(links[-args.refresh:]) if args.refresh else set()
    for url in links:
        download(url, force=url in refresh)

    have = sorted(RAW_DIR.glob("*.zip"))
    print(f"Done. {len(links)} monthly files listed online, {len(have)} zips in {RAW_DIR}")
    if links:
        print(f"Range online: {month_of(links[0]):%b %Y} to {month_of(links[-1]):%b %Y}")


if __name__ == "__main__":
    main()
