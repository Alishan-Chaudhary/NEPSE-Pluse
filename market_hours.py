"""
Market-hours helpers. Everything is computed in Nepal time regardless of
what timezone the server runs in.
"""
from datetime import datetime, time as dtime
import pytz
import config

_TZ = pytz.timezone(config.MARKET_TIMEZONE)


def now_nepal() -> datetime:
    return datetime.now(_TZ)


def is_trading_day(dt: datetime = None) -> bool:
    dt = dt or now_nepal()
    return dt.weekday() in config.TRADING_WEEKDAYS
    # NOTE: this does not account for NEPSE public holidays (Dashain,
    # Tihar, etc). For full accuracy, plug in a holiday calendar here,
    # or rely on the live API's own "is_trading_day" endpoint when reachable.


def is_market_open(dt: datetime = None) -> bool:
    dt = dt or now_nepal()
    if not is_trading_day(dt):
        return False
    open_t = dtime.fromisoformat(config.MARKET_OPEN_TIME)
    close_t = dtime.fromisoformat(config.MARKET_CLOSE_TIME)
    return open_t <= dt.time() <= close_t


def market_status() -> dict:
    dt = now_nepal()
    return {
        "server_time_nepal": dt.isoformat(),
        "is_trading_day": is_trading_day(dt),
        "is_market_open": is_market_open(dt),
        "market_open_time": config.MARKET_OPEN_TIME,
        "market_close_time": config.MARKET_CLOSE_TIME,
    }
