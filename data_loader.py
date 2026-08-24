"""
Shared logic for assembling a symbol's full price history: optional
historical CSV (older) + whatever's accumulated in the live database
(more recent). Used by both train.py (batch) and model_registry.py
(on-demand training for a newly-requested symbol).
"""
import csv
import os

import config
import database
import sanitize


def load_csv_prices(symbol: str) -> list[float]:
    path = os.path.join(config.HISTORICAL_DIR, f"{symbol}.csv")
    if not os.path.exists(path):
        return []
    prices = []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            try:
                prices.append(float(row["close"]))
            except (KeyError, ValueError):
                continue
    return prices


def _source_name(source: str) -> str:
    return "live" if source.lower() in {"live", "real"} else "demo"


def load_csv_records(symbol: str) -> list[dict]:
    path = os.path.join(config.HISTORICAL_DIR, f"{symbol}.csv")
    if not os.path.exists(path):
        return []
    records = []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            try:
                records.append({
                    "price": float(row["close"]),
                    "ts": row["date"],
                    "source": _source_name(config.HISTORICAL_DATA_SOURCE),
                })
            except (KeyError, ValueError):
                continue
    return records


def load_training_records(symbol: str) -> tuple[list[dict], str]:
    """Return one source-homogeneous, chronological training history."""
    csv_records = load_csv_records(symbol)
    configured_source = _source_name(config.HISTORICAL_DATA_SOURCE)
    db_records = database.get_snapshot_records(symbol, source=configured_source)
    records = csv_records + db_records
    records.sort(key=lambda record: record["ts"])
    if len(records) < 2:
        return records, configured_source

    last_break = 0
    for index in range(1, len(records)):
        previous = records[index - 1]["price"]
        if previous > 0 and abs(records[index]["price"] - previous) / previous > config.MAX_RELATIVE_PRICE_JUMP:
            last_break = index
    return records[last_break:], configured_source


def load_full_price_history(symbol: str, live_limit: int = 100000) -> list[float]:
    records, _ = load_training_records(symbol)
    return [record["price"] for record in records[-live_limit:]]
