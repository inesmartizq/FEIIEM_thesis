"""
import_energinet_forecasts.py — Energinet's wind forecasts for DK1 and DK2 (Energi Data Service, dataset Forecasts_Hour).

WHY
    The new model, step 7: the wind forecast error is split into the part a newer forecast already saw and the part that
    stays a surprise until the hour itself. The day-ahead forecast is made the day before; the market trades on newer
    forecasts during the delivery day. Energinet's 1-hour-ahead forecast is the newer forecast used: it exists for every
    hour and is made about one hour before delivery, roughly what the market knows when intraday trading ends.
    (Nord Pool's "intraday prognosis" in data/raw/da_forecasts was checked and not used: from 08:00 to 23:00 it is the
    forecast made at 06:00, but in the night hours it equals the current forecast, made minutes before delivery.)

THE DATASET (public, no key): https://api.energidataservice.dk/dataset/Forecasts_Hour
    One row per hour (HourUTC: the start of the hour in UTC), price area and forecast type (Offshore Wind, Onshore
    Wind, Solar), in MWh per hour (the average MW over the hour). From Energinet's metadata
    (https://api.energidataservice.dk/meta/dataset/Forecasts_Hour):
        ForecastDayAhead  generated at 17:50 and published at 18:00 Danish time the day before
        ForecastIntraday  "the forecast for the coming day at 6am Danish time zone"
        Forecast5Hour     the forecast valid 5 hours ahead in time
        Forecast1Hour     the forecast valid 1 hour ahead in time (the hourly value is computed from the 5-minute
                          dataset, whose 1-hour values are updated close to 1 hour before each 5 minutes)
        ForecastCurrent   the forecast valid for the current time (not used: made during the hour itself)
    The request's start and end are Danish dates; HourUTC is kept as the key.

WHAT THIS FILE DOES
    1. Download   the wind rows (Offshore Wind, Onshore Wind) of DK1 and DK2, one request per year of Danish dates,
                  paged by offset; each chunk cached as JSON, and only when it came back whole
    2. Process    one row per (hour, area) with the five forecasts of each wind type, written to the processed CSV

OUTPUT
    data/raw/energinet_forecasts/Forecasts_Hour_<start>_<end>.json      the cached chunks
    data/processed/energinet_forecasts/wind_forecasts_DK1_DK2_hourly.csv
        HourUTC, Area, c_wind_<type>_forecast_<horizon>_energinet_mw for type onshore / offshore and horizon
        da / intraday / 5h / 1h / current

Run:  python src/imports/import_energinet_forecasts.py
"""

import json
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

PROJECT_ROOT = Path(__file__).resolve().parents[2]   # src/imports/<this file> -> project root
URL = "https://api.energidataservice.dk/dataset/Forecasts_Hour"
AREAS = ["DK1", "DK2"]
TYPES = {"Onshore Wind": "onshore", "Offshore Wind": "offshore"}   # Energinet's name -> the column name
HORIZONS = {"ForecastDayAhead": "da", "ForecastIntraday": "intraday", "Forecast5Hour": "5h",
            "Forecast1Hour": "1h", "ForecastCurrent": "current"}
START = date(2024, 12, 31)   # the first Danish date: one day before the dataframes start (2025-01-01 UTC)
END = date(2026, 3, 20)      # the last Danish date: past the end of the analysis year (18 March 2026)
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "energinet_forecasts"
OUTPUT_CSV = PROJECT_ROOT / "data" / "processed" / "energinet_forecasts" / "wind_forecasts_DK1_DK2_hourly.csv"
PAGE = 20000                 # rows per request; a year of the wind rows of DK1 and DK2 is about 35,000
RETRIES = 5
PAUSE = 3.0                  # seconds between requests, to stay well inside the rate limit


def chunks(start: date, end: date):
    """(first day, day after the last) for each calendar year in [start, end]; the API's end is exclusive."""
    first = start
    while first <= end:
        after = min(date(first.year + 1, 1, 1), end + timedelta(days=1))
        yield first, after
        first = after


def fetch(first: date, after: date) -> list:
    """All wind rows of DK1 and DK2 for the Danish dates first .. after-1, from the cache when it is there."""
    cache = RAW_DIR / f"Forecasts_Hour_{first.isoformat()}_{after.isoformat()}.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    records, offset = [], 0
    while True:
        params = {"start": first.isoformat(), "end": after.isoformat(),
                  "filter": json.dumps({"PriceArea": AREAS, "ForecastType": list(TYPES)}),
                  "sort": "HourUTC asc", "limit": PAGE, "offset": offset}
        for attempt in range(RETRIES + 1):
            response = requests.get(URL, params=params, timeout=120)
            if response.status_code == 429:                      # rate limit: wait as long as the server asks
                wait = int(response.headers.get("Retry-After", 60))
                print(f"  rate limit, waiting {wait} s")
                time.sleep(wait)
                continue
            if response.ok:
                break
            print(f"  HTTP {response.status_code}, retry {attempt + 1}")
            time.sleep(PAUSE * (attempt + 1))
        else:
            raise RuntimeError(f"Forecasts_Hour {first} - {after}: no answer after {RETRIES} retries; nothing cached")
        page = response.json()
        records += page["records"]
        print(f"  {first} - {after}: {len(records)} rows so far")
        # the API's "total" can equal the page size, so the end is a page shorter than PAGE, not the total
        if len(page["records"]) < PAGE:
            break
        offset += PAGE
        time.sleep(PAUSE)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(records), encoding="utf-8")      # cached only when whole
    return records


def process(records: list) -> pd.DataFrame:
    """One row per (HourUTC, Area): the five forecasts of onshore and offshore wind as columns."""
    raw = pd.DataFrame(records)
    raw["HourUTC"] = pd.to_datetime(raw["HourUTC"], utc=True)
    duplicates = raw.duplicated(["HourUTC", "PriceArea", "ForecastType"]).sum()
    if duplicates:
        print(f"  {duplicates} duplicate rows dropped (the first kept)")
        raw = raw.drop_duplicates(["HourUTC", "PriceArea", "ForecastType"])
    wide = raw.pivot(index=["HourUTC", "PriceArea"], columns="ForecastType", values=list(HORIZONS))
    wide.columns = [f"c_wind_{TYPES[kind]}_forecast_{HORIZONS[horizon]}_energinet_mw" for horizon, kind in wide.columns]
    wide = wide.reset_index().rename(columns={"PriceArea": "Area"}).sort_values(["HourUTC", "Area"])
    for area, group in wide.groupby("Area"):
        hours = pd.date_range(group["HourUTC"].min(), group["HourUTC"].max(), freq="1h")
        print(f"  {area}: {len(group)} hours, {len(hours) - len(group)} missing between the first and the last; "
              f"empty 1-hour forecasts: "
              f"{int(group[[c for c in wide.columns if c.endswith('_1h_energinet_mw')]].isna().any(axis=1).sum())}")
    return wide


def main():
    records = []
    for first, after in chunks(START, END):
        records += fetch(first, after)
        time.sleep(PAUSE)
    table = process(records)
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUTPUT_CSV, index=False)
    print(f"wrote {len(table)} rows to {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
