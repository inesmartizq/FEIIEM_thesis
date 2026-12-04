"""
import_quarter_hours.py — the wind forecast, the wind production and the imbalance price per QUARTER-HOUR, DK1 and DK2.

WHY
    The new model, step 8: the hourly series are averages of the four quarter-hours of each clock hour (the imports in
    this folder). Averaging a fast relation into slower periods can make one series seem to move before another when
    it does not at the finer resolution (temporal aggregation). Step 8 looks at the link of ID-BAL with the wind error
    quarter by quarter, the resolution at which the imbalance is settled.

SOURCES (already downloaded: this file only reads the caches, it downloads nothing)
    data/raw/da_forecasts/production_forecast/<area>/<day>.json   Nord Pool prognoses, 15 min: dayAheadPrognosis of
                                                                  WindOnshore and WindOffshore
    data/raw/da_forecasts/production_actual/<area>/<day>.json     Nord Pool production, 15 min: WindOnshore and
                                                                  WindOffshore
    data/raw/balancing/<day>.json                                 Nord Pool mFRR / imbalance, 15 min: imbalancePrice
    data/raw/day_ahead/prices/<day>.json                          Nord Pool day-ahead prices: hourly until 30 September
                                                                  2025, 15 min from 1 October 2025; an hourly price is
                                                                  given to each of its four quarters
    Every value is labelled by deliveryStart, the start of its quarter-hour in UTC, as in the hourly imports. A total is
    left empty when one of its two parts is missing, as in import_forecasts_pipeline.py. Not every source is truly
    quarter-hourly all year (the wind data only from May 2025, the day-ahead price from October 2025); tf_step_5.py,
    section 9, measures this month by month.

OUTPUT
    data/processed/quarter_hours/quarter_hours_DK1_DK2_15min.csv
        QuarterUTC, Area, wind_forecast_mw (day-ahead, onshore + offshore), wind_actual_mw (onshore + offshore),
        imbalance_price, da_price (EUR/MWh)

Run:  python src/imports/import_quarter_hours.py
"""

import json
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW = PROJECT_ROOT / "data" / "raw"
OUTPUT_CSV = PROJECT_ROOT / "data" / "processed" / "quarter_hours" / "quarter_hours_DK1_DK2_15min.csv"
AREAS = ["DK1", "DK2"]
START = date(2025, 3, 17)    # two days before the analysis year (19 March 2025, local) ...
END = date(2026, 3, 20)      # ... to one day after its end (18 March 2026)
WIND_TYPES = ("WindOnshore", "WindOffshore")


def days():
    d = START
    while d <= END:
        yield d
        d += timedelta(days=1)


def total(values: dict, key: str | None = None):
    """The sum over the two wind types, or None when one of them is missing."""
    parts = [values.get(t, {}).get(key) if key else values.get(t) for t in WIND_TYPES]
    return None if any(p is None for p in parts) else sum(parts)


def main():
    rows = []
    for area in AREAS:
        for day in days():
            forecast = RAW / "da_forecasts" / "production_forecast" / area / f"{day}.json"
            actual = RAW / "da_forecasts" / "production_actual" / area / f"{day}.json"
            if forecast.exists():
                for e in json.loads(forecast.read_text()).get("content", []):
                    rows.append({"QuarterUTC": e["deliveryStart"], "Area": area,
                                 "wind_forecast_mw": total(e.get("forecastByType", {}), "dayAheadPrognosis")})
            if actual.exists():
                for e in json.loads(actual.read_text()).get("content", []):
                    rows.append({"QuarterUTC": e["deliveryStart"], "Area": area,
                                 "wind_actual_mw": total(e.get("byType", {}))})
    for day in days():
        balancing = RAW / "balancing" / f"{day}.json"
        if balancing.exists():
            for e in json.loads(balancing.read_text()).get("contentPerArea", []):
                for area in AREAS:
                    rows.append({"QuarterUTC": e["deliveryStart"], "Area": area,
                                 "imbalance_price": e.get("entryPerArea", {}).get(area, {}).get("imbalancePrice")})
        prices = RAW / "day_ahead" / "prices" / f"{day}.json"
        if prices.exists():
            for e in json.loads(prices.read_text()).get("multiAreaEntries", []):
                start, end = pd.Timestamp(e["deliveryStart"]), pd.Timestamp(e["deliveryEnd"])
                # an hourly price is given to each of its four quarters, a 15-minute price to its own quarter
                for quarter in pd.date_range(start, end, freq="15min", inclusive="left"):
                    for area in AREAS:
                        rows.append({"QuarterUTC": quarter.isoformat(), "Area": area,
                                     "da_price": e.get("entryPerArea", {}).get(area)})
    table = pd.DataFrame(rows)
    table["QuarterUTC"] = pd.to_datetime(table["QuarterUTC"], utc=True)
    # one row per quarter and area: the three sources are joined; a quarter downloaded twice keeps its first value
    table = table.groupby(["QuarterUTC", "Area"], as_index=False).first().sort_values(["QuarterUTC", "Area"])
    for area, group in table.groupby("Area"):
        print(f"  {area}: {len(group)} quarters, empty: " + ", ".join(
            f"{c} {int(group[c].isna().sum())}"
            for c in ["wind_forecast_mw", "wind_actual_mw", "imbalance_price", "da_price"]))
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUTPUT_CSV, index=False)
    print(f"wrote {len(table)} rows to {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
