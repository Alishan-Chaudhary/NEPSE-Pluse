"""
Trains machine learning models using authentic NEPSE historical data.

Usage:
  python train.py                 trains seed symbols + NEPSE Index
  python train.py NABIL NICA      trains specified symbols
  python train.py --all           trains ALL symbols in directory
"""
import sys

import config
import data_loader
import database
from model import SymbolModel
from nepse_client import get_client


def train_one(symbol: str):
    prices = data_loader.load_full_price_history(symbol)
    csv_count = len(data_loader.load_csv_prices(symbol))
    print(f"[{symbol}] {len(prices)} price points ({csv_count} historical daily OHLCV)")
    model = SymbolModel(symbol)
    report = model.train(prices)
    print(f"  -> {report}\n")


def resolve_all_symbols() -> list[str]:
    rows = database.search_symbol_directory("", limit=100000)
    if not rows or len(rows) < 50:
        print("Populating complete symbol directory from exchange...\n")
        client = get_client()
        directory = client.get_symbol_directory(force_refresh=True)
        database.upsert_symbol_directory(directory, "")
        rows = database.search_symbol_directory("", limit=100000)
    symbols = [r["symbol"] for r in rows if r.get("symbol")]
    if config.INDEX_SYMBOL not in symbols:
        symbols.insert(0, config.INDEX_SYMBOL)
    return symbols


def main():
    database.init_db()
    database.purge_synthetic_data()
    args = sys.argv[1:]

    if "--all" in args:
        symbols = resolve_all_symbols()
        print(f"Training ALL {len(symbols)} known NEPSE symbols...\n")
    else:
        symbols = [s.upper() for s in args] or ([config.INDEX_SYMBOL] + config.SEED_SYMBOLS_FOR_DEMO_DATA)
        print(f"Training models for: {', '.join(symbols)}\n")

    for symbol in symbols:
        train_one(symbol)

    print("Done! Trained models saved in models/saved/.")


if __name__ == "__main__":
    main()

