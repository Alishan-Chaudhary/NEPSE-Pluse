"""
Shared logic for assembling a symbol's authentic historical OHLCV data
and recent live ticks from the verified database.
"""
import csv
import logging
import os

import config
import database
import sanitize
from nepse_client import get_client

logger = logging.getLogger("data_loader")


def sync_historical_data(symbol: str) -> list[float]:
    """Fetches real 1-year historical daily quotes from the exchange feed and saves to CSV."""
    symbol = symbol.upper()
    client = get_client()
    records = client.fetch_historical_ohlcv(symbol)
    if not records:
        return []

    os.makedirs(config.HISTORICAL_DIR, exist_ok=True)
    path = os.path.join(config.HISTORICAL_DIR, f"{symbol}.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["date", "open", "high", "low", "close", "volume", "rsi"])
        for r in records:
            writer.writerow([
                r.get("date", ""),
                r.get("open", 0.0),
                r.get("high", 0.0),
                r.get("low", 0.0),
                r.get("close", 0.0),
                r.get("volume", 0.0),
                r.get("rsi", 50.0),
            ])

    logger.info("Saved %d historical rows for %s to %s", len(records), symbol, path)
    return [float(r["close"]) for r in records if r.get("close")]


def load_csv_prices(symbol: str) -> list[float]:
    """Loads historical close prices from disk CSV."""
    path = os.path.join(config.HISTORICAL_DIR, f"{symbol}.csv")
    if not os.path.exists(path):
        return []
    prices = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                p = float(row.get("close") or row.get("price") or 0.0)
                if p > 0:
                    prices.append(p)
            except (KeyError, ValueError):
                continue
    return prices


def load_full_price_history(symbol: str, live_limit: int = 100000) -> list[float]:
    """Loads full historical sequence. Auto-syncs authentic data if missing."""
    symbol = symbol.upper()
    csv_prices = load_csv_prices(symbol)
    if len(csv_prices) < 20:
        # Automatically fetch authentic history from exchange
        synced = sync_historical_data(symbol)
        if synced:
            csv_prices = synced

    db_prices = database.get_recent_prices(symbol, limit=live_limit)
    combined = csv_prices + db_prices
    return sanitize.sanitize_price_series(combined, config.MAX_RELATIVE_PRICE_JUMP)

