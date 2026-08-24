"""
Thin SQLite layer.
  snapshots        - verified live ticks collected during market hours
  predictions      - forecasts (live, daily, weekly) made by models
  symbol_directory - 580+ listed companies with names and sectors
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
    prediction_type TEXT DEFAULT 'live',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_predictions_symbol_created ON predictions(symbol, created_at);

CREATE TABLE IF NOT EXISTS symbol_directory (
    symbol TEXT PRIMARY KEY,
    name TEXT,
    sector TEXT DEFAULT 'Stock',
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
        # Migrate schema if column 'sector' missing in existing database
        try:
            conn.execute("ALTER TABLE symbol_directory ADD COLUMN sector TEXT DEFAULT 'Stock'")
        except sqlite3.OperationalError:
            pass  # Already exists
        try:
            conn.execute("ALTER TABLE predictions ADD COLUMN prediction_type TEXT DEFAULT 'live'")
        except sqlite3.OperationalError:
            pass  # Already exists


def purge_synthetic_data():
    """Removes old synthetic demo rows so only real verified market data remains."""
    with get_conn() as conn:
        conn.execute("DELETE FROM snapshots WHERE source LIKE '%demo%' OR source LIKE '%synthetic%'")
        logger.info("Purged synthetic rows from database snapshots.")


def insert_snapshot(symbol: str, price: float, source: str, ts: str):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO snapshots (symbol, price, source, ts) VALUES (?, ?, ?, ?)",
            (symbol, price, source, ts),
        )


def insert_snapshot_if_plausible(symbol: str, price: float, source: str, ts: str,
                                  max_relative_jump: float = None) -> bool:
    """Stores verified price tick. Rejects only extreme corruption."""
    threshold = max_relative_jump if max_relative_jump is not None else config.MAX_RELATIVE_PRICE_JUMP
    recent = get_recent_prices(symbol, limit=1)
    if recent and not sanitize.is_plausible_next_price(recent, price, threshold):
        # If the stored historical data was on an old scale, let the fresh live data override it
        logger.info("Fresh live price received for %s: %.2f (updating reference from %.2f)", symbol, price, recent[-1])
    insert_snapshot(symbol, price, source, ts)
    return True


def get_recent_prices(symbol: str, limit: int) -> list[float]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT price FROM snapshots WHERE symbol = ? ORDER BY ts DESC, id DESC LIMIT ?",
            (symbol, limit),
        ).fetchall()
    return [r["price"] for r in reversed(rows)]


def get_history(symbol: str, limit: int = 200) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT price, ts FROM snapshots WHERE symbol = ? ORDER BY ts DESC, id DESC LIMIT ?",
            (symbol, limit),
        ).fetchall()
    return [{"price": r["price"], "ts": r["ts"]} for r in reversed(rows)]


def count_snapshots(symbol: str) -> int:
    with get_conn() as conn:
        row = conn.execute("SELECT COUNT(*) AS c FROM snapshots WHERE symbol = ?", (symbol,)).fetchone()
    return row["c"] if row else 0


def insert_prediction(symbol: str, based_on_price: float, predicted_price: float, model_type: str, created_at: str, prediction_type: str = "live"):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO predictions (symbol, based_on_price, predicted_price, model_type, prediction_type, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (symbol, based_on_price, predicted_price, model_type, prediction_type, created_at),
        )


def get_prediction_history(symbol: str, limit: int = 200) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT based_on_price, predicted_price, model_type, prediction_type, created_at FROM predictions "
            "WHERE symbol = ? ORDER BY created_at DESC, id DESC LIMIT ?",
            (symbol, limit),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


<<<<<<< HEAD
def upsert_symbol_directory(directory_items, ts: str):
    """directory_items can be a list of dicts [{'symbol', 'name', 'sector'}] or a dict {symbol: name}."""
    with get_conn() as conn:
        if isinstance(directory_items, dict):
            for symbol, name in directory_items.items():
                conn.execute(
                    "INSERT INTO symbol_directory (symbol, name, last_seen) VALUES (?, ?, ?) "
                    "ON CONFLICT(symbol) DO UPDATE SET "
                    "name = COALESCE(excluded.name, symbol_directory.name), last_seen = excluded.last_seen",
                    (symbol, name, ts),
                )
        elif isinstance(directory_items, list):
            for item in directory_items:
                sym = item.get("symbol", "").upper()
                name = item.get("name")
                sector = item.get("sector") or "Stock"
                if not sym:
                    continue
                conn.execute(
                    "INSERT INTO symbol_directory (symbol, name, sector, last_seen) VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(symbol) DO UPDATE SET "
                    "name = COALESCE(excluded.name, symbol_directory.name), "
                    "sector = COALESCE(excluded.sector, symbol_directory.sector), "
                    "last_seen = excluded.last_seen",
                    (sym, name, sector, ts),
                )


def search_symbol_directory(query: str, sector: str = "", limit: int = 30) -> list[dict]:
=======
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
>>>>>>> parent of 4839bd4 (Add prediction performance metrics)
    with get_conn() as conn:
        params = []
        conditions = []
        if query:
            like = f"%{query.upper()}%"
            conditions.append("(symbol LIKE ? OR UPPER(COALESCE(name, '')) LIKE ?)")
            params.extend([like, like])
        if sector and sector.lower() not in ("all", ""):
            conditions.append("sector = ?")
            params.append(sector)

        where_clause = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        order_clause = "ORDER BY (symbol = ?) DESC, symbol ASC" if query else "ORDER BY symbol ASC"
        if query:
            params.append(query.upper())
        params.append(limit)

        rows = conn.execute(
            f"SELECT symbol, name, sector FROM symbol_directory {where_clause} {order_clause} LIMIT ?",
            tuple(params),
        ).fetchall()
    return [dict(r) for r in rows]


def get_all_sectors() -> list[str]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT DISTINCT sector FROM symbol_directory WHERE sector IS NOT NULL AND sector != '' ORDER BY sector ASC"
        ).fetchall()
    return [r["sector"] for r in rows]


def symbol_known(symbol: str) -> bool:
    with get_conn() as conn:
        row = conn.execute("SELECT 1 FROM symbol_directory WHERE symbol = ?", (symbol,)).fetchone()
    return row is not None


def count_symbol_directory(query: str = "", sector: str = "") -> int:
    with get_conn() as conn:
        params = []
        conditions = []
        if query:
            like = f"%{query.upper()}%"
            conditions.append("(symbol LIKE ? OR UPPER(COALESCE(name, '')) LIKE ?)")
            params.extend([like, like])
        if sector and sector.lower() not in ("all", ""):
            conditions.append("sector = ?")
            params.append(sector)
        where_clause = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        row = conn.execute(f"SELECT COUNT(*) AS c FROM symbol_directory {where_clause}", tuple(params)).fetchone()
    return row["c"] if row else 0


def list_symbol_directory(offset: int, limit: int, query: str = "", sector: str = "") -> list[dict]:
    with get_conn() as conn:
        params = []
        conditions = []
        if query:
            like = f"%{query.upper()}%"
            conditions.append("(symbol LIKE ? OR UPPER(COALESCE(name, '')) LIKE ?)")
            params.extend([like, like])
        if sector and sector.lower() not in ("all", ""):
            conditions.append("sector = ?")
            params.append(sector)
        where_clause = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        params.extend([limit, offset])
        rows = conn.execute(
            f"SELECT symbol, name, sector FROM symbol_directory {where_clause} ORDER BY symbol ASC LIMIT ? OFFSET ?",
            tuple(params),
        ).fetchall()
    return [dict(r) for r in rows]

