"""
Downloads the Nordic flow-based day-ahead domain from the JAO Publication Tool (dataset "fbDomainShadowPrice"),
one local day at a time, for the thesis window 30 Oct 2024 (flow-based go-live) - 30 Sep 2025 (the day before the
15-minute day-ahead market).

Why a script: the download button on publicationtool.jao.eu/nordic is broken (it points to localhost), but the
tool's own API answers directly:
    https://publicationtool.jao.eu/nordic/api/data/fbDomainShadowPrice?FromUtc=...&ToUtc=...&Take=...&Skip=...&Filter=...
"Take" (rows per page, at most 100,000) is required. One hour holds about 1,166 CNECs with RAM, Fmax, FRM, Fref,
AAC, the shadow price and the PTDF of every bidding zone, about 2 MB, so the whole window unfiltered is about 16 GB.

Two filtered sets are kept per day instead (the API's own filters):
    nonredundant  Filter {"nonRedundant": true}   the CNECs that shape the domain (about 120 per hour)
    shadow        Filter {"hasShadowPrice": true} the binding CNECs, with their shadow price (about 10 per hour)

Raw days are cached as compressed CSV in data/raw/jao_nordic/fb_domain/ (a day already there is not fetched again),
then combined into one file per set and local month in data/processed/jao_nordic/ (the whole window in one file
would pass GitHub's 100 MB limit). Times are kept in UTC (dateTimeUtc), as published. The whole window takes about
an hour (about 11 s per day) and about 140 MB of raw files.

Usage:
    python src/imports/import_jao_nordic_pipeline.py                   # the whole window
    python src/imports/import_jao_nordic_pipeline.py 2025-09-29 2025-09-30   # a few days (inclusive, local dates)
"""
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

PROJECT_ROOT = Path(__file__).resolve().parents[2]  # src/imports/<this file> -> project root
RAW_DIR = PROJECT_ROOT / "data/raw/jao_nordic/fb_domain"
PROCESSED_DIR = PROJECT_ROOT / "data/processed/jao_nordic"
URL = "https://publicationtool.jao.eu/nordic/api/data/fbDomainShadowPrice"
LOCAL_TZ = "Europe/Copenhagen"
START_DATE, END_DATE = date(2024, 10, 30), date(2025, 9, 30)      # local delivery days, inclusive
SETS = {"nonredundant": {"nonRedundant": True}, "shadow": {"hasShadowPrice": True}}
TAKE = 100_000
REQUEST_DELAY_SECONDS = 1.0
MAX_RETRIES = 5


def _utc_bounds(day: date) -> tuple[str, str]:
    """The local delivery day as UTC start and end (23 or 25 hours on the clock-change days)."""
    a = pd.Timestamp(day, tz=LOCAL_TZ).tz_convert("UTC")
    b = pd.Timestamp(day + timedelta(days=1), tz=LOCAL_TZ).tz_convert("UTC")
    return a.strftime("%Y-%m-%dT%H:%M:%S.000Z"), b.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _flatten(rows: list[dict]) -> pd.DataFrame:
    """One row per CNEC and hour; the list of contingencies becomes a count."""
    df = pd.DataFrame(rows)
    if "contingencies" in df:
        df["n_contingencies"] = df["contingencies"].apply(lambda v: len(v) if isinstance(v, list) else 0)
        df = df.drop(columns=["contingencies"])
    return df


def fetch_day(day: date, name: str, flt: dict, session: requests.Session) -> pd.DataFrame | None:
    """One filtered set for one local day, from the cache if it is there."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    cache = RAW_DIR / f"{day.isoformat()}_{name}.csv.gz"
    if cache.exists():
        return pd.read_csv(cache)
    a, b = _utc_bounds(day)
    rows, skip = [], 0
    while True:
        params = {"FromUtc": a, "ToUtc": b, "Take": TAKE, "Skip": skip, "Filter": json.dumps(flt)}
        for attempt in range(MAX_RETRIES):
            try:
                r = session.get(URL, params=params, timeout=120)
            except requests.exceptions.RequestException as e:
                print(f"  {day} {name}: connection problem ({type(e).__name__}), retrying", flush=True)
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code == 200:
                break
            if r.status_code in (429, 500, 502, 503, 504):
                wait = float(r.headers.get("Retry-After") or 5 * (attempt + 1))
                print(f"  {day} {name}: HTTP {r.status_code}, waiting {wait:.0f}s", flush=True)
                time.sleep(wait)
                continue
            print(f"  {day} {name}: HTTP {r.status_code} {r.text[:200]}", flush=True)
            return None
        else:
            print(f"  {day} {name}: gave up after {MAX_RETRIES} tries", flush=True)
            return None
        d = r.json()
        rows += d.get("data") or []
        total = d.get("totalRowsWithFilter") or 0
        skip += TAKE
        if skip >= total:
            break
        time.sleep(REQUEST_DELAY_SECONDS)
    df = _flatten(rows)
    df.to_csv(cache, index=False, compression="gzip")
    time.sleep(REQUEST_DELAY_SECONDS)
    return df


def download(first: date = START_DATE, last: date = END_DATE) -> dict[str, pd.DataFrame]:
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    out = {name: [] for name in SETS}
    failed = []
    with requests.Session() as session:
        for i, day in enumerate(days, 1):
            for name, flt in SETS.items():
                df = fetch_day(day, name, flt, session)
                if df is None:
                    failed.append(f"{day} {name}")
                elif len(df):
                    out[name].append(df)
            if i % 10 == 0 or i == len(days):
                print(f"[JAO] {i}/{len(days)} days done", flush=True)
    if failed:
        print(f"[JAO] {len(failed)} day-sets failed (run again to retry): {', '.join(failed[:10])}"
              + (" ..." if len(failed) > 10 else ""))
    return {name: pd.concat(parts, ignore_index=True) if parts else pd.DataFrame() for name, parts in out.items()}


def save(frames: dict[str, pd.DataFrame]) -> None:
    """One file per set and local month: the whole window in one file would pass GitHub's 100 MB limit."""
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    for name, df in frames.items():
        if df.empty:
            continue
        month = pd.to_datetime(df["dateTimeUtc"], utc=True).dt.tz_convert(LOCAL_TZ).dt.strftime("%Y-%m")
        for m, part in df.groupby(month):
            path = PROCESSED_DIR / f"fb_domain_{name}_{m}.csv.gz"
            part.to_csv(path, index=False, compression="gzip")
            print(f"[JAO] {name} {m}: {len(part):,} rows, {part['dateTimeUtc'].nunique():,} hours -> "
                  f"{path.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    first = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else START_DATE
    last = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else (first if len(sys.argv) > 1 else END_DATE)
    save(download(first, last))
