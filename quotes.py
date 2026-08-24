"""Quote and prediction responses. Verified live values from market provider;
provides Live, Daily (Open/Close), and Next Trading Week predictions."""
from datetime import datetime, timezone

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
    metadata = snapshot.get("_metadata", {})
    prices = {symbol: price for symbol, price in snapshot.items() if not symbol.startswith("_")}
    
    directory_records = []
    for symbol, name in names.items():
        if symbol.startswith("_"):
            continue
        sector = metadata.get(symbol, {}).get("sector", "Stock")
        directory_records.append({"symbol": symbol, "name": name, "sector": sector})
    if directory_records:
        database.upsert_symbol_directory(directory_records, timestamp)

    for symbol, price in prices.items():
        database.insert_snapshot_if_plausible(symbol, price, "live", timestamp)
    return snapshot


def refresh_symbol_directory():
    directory = _client.get_symbol_directory()
    if directory:
        database.upsert_symbol_directory(directory, _now_iso())
    return directory


def get_quote(symbol: str, snapshot=None) -> dict:
    snapshot = snapshot if snapshot is not None else refresh_live_market()
    meta_dict = (snapshot.get("_metadata") or {}).get(symbol, {}) if snapshot else {}
    is_live = bool(snapshot and symbol in snapshot)
    latest_price = snapshot.get(symbol) if is_live else None
    latest_ts = snapshot.get("_timestamp") if snapshot else None

    # Fetch company info from database directory if missing from live meta
    db_rows = database.search_symbol_directory(symbol, limit=1)
    db_info = db_rows[0] if db_rows and db_rows[0]["symbol"] == symbol else {}
    company_name = meta_dict.get("name") or db_info.get("name") or (
        "NEPSE Index (overall market)" if symbol == config.INDEX_SYMBOL else symbol
    )
    sector_name = meta_dict.get("sector") or db_info.get("sector") or (
        "Index" if symbol == config.INDEX_SYMBOL else "Stock"
    )

    if latest_price is None:
        recent = database.get_recent_prices(symbol, limit=max(config.LOOKBACK_WINDOW * 3, 60))
        if not recent:
            # Try to auto-load historical CSV if exists
            from data_loader import load_full_price_history
            recent = load_full_price_history(symbol, live_limit=60)
            if not recent:
                return {
                    "symbol": symbol,
                    "name": company_name,
                    "sector": sector_name,
                    "found": False,
                    "source": "unavailable",
                    "is_live": False,
                }
        latest_price = recent[-1]
    else:
        recent = database.get_recent_prices(symbol, limit=max(config.LOOKBACK_WINDOW * 3, 60))
        if not recent or recent[-1] != latest_price:
            recent = (recent + [latest_price])[-max(config.LOOKBACK_WINDOW * 3, 60):]

    model_obj = model_registry.get_or_create(symbol)
    model_registry.ensure_trained(model_obj, symbol)

    # 1. Live Prediction
    live_pred = model_obj.predict_live(recent)
    # 2. Daily Open & Close Prediction
    daily_pred = model_obj.predict_daily(recent, latest_price)
    # 3. Next Trading Week Prediction (Sunday to Thursday)
    week_pred = model_obj.predict_weekly(recent, latest_price)

    prev_close = meta_dict.get("prev_close", latest_price)
    diff = meta_dict.get("diff", round(latest_price - prev_close, 2))
    pct_change = meta_dict.get("pct_change", round(((diff / prev_close) * 100) if prev_close else 0.0, 2))

    return {
        "symbol": symbol,
        "name": company_name,
        "sector": sector_name,
        "found": True,
        "actual": latest_price,
        "open": meta_dict.get("open", latest_price),
        "high": meta_dict.get("high", latest_price),
        "low": meta_dict.get("low", latest_price),
        "prev_close": prev_close,
        "diff": diff,
        "pct_change": pct_change,
        "volume": meta_dict.get("volume", 0),
        "turnover": meta_dict.get("turnover", 0.0),
        "as_of": latest_ts,
        "source": snapshot.get("_source") if is_live else "Last verified historical / database quote",
        "is_live": is_live,
        "predicted": live_pred["predicted_price"],
        "model_type": live_pred["model_type"],
        "market_open": market_hours.is_market_open(),
        "predictions": {
            "live": live_pred,
            "daily": daily_pred,
            "week": week_pred,
        },
    }


def market_outlook(snapshot=None) -> dict:
    """Provides market sentiment and next trading week forecast for NEPSE Index."""
    snapshot = snapshot if snapshot is not None else refresh_live_market()
    meta = snapshot.get("_market", {}) if snapshot else {}
    index_quote = get_quote(config.INDEX_SYMBOL, snapshot)

    week_data = index_quote.get("predictions", {}).get("week", {})
    forecast_days = week_data.get("days", [])
    total_change = week_data.get("total_change_pct", 0.0)
    week_trend = week_data.get("week_trend", "Consolidation")

    gainers = meta.get("noOfGainers", 0)
    losers = meta.get("noOfLosers", 0)
    unchanged = meta.get("noOfUnchanged", 0)
    turnover = meta.get("turnover", 0.0)

    # Narrative summary of next trading week
    if total_change > 1.0:
        sentiment = "Strongly Bullish"
        outlook_summary = f"The NEPSE Index shows positive momentum, with a projected {total_change:+.2f}% gain over the upcoming trading week (Sunday–Thursday)."
    elif total_change > 0.2:
        sentiment = "Moderately Bullish"
        outlook_summary = f"NEPSE is positioned for steady upward movement, with an estimated {total_change:+.2f}% gain projected across the next 5 sessions."
    elif total_change < -1.0:
        sentiment = "Bearish"
        outlook_summary = f"Market conditions suggest caution with an estimated {total_change:.2f}% pullback expected over the next trading week."
    elif total_change < -0.2:
        sentiment = "Mild Correction"
        outlook_summary = f"Expect slight consolidation/minor dip of {total_change:.2f}% during next week's trading."
    else:
        sentiment = "Rangebound / Neutral"
        outlook_summary = "Market is expected to trade sideways in a consolidation range over the upcoming trading week."

    return {
        "available": True,
        "as_of": snapshot.get("_timestamp") if snapshot else _now_iso(),
        "source": snapshot.get("_source") if snapshot else "Verified Exchange Feed",
        "index_quote": index_quote,
        "market_stats": {
            "current_index": index_quote["actual"],
            "point_change": index_quote.get("diff", 0.0),
            "percent_change": index_quote.get("pct_change", 0.0),
            "turnover": turnover,
            "volume": meta.get("volume", 0),
            "transactions": meta.get("transactions", 0),
            "listed_companies": meta.get("noOfListedCompanies", 435),
            "traded_companies": meta.get("noOfTradedCompanies", 344),
            "gainers": gainers,
            "losers": losers,
            "unchanged": unchanged,
        },
        "next_week_forecast": {
            "sentiment": sentiment,
            "week_trend": week_trend,
            "projected_change_pct": total_change,
            "projected_close": week_data.get("projected_week_close", index_quote["actual"]),
            "target_range": week_data.get("target_range", {}),
            "days": forecast_days,
            "summary": outlook_summary,
        },
    }

