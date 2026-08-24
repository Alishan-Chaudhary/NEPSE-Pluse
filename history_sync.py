"""Download multi-year daily closing history for robust offline retraining.

Run ``python history_sync.py`` once, then ``python train.py --all``. The
download is intentionally an explicit command: page-by-page history for every
listed security is a sizeable request and should not block the web UI.
"""
import csv
import os
import sys

import requests

import config
import database
from nepse_client import HEADERS, get_client

GRAPH_URL = "https://merolagani.com/handlers/webrequesthandler.ashx?type=get_company_graph&symbol={symbol}&dateRange=60"


def sync_one(symbol):
    response = requests.get(GRAPH_URL.format(symbol=symbol), headers={**HEADERS, "Referer": "https://merolagani.com/"}, timeout=30)
    response.raise_for_status()
    payload = response.json() or {}
    quotes = payload.get("quotes") or []
    rows = [(item.get("date"), item.get("close") or item.get("value")) for item in quotes]
    rows = [(date, float(price)) for date, price in rows if date and price is not None]
    if len(rows) < 30:
        return 0
    os.makedirs(config.HISTORICAL_DIR, exist_ok=True)
    path = os.path.join(config.HISTORICAL_DIR, f"{symbol}.csv")
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["date", "close"])
        writer.writeheader()
        writer.writerows({"date": date, "close": close} for date, close in rows)
    return len(rows)


def main():
    database.init_db()
    directory = get_client().get_symbol_directory()
    database.upsert_symbol_directory(directory, "history-sync")
    symbols = [arg.upper() for arg in sys.argv[1:]] or sorted(directory)
    print(f"Downloading up to five years of daily history for {len(symbols)} symbols.")
    for index, symbol in enumerate(symbols, 1):
        try:
            count = sync_one(symbol)
            print(f"[{index}/{len(symbols)}] {symbol}: {count} rows")
        except (requests.RequestException, ValueError, TypeError) as exc:
            print(f"[{index}/{len(symbols)}] {symbol}: skipped ({exc})")


if __name__ == "__main__":
    main()
