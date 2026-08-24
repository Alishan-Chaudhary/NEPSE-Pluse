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


def load_full_price_history(symbol: str, live_limit: int = 100000) -> list[float]:
    csv_prices = load_csv_prices(symbol)
    db_prices = database.get_recent_prices(symbol, limit=live_limit)
    combined = csv_prices + db_prices
    # If the CSV (often synthetic placeholder data) and the live prices are on
    # a totally different scale, this drops the older/mismatched segment
    # rather than training across a fake jump between the two.
    return sanitize.sanitize_price_series(combined, config.MAX_RELATIVE_PRICE_JUMP)
