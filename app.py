import logging
import os
import re

from flask import Flask, jsonify, render_template, request

import config
import database
import market_hours
import model_registry
import quotes
import scheduler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")

app = Flask(__name__)

_SYMBOL_RE = re.compile(r"^[A-Z0-9_%-]{1,30}$")


@app.route("/")
def index():
    return render_template(
        "index.html",
        index_symbol=config.INDEX_SYMBOL,
        default_watchlist=config.DEFAULT_WATCHLIST,
    )


@app.route("/api/status")
def api_status():
    return jsonify(market_hours.market_status())


@app.route("/api/sectors")
def api_sectors():
    sectors = database.get_all_sectors()
    return jsonify({"sectors": ["All"] + [s for s in sectors if s and s != "Index"]})


@app.route("/api/symbols")
def api_symbols():
    q = request.args.get("q", "").strip()
    sector = request.args.get("sector", "").strip()
    results = database.search_symbol_directory(q, sector=sector, limit=30)
    # Always let the index itself be found by name/partial match
    if not q or "nepse" in q.lower() or "index" in q.lower():
        if not sector or sector.lower() in ("all", "index"):
            if not any(r["symbol"] == config.INDEX_SYMBOL for r in results):
                results = [{"symbol": config.INDEX_SYMBOL, "name": "NEPSE Index (overall market)", "sector": "Index"}] + results
    return jsonify({"results": results})


@app.route("/api/quote/<symbol>")
def api_quote(symbol):
    symbol = symbol.upper()
    if not _SYMBOL_RE.match(symbol):
        return jsonify({"error": "invalid symbol"}), 400
    data = quotes.get_quote(symbol)
    if not data.get("found"):
        return jsonify({"symbol": symbol, "found": False,
                         "message": "No data available yet for this symbol."}), 404
    return jsonify(data)


@app.route("/api/quotes")
def api_quotes_bulk():
    raw = request.args.get("symbols", "")
    symbols = [s.strip().upper() for s in raw.split(",") if s.strip()]
    symbols = [s for s in symbols if _SYMBOL_RE.match(s)][:100]
    snapshot = quotes.refresh_live_market()
    out = {s: quotes.get_quote(s, snapshot=snapshot) for s in symbols}
    return jsonify({"data": out})


@app.route("/api/market")
def api_market():
    """Paginated view over EVERY listed NEPSE symbol (580+), with real live quote + predictions.
    Supports query search (q), sector filtering (sector), sorting, and pagination."""
    try:
        page = max(int(request.args.get("page", 1)), 1)
        page_size = min(max(int(request.args.get("page_size", 25)), 1), 100)
    except ValueError:
        return jsonify({"error": "page and page_size must be integers"}), 400

    q = request.args.get("q", "").strip()
    sector = request.args.get("sector", "").strip()
    if sector.lower() == "all":
        sector = ""

    snapshot = quotes.refresh_live_market()
    total = database.count_symbol_directory(query=q, sector=sector)
    rows = database.list_symbol_directory(offset=(page - 1) * page_size, limit=page_size, query=q, sector=sector)

    data = {}
    for row in rows:
        sym = row["symbol"]
        quote_item = quotes.get_quote(sym, snapshot=snapshot)
        quote_item["name"] = row.get("name") or quote_item.get("name") or sym
        quote_item["sector"] = row.get("sector") or quote_item.get("sector") or "Stock"
        data[sym] = quote_item

    return jsonify({
        "data": data,
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": max((total + page_size - 1) // page_size, 1),
    })


@app.route("/api/predictions/<symbol>")
def api_predictions(symbol):
    symbol = symbol.upper()
    if not _SYMBOL_RE.match(symbol):
        return jsonify({"error": "invalid symbol"}), 400
    snapshot = quotes.refresh_live_market()
    data = quotes.get_quote(symbol, snapshot=snapshot)
    if not data.get("found"):
        return jsonify(data), 404
    return jsonify({
        "symbol": symbol,
        "name": data.get("name"),
        "actual": data["actual"],
        "as_of": data.get("as_of"),
        "is_live": data["is_live"],
        "model_type": data["model_type"],
        "predictions": data["predictions"]
    })


@app.route("/api/market-outlook")
def api_market_outlook():
    return jsonify(quotes.market_outlook())


@app.route("/api/history/<symbol>")
def api_history(symbol):
    symbol = symbol.upper()
    if not _SYMBOL_RE.match(symbol):
        return jsonify({"error": "invalid symbol"}), 400
    return jsonify({
        "symbol": symbol,
        "actual": database.get_history(symbol, limit=150),
        "predictions": database.get_prediction_history(symbol, limit=150),
    })


@app.route("/api/retrain/<symbol>", methods=["POST"])
def api_retrain(symbol):
    symbol = symbol.upper()
    if not _SYMBOL_RE.match(symbol):
        return jsonify({"error": "invalid symbol"}), 400
    report = model_registry.retrain(symbol)
    return jsonify(report)


def create_app():
    database.init_db()
    database.purge_synthetic_data()
    # Pre-seed full directory and live snapshot
    try:
        quotes.refresh_symbol_directory()
        quotes.refresh_live_market()
    except Exception as e:
        logging.warning("Initial directory refresh warning: %s", e)
    scheduler.start()
    return app


if __name__ == "__main__":
    create_app()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)

