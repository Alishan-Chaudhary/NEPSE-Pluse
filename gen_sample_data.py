"""
Generates SYNTHETIC historical daily-close CSVs so train.py has something
to work with immediately after setup. These are NOT real NEPSE prices —
replace the files in data/historical/ with real exports before trusting
any prediction.

Real historical data sources to swap in:
  - nepalstock.com company detail pages (per-symbol price history export)
  - merolagani.com / sharesansar.com historical price tables
Expected CSV format: two columns, `date,close` (oldest first).
"""
import os
import random
import csv
from datetime import date, timedelta

import config

random.seed(7)


def generate_series(start_price: float, days: int) -> list[float]:
    prices = [start_price]
    for _ in range(days - 1):
        pct = random.gauss(0.0003, 0.012)  # slight upward drift + daily noise
        prices.append(round(max(prices[-1] * (1 + pct), 1.0), 2))
    return prices


def main():
    os.makedirs(config.HISTORICAL_DIR, exist_ok=True)
    base_prices = {
        "NEPSE_INDEX": 2400.0,
        "NABIL": 1050.0,
        "NICA": 560.0,
        "EBL": 700.0,
        "HIDCL": 270.0,
        "NHPC": 38.0,
        "SBL": 390.0,
        "NLIC": 900.0,
        "NTC": 900.0,
    }

    days = 500
    start_date = date.today() - timedelta(days=days * 1.45)  # skip weekends roughly

    symbols = [config.INDEX_SYMBOL] + config.SEED_SYMBOLS_FOR_DEMO_DATA
    for symbol in symbols:
        start_price = base_prices.get(symbol, 500.0)
        series = generate_series(start_price, days)
        path = os.path.join(config.HISTORICAL_DIR, f"{symbol}.csv")
        with open(path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["date", "close"])
            d = start_date
            for price in series:
                writer.writerow([d.isoformat(), price])
                d += timedelta(days=1)
        print(f"wrote {path} ({len(series)} rows, SYNTHETIC data)")


if __name__ == "__main__":
    main()
