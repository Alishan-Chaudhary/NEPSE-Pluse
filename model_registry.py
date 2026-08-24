"""
In-memory cache of SymbolModel instances, created lazily the first time
a symbol is requested (via /api/quote or a scheduler tick). This is what
lets the app support ANY symbol without pre-training the whole market:
the first lookup for a new symbol trains it on the spot (if enough
history exists) and every lookup after that reuses the cached model.
"""
import threading

import config
import data_loader
from model import SymbolModel

_lock = threading.Lock()
_registry: dict[str, SymbolModel] = {}


def get_or_create(symbol: str) -> SymbolModel:
    with _lock:
        if symbol not in _registry:
            _registry[symbol] = SymbolModel(symbol)
        return _registry[symbol]


def ensure_trained(model_obj: SymbolModel, symbol: str) -> None:
    """Train once, lazily, the first time there's enough history. No-op after that
    (re-run train.py or call retrain() to refresh with newer data)."""
    if model_obj.trained:
        return
    records, source = data_loader.load_training_records(symbol)
    history = [record["price"] for record in records]
    if len(history) >= config.MIN_HISTORY_FOR_MODEL:
        model_obj.train(history, source)


def retrain(symbol: str) -> dict:
    model_obj = get_or_create(symbol)
    records, source = data_loader.load_training_records(symbol)
    return model_obj.train([record["price"] for record in records], source)


def performance(symbol: str) -> dict:
    model_obj = get_or_create(symbol)
    records, source = data_loader.load_training_records(symbol)
    return model_obj.backtest([record["price"] for record in records], source)


def tracked_symbols() -> list[str]:
    """Symbols that have been looked up at least once this run — the scheduler
    keeps these fresh on every market tick instead of the whole exchange."""
    with _lock:
        return list(_registry.keys())
