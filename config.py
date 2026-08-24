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
# In Python datetime: Monday=0, Tuesday=1, Wednesday=2, Thursday=3, Friday=4, Saturday=5, Sunday=6.
# Nepal Stock Exchange (NEPSE) operates Sunday through Thursday:
TRADING_WEEKDAYS = [6, 0, 1, 2, 3]  # Sun, Mon, Tue, Wed, Thu

# --- Data collection -----------------------------------------------------
POLL_INTERVAL_SECONDS = 30        # how often to pull a live snapshot (market open only)
DIRECTORY_REFRESH_SECONDS = 300   # how often to refresh prices/symbol list REGARDLESS
                                   # of market status, so "current price" stays populated
                                   # even when closed/weekend/holiday
LOOKBACK_WINDOW = 20              # snapshots used to build features
PREDICTION_HORIZON_STEPS = 5      # predict this many polls into the future
MIN_HISTORY_FOR_MODEL = 20        # rows needed before a trained model is used
MAX_RELATIVE_PRICE_JUMP = 0.50    # reject/truncate any single-step price change

# --- Storage ---------------------------------------------------------------
DB_PATH = os.path.join(BASE_DIR, "nepse.db")
HISTORICAL_DIR = os.path.join(BASE_DIR, "data", "historical")
MODEL_DIR = os.path.join(BASE_DIR, "models", "saved")

# --- Force demo/offline mode ------------------------------------------------
FORCE_DEMO_MODE = os.environ.get("NEPSE_DEMO_MODE", "false").lower() == "true"

