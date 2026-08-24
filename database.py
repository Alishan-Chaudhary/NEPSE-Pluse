"""
Thin SQLite layer. Two tables:
  snapshots   - every live tick collected while the market is open
  predictions - every forecast the model made, so we can later compare
                predicted vs. actual and show how well it's tracking.
"""
import logging
import sqlite3
from contextlib import contextmanager

import config
import sanitize

logger = logging.getLogger("database")

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    price REAL NOT NULL,
    source TEXT NOT NULL,
    ts TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_snapshots_symbol_ts ON snapshots(symbol, ts);

CREATE TABLE IF NOT EXISTS predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    based_on_price REAL NOT NULL,
    predicted_price REAL NOT NULL,
    model_type TEXT NOT NULL,
    data_source TEXT NOT NULL DEFAULT 'demo',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_predictions_symbol_created ON predictions(symbol, created_at);

CREATE TABLE IF NOT EXISTS symbol_directory (
    symbol TEXT PRIMARY KEY,
    name TEXT,
    last_seen TEXT NOT NULL
);
"""


@contextmanager
def get_conn():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with get_conn() as conn:
        conn.executescript(SCHEMA)
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(predictions)")}
        if "data_source" not in columns:
            conn.execute("ALTER TABLE predictions ADD COLUMN data_source TEXT NOT NULL DEFAULT 'demo'")


def insert_snapshot(symbol: str, price: float, source: str, ts: str):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO snapshots (symbol, price, source, ts) VALUES (?, ?, ?, ?)",
            (symbol, price, source, ts),
        )


def insert_snapshot_if_plausible(symbol: str, price: float, source: str, ts: str,
                                  max_relative_jump: float = None) -> bool:
    """Rejects (and logs) a price that jumps implausibly far from the last
    stored value for this symbol, instead of writing it and contaminating
    future training/inference. Returns True if it was stored."""
    threshold = max_relative_jump if max_relative_jump is not None else config.MAX_RELATIVE_PRICE_JUMP
    recent = get_recent_prices(symbol, limit=1)
    if not sanitize.is_plausible_next_price(recent, price, threshold):
        logger.warning(
            "Rejected implausible price for %s: %.2f -> %.2f (>%.0f%% jump) — not stored.",
            symbol, recent[-1] if recent else float("nan"), price, threshold * 100,
        )
        return False
    insert_snapshot(symbol, price, source, ts)
    return True


def get_recent_prices(symbol: str, limit: int) -> list[float]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT price FROM snapshots WHERE symbol = ? ORDER BY ts DESC LIMIT ?",
            (symbol, limit),
        ).fetchall()
    return [r["price"] for r in reversed(rows)]  # oldest -> newest


def get_snapshot_records(symbol: str, source: str = None, limit: int = 100000) -> list[dict]:
    query = "SELECT price, source, ts FROM snapshots WHERE symbol = ?"
    params = [symbol]
    if source is not None:
        query += " AND source = ?"
        params.append(source)
    query += " ORDER BY ts ASC, id ASC LIMIT ?"
    params.append(limit)
    with get_conn() as conn:
        rows = conn.execute(query, params).fetchall()
    return [{"price": r["price"], "source": r["source"], "ts": r["ts"]} for r in rows]


def get_history(symbol: str, limit: int = 200) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT price, ts FROM snapshots WHERE symbol = ? ORDER BY ts DESC LIMIT ?",
            (symbol, limit),
        ).fetchall()
    return [{"price": r["price"], "ts": r["ts"]} for r in reversed(rows)]


def count_snapshots(symbol: str) -> int:
    with get_conn() as conn:
        row = conn.execute("SELECT COUNT(*) AS c FROM snapshots WHERE symbol = ?", (symbol,)).fetchone()
    return row["c"]


def insert_prediction(symbol: str, based_on_price: float, predicted_price: float, model_type: str,
                      created_at: str, data_source: str = "demo"):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO predictions (symbol, based_on_price, predicted_price, model_type, data_source, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (symbol, based_on_price, predicted_price, model_type, data_source, created_at),
        )


def get_prediction_history(symbol: str, limit: int = 200) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT based_on_price, predicted_price, model_type, data_source, created_at FROM predictions "
            "WHERE symbol = ? ORDER BY created_at DESC LIMIT ?",
            (symbol, limit),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


def upsert_symbol_directory(symbol_names: dict, ts: str):
    """symbol_names: {"NABIL": "Nabil Bank Limited", ...} (name may be missing/None)."""
    with get_conn() as conn:
        for symbol, name in symbol_names.items():
            conn.execute(
                "INSERT INTO symbol_directory (symbol, name, last_seen) VALUES (?, ?, ?) "
                "ON CONFLICT(symbol) DO UPDATE SET "
                "name = COALESCE(excluded.name, symbol_directory.name), last_seen = excluded.last_seen",
                (symbol, name, ts),
            )


def search_symbol_directory(query: str, limit: int = 20) -> list[dict]:
    with get_conn() as conn:
        if query:
            like = f"%{query.upper()}%"
            rows = conn.execute(
                "SELECT symbol, name FROM symbol_directory "
                "WHERE symbol LIKE ? OR UPPER(COALESCE(name, '')) LIKE ? "
                "ORDER BY (symbol = ?) DESC, symbol ASC LIMIT ?",
                (like, like, query.upper(), limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT symbol, name FROM symbol_directory ORDER BY symbol ASC LIMIT ?", (limit,)
            ).fetchall()
    return [dict(r) for r in rows]


def symbol_known(symbol: str) -> bool:
    with get_conn() as conn:
        row = conn.execute("SELECT 1 FROM symbol_directory WHERE symbol = ?", (symbol,)).fetchone()
    return row is not None


def count_symbol_directory() -> int:
    with get_conn() as conn:
        row = conn.execute("SELECT COUNT(*) AS c FROM symbol_directory").fetchone()
    return row["c"]


def list_symbol_directory(offset: int, limit: int) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT symbol, name FROM symbol_directory ORDER BY symbol ASC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
    return [dict(r) for r in rows]
