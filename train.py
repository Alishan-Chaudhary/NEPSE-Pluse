"""
Trains models. Three ways to run it:

  python train.py                 trains the seed/demo set
  python train.py NABIL NICA      trains only the symbols you list
  python history_sync.py          downloads up to five years of daily history
  python train.py --all           trains EVERY symbol currently known to
                                   the app (the symbol directory, built
                                   from live/demo market data) — this can
                                   take a while for the full exchange, but
                                   it's what pre-warms predictions for the
                                   whole market instead of training lazily
                                   one-by-one as you browse.

--all seeds the symbol directory first (a one-off market fetch) if it's
still empty, so this works even as the very first command you run.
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
    print(f"[{symbol}] {len(prices)} usable price points "
          f"({csv_count} historical + {max(len(prices) - csv_count, 0)} live)")
    model = SymbolModel(symbol)
    report = model.train(prices)
    print(f"  -> {report}\n")


def resolve_all_symbols() -> list[str]:
    rows = database.search_symbol_directory("", limit=100000)
    if not rows:
        print("Symbol directory is empty — fetching the current market list first...\n")
        client = get_client(force_demo=config.FORCE_DEMO_MODE)
        snapshot = client.get_full_market_snapshot()
        if snapshot:
            names = snapshot.get("_names", {})
            syms = {k: names.get(k) for k in snapshot if not k.startswith("_")}
            database.upsert_symbol_directory(syms, snapshot.get("_timestamp"))
            rows = database.search_symbol_directory("", limit=100000)
    symbols = [r["symbol"] for r in rows]
    if config.INDEX_SYMBOL not in symbols:
        symbols.insert(0, config.INDEX_SYMBOL)
    return symbols


def main():
    database.init_db()
    args = sys.argv[1:]

    if "--all" in args:
        symbols = resolve_all_symbols()
        print(f"Training ALL {len(symbols)} known symbols — this can take a while.\n")
    else:
        symbols = [s.upper() for s in args] or ([config.INDEX_SYMBOL] + config.SEED_SYMBOLS_FOR_DEMO_DATA)
        print(f"Training models for: {', '.join(symbols)}\n")

    for symbol in symbols:
        train_one(symbol)

    print("Done. Trained models are saved in models/saved/.")
    print("Any symbol not listed here still trains automatically the first time you look it up in the app.")


if __name__ == "__main__":
    main()
