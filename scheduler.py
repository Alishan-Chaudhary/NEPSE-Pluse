"""
Two background jobs:

1. `_market_tick` — every POLL_INTERVAL_SECONDS, ONLY while the market is
   open. Pulls the full market snapshot, stores it, and refreshes
   predictions for every symbol someone has actually looked up this run.

2. `_directory_tick` — every DIRECTORY_REFRESH_SECONDS, REGARDLESS of
   market status. Keeps at least one reasonably fresh price on record
   for every symbol even outside trading hours, and keeps the symbol
   directory (search) up to date. Also refreshes predictions for tracked
   symbols, so charts keep gaining data points overnight too.

Both jobs write through `database.insert_snapshot_if_plausible`, which
rejects a price that jumps implausibly far from the last stored value —
this is what stops a bad API parse (or a stretch of demo-mode fallback
data) from ever being written next to real data in the same series.
Prediction rows are ONLY written here (not on every API request), so the
"actual" and "predicted" series in the chart stay aligned instead of the
predicted series flooding ahead of actual price history.
"""
import logging
from datetime import datetime, timezone

from apscheduler.schedulers.background import BackgroundScheduler

import config
import database
import market_hours
import model_registry
from nepse_client import get_client

logger = logging.getLogger("scheduler")

_client = get_client(force_demo=config.FORCE_DEMO_MODE)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _store_full_snapshot():
    """Returns (symbols_stored: dict, ts, source). symbols_stored may be
    smaller than the full market if some prices were rejected as
    implausible, and will be empty if the fetch failed outright."""
    snapshot = _client.get_full_market_snapshot()
    if snapshot is None:
        return {}, None, None

    ts = snapshot.get("_timestamp", _now_iso())
    source = "live" if snapshot.get("_is_live") else snapshot.get("_source", "unknown")
    names = snapshot.get("_names", {})
    raw_symbols = {k: v for k, v in snapshot.items() if not k.startswith("_")}

    stored = {}
    for symbol, price in raw_symbols.items():
        if database.insert_snapshot_if_plausible(symbol, price, source, ts):
            stored[symbol] = price

    database.upsert_symbol_directory({s: names.get(s) for s in raw_symbols}, ts)
    return stored, ts, source


def _update_predictions_for_tracked(symbols_data: dict, ts: str):
    if not ts:
        return
    for symbol in model_registry.tracked_symbols():
        if symbol not in symbols_data:
            continue
        recent = database.get_recent_prices(symbol, limit=max(config.LOOKBACK_WINDOW * 3, 60))
        if not recent:
            continue
        model_obj = model_registry.get_or_create(symbol)
        model_registry.ensure_trained(model_obj, symbol)
        result = model_obj.predict_next_price(recent)
        database.insert_prediction(symbol, recent[-1], result["predicted_price"], result["model_type"], ts)


def _market_tick():
    if not market_hours.is_market_open():
        return
    symbols_data, ts, source = _store_full_snapshot()
    if not symbols_data:
        return
    _update_predictions_for_tracked(symbols_data, ts)
    logger.info("Market tick complete (%s source, %d symbols stored, %d actively tracked)",
                source, len(symbols_data), len(model_registry.tracked_symbols()))


def _directory_tick():
    # The live feed has actively traded securities; the directory also keeps
    # inactive listed symbols discoverable and visible in the All Stocks tab.
    directory = _client.get_symbol_directory()
    if directory:
        database.upsert_symbol_directory(directory, _now_iso())
    symbols_data, ts, source = _store_full_snapshot()
    if not symbols_data:
        logger.warning("Directory refresh got no data this cycle.")
        return
    _update_predictions_for_tracked(symbols_data, ts)
    logger.info("Directory/price refresh complete (%s source, %d symbols)", source, len(symbols_data))


_scheduler = None


def start():
    global _scheduler
    if _scheduler is not None:
        return _scheduler
    database.init_db()
    _scheduler = BackgroundScheduler()
    _scheduler.add_job(_market_tick, "interval", seconds=config.POLL_INTERVAL_SECONDS,
                        next_run_time=datetime.now(), id="market_tick")
    _scheduler.add_job(_directory_tick, "interval", seconds=config.DIRECTORY_REFRESH_SECONDS,
                        next_run_time=datetime.now(), id="directory_tick")
    _scheduler.start()
    logger.info(
        "Scheduler started: market tick every %ss (open only), directory refresh every %ss (always)",
        config.POLL_INTERVAL_SECONDS, config.DIRECTORY_REFRESH_SECONDS,
    )
    return _scheduler
