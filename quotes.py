"""
The core "give me a quote" function used by the API routes. Deliberately
decoupled from whether the market happens to be open right now: it
always returns the latest known price plus a forecast, computed fresh
from whatever history exists. Only the *label* on the forecast changes
depending on market status.

Note: this does NOT write prediction rows to the database (that's the
scheduler's job, on its own cadence) — otherwise every 20-second
frontend poll would add another prediction row while "actual" price
history only grows once a minute, and the predicted series in the chart
would drown out the actual one.
"""
from datetime import datetime, timezone

import config
import database
import market_hours
import model_registry
from nepse_client import get_client

_client = get_client(force_demo=config.FORCE_DEMO_MODE)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_quote(symbol: str) -> dict:
    recent = database.get_recent_prices(symbol, limit=max(config.LOOKBACK_WINDOW * 3, 60))

    if not recent:
        # Never seen this symbol before — try one immediate live pull so a
        # fresh search still shows something instead of a dead end.
        snapshot = _client.get_full_market_snapshot()
        if snapshot:
            names = snapshot.get("_names", {})
            symbol_prices = {k: v for k, v in snapshot.items() if not k.startswith("_")}
            ts = snapshot.get("_timestamp", _now_iso())
            source = snapshot.get("_source", "unknown")
            database.upsert_symbol_directory({s: names.get(s) for s in symbol_prices}, ts)
            for s, price in symbol_prices.items():
                database.insert_snapshot_if_plausible(s, price, source, ts)
            recent = database.get_recent_prices(symbol, limit=max(config.LOOKBACK_WINDOW * 3, 60))

    if not recent:
        return {"symbol": symbol, "found": False}

    model_obj = model_registry.get_or_create(symbol)
    model_registry.ensure_trained(model_obj, symbol)
    result = model_obj.predict_next_price(recent)

    is_open = market_hours.is_market_open()

    return {
        "symbol": symbol,
        "found": True,
        "actual": recent[-1],
        "predicted": result["predicted_price"],
        "model_type": result["model_type"],
        "data_source": model_obj.source or "demo",
        "market_open": is_open,
        "prediction_label": "Next tick forecast" if is_open else "Forecast for next session open",
    }
