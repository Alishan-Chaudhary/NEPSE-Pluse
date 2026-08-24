"""Quote and prediction responses. Live values always come from the current
provider snapshot; the database is only a labelled stale fallback."""
from datetime import datetime, timedelta, timezone

import config
import database
import market_hours
import model_registry
from nepse_client import get_client

_client = get_client(force_demo=config.FORCE_DEMO_MODE)


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def refresh_live_market():
    """Fetch once and persist the verified snapshot for all route consumers."""
    snapshot = _client.get_full_market_snapshot()
    if not snapshot:
        return None
    timestamp = snapshot.get("_timestamp", _now_iso())
    names = snapshot.get("_names", {})
    prices = {symbol: price for symbol, price in snapshot.items() if not symbol.startswith("_")}
    database.upsert_symbol_directory(names, timestamp)
    for symbol, price in prices.items():
        database.insert_snapshot_if_plausible(symbol, price, "live", timestamp)
    return snapshot


def refresh_symbol_directory():
    directory = _client.get_symbol_directory()
    if directory:
        database.upsert_symbol_directory(directory, _now_iso())
    return directory


def _forecast_series(recent, model_obj):
    """Five-session recursive estimate. It is intentionally an estimate, not a
    fabricated set of future prices; each value uses the prior estimate."""
    series, working = [], list(recent)
    for _ in range(5):
        value = model_obj.predict_next_price(working)["predicted_price"]
        series.append(value)
        working.append(value)
    start = market_hours.now_nepal().date()
    dates = []
    while len(dates) < 5:
        start += timedelta(days=1)
        if start.weekday() in config.TRADING_WEEKDAYS:
            dates.append(start.isoformat())
    return [{"date": date, "predicted_close": price} for date, price in zip(dates, series)]


def get_quote(symbol: str, snapshot=None) -> dict:
    snapshot = snapshot if snapshot is not None else refresh_live_market()
    is_live = bool(snapshot and symbol in snapshot)
    latest_price = snapshot.get(symbol) if is_live else None
    latest_ts = snapshot.get("_timestamp") if snapshot else None

    if latest_price is None:
        recent = database.get_recent_prices(symbol, limit=max(config.LOOKBACK_WINDOW * 3, 60))
        if not recent:
            return {"symbol": symbol, "found": False, "source": "unavailable", "is_live": False}
        latest_price = recent[-1]
    else:
        recent = database.get_recent_prices(symbol, limit=max(config.LOOKBACK_WINDOW * 3, 60))
        if not recent or recent[-1] != latest_price:
            recent = (recent + [latest_price])[-max(config.LOOKBACK_WINDOW * 3, 60):]

    model_obj = model_registry.get_or_create(symbol)
    model_registry.ensure_trained(model_obj, symbol)
    live_forecast = model_obj.predict_next_price(recent)
    week = _forecast_series(recent, model_obj)
    # Opening is a conservative overnight estimate; closing is the next-session
    # model estimate. These must not be represented as live prices.
    daily = {
        "next_open": round(latest_price + (live_forecast["predicted_price"] - latest_price) * 0.35, 2),
        "next_close": live_forecast["predicted_price"],
    }
    return {
        "symbol": symbol,
        "found": True,
        "actual": latest_price,
        "as_of": latest_ts,
        "source": snapshot.get("_source") if is_live else "last verified database quote (stale)",
        "is_live": is_live,
        "predicted": live_forecast["predicted_price"],
        "model_type": live_forecast["model_type"],
        "market_open": market_hours.is_market_open(),
        "prediction_label": "Live short-horizon estimate" if market_hours.is_market_open() else "Next session estimate",
        "predictions": {"live": live_forecast["predicted_price"], "daily": daily, "week": week},
    }


def market_outlook(snapshot=None):
    snapshot = snapshot if snapshot is not None else refresh_live_market()
    if not snapshot:
        return {"available": False, "message": "Live market feed is temporarily unavailable."}
    meta = snapshot.get("_market", {})
    index_quote = get_quote(config.INDEX_SYMBOL, snapshot)
    week = index_quote.get("predictions", {}).get("week", [])
    change = ((week[-1]["predicted_close"] / index_quote["actual"] - 1) * 100) if week else 0
    direction = "positive" if change > 0.1 else "negative" if change < -0.1 else "sideways"
    return {
        "available": True,
        "as_of": snapshot.get("_timestamp"),
        "source": snapshot.get("_source"),
        "listed_companies": meta.get("noOfListedCompanies"),
        "traded_companies": meta.get("noOfTradedCompanies"),
        "gainers": meta.get("noOfGainers"), "losers": meta.get("noOfLosers"), "unchanged": meta.get("noOfUnchanged"),
        "turnover": meta.get("turnover"),
        "next_week": week, "outlook": direction, "estimated_change_pct": round(change, 2),
    }
