"""
Central configuration for the NEPSE predictor.
Change tracked symbols, timing, and model params here.
"""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# --- Symbols -----------------------------------------------------------
# The app tracks the ENTIRE market now (any symbol is searchable/trackable
# via /api/symbols and /api/quote/<symbol>) — nothing hardcoded. These are
# just used to pre-seed a new visitor's watchlist and for gen_sample_data.py.
INDEX_SYMBOL = "NEPSE_INDEX"
DEFAULT_WATCHLIST = ["NABIL", "EBL", "HIDCL"]
SEED_SYMBOLS_FOR_DEMO_DATA = ["NABIL", "NICA", "EBL", "HIDCL", "NHPC", "SBL", "NLIC", "NTC"]

# --- Market hours (Asia/Kathmandu) --------------------------------------
MARKET_TIMEZONE = "Asia/Kathmandu"
MARKET_OPEN_TIME = "11:00"
MARKET_CLOSE_TIME = "15:00"
# Monday=0 ... Sunday=6. NEPSE's trading week has changed before
# (Sun-Thu -> Mon-Fri) — verify on nepalstock.com and adjust if needed.
TRADING_WEEKDAYS = [0, 1, 2, 3, 4]  # Mon-Fri

# --- Data collection -----------------------------------------------------
POLL_INTERVAL_SECONDS = 60        # how often to pull a live snapshot (market open only)
DIRECTORY_REFRESH_SECONDS = 900   # how often to refresh prices/symbol list REGARDLESS
                                   # of market status, so "current price" stays populated
                                   # even when closed/weekend/holiday
LOOKBACK_WINDOW = 20              # snapshots used to build features
PREDICTION_HORIZON_STEPS = 5      # predict this many polls into the future
MIN_HISTORY_FOR_MODEL = 40        # rows needed before a trained model is used
MIN_EVALUATION_SAMPLES = 5        # minimum unseen rows for a reported backtest
MAX_RELATIVE_PRICE_JUMP = 0.30    # reject/truncate any single-step price change
                                   # bigger than this (30%) as implausible —
                                   # guards against parsing glitches and any
                                   # accidental mixing of real/synthetic data

# --- Storage ---------------------------------------------------------------
DB_PATH = os.path.join(BASE_DIR, "nepse.db")
HISTORICAL_DIR = os.path.join(BASE_DIR, "data", "historical")
MODEL_DIR = os.path.join(BASE_DIR, "models", "saved")

# --- Force demo/offline mode ------------------------------------------------
# Set to True to always use the synthetic data generator (useful for
# testing the app without hitting NEPSE's servers). Leave False to try
# the real feed first and fall back to demo automatically on failure.
FORCE_DEMO_MODE = os.environ.get("NEPSE_DEMO_MODE", "false").lower() == "true"
# Generated CSVs are demo data unless explicitly replaced with real exports.
HISTORICAL_DATA_SOURCE = os.environ.get("NEPSE_HISTORICAL_SOURCE", "demo").lower()
