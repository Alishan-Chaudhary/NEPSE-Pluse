"""Direct adapters for the live NEPSE market data used by the application.

The old ``nepse-scraper`` dependency silently fell back to generated prices when
it broke. That is unacceptable in a market screen: this client never invents a
quote. A failed request returns ``None`` and callers show the last stored quote
as stale instead.
"""
import logging
import re
import time
from datetime import datetime, timezone

import requests

logger = logging.getLogger("nepse_client")
INDEX_SYMBOL = "NEPSE_INDEX"
LIVE_STOCK_URL = "https://www.nepalipaisa.com/api/GetStockLive"
LIVE_INDEX_URL = "https://www.nepalipaisa.com/api/GetIndexLive"
DIRECTORY_URL = "https://merolagani.com/CompanyList.aspx"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
    "Accept": "application/json, text/javascript, */*; q=0.01",
}


class NepseClient:
    """Cached direct client. A bulk request shares one recent snapshot."""
    CACHE_SECONDS = 8
    DIRECTORY_CACHE_SECONDS = 6 * 60 * 60

    def __init__(self, force_demo: bool = False):
        self._snapshot = None
        self._snapshot_at = 0.0
        self._directory = None
        self._directory_at = 0.0
        if force_demo:
            logger.warning("NEPSE_DEMO_MODE is ignored: generated market prices are disabled.")

    def get_full_market_snapshot(self, force_refresh: bool = False):
        if self._snapshot and not force_refresh and time.monotonic() - self._snapshot_at < self.CACHE_SECONDS:
            return self._snapshot
        try:
            stocks_response = requests.get(LIVE_STOCK_URL, headers=HEADERS, timeout=20)
            index_response = requests.get(LIVE_INDEX_URL, headers=HEADERS, timeout=20)
            stocks_response.raise_for_status()
            index_response.raise_for_status()
            stocks = stocks_response.json().get("result", {}).get("stocks", [])
            indices = index_response.json().get("result", [])
            if not isinstance(stocks, list) or not stocks:
                raise ValueError("live stock feed contained no stocks")
            index = next((x for x in indices if str(x.get("indexName", "")).lower() == "nepse"), None)
            if not index:
                raise ValueError("NEPSE index absent from live index feed")

            names = {INDEX_SYMBOL: "NEPSE Index (overall market)"}
            result = {
                "_source": "Nepali Paisa live market feed",
                "_is_live": True,
                "_timestamp": index.get("asOfDate") or datetime.now(timezone.utc).isoformat(),
                "_market": index,
                "_names": names,
                INDEX_SYMBOL: float(index["indexValue"]),
            }
            for row in stocks:
                symbol = str(row.get("stockSymbol") or "").strip().upper()
                # This is last-traded price during trading and official close after it.
                price = row.get("closingPrice")
                if symbol and price is not None:
                    result[symbol] = float(price)
                    names[symbol] = str(row.get("companyName") or symbol).strip()
            if len(result) <= 5:
                raise ValueError("live stock feed had no usable prices")
            self._snapshot, self._snapshot_at = result, time.monotonic()
            return result
        except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
            logger.warning("Live NEPSE market request failed: %s", exc)
            return None

    def get_symbol_directory(self, force_refresh: bool = False) -> dict:
        """All directory securities, including those with no trade today."""
        if self._directory and not force_refresh and time.monotonic() - self._directory_at < self.DIRECTORY_CACHE_SECONDS:
            return self._directory
        try:
            response = requests.get(DIRECTORY_URL, headers={**HEADERS, "Referer": "https://merolagani.com/"}, timeout=30)
            response.raise_for_status()
            pattern = re.compile(
                r"CompanyDetail\.aspx\?symbol=([A-Z0-9]+)[^>]*>[^<]*</a>\s*</td>\s*<td[^>]*>\s*([^<]+?)\s*</td>", re.I
            )
            directory = {symbol.upper(): re.sub(r"\s+", " ", name).strip() for symbol, name in pattern.findall(response.text)}
            if len(directory) < 300:
                raise ValueError(f"directory parser only found {len(directory)} symbols")
            self._directory, self._directory_at = directory, time.monotonic()
            return directory
        except (requests.RequestException, ValueError) as exc:
            logger.warning("NEPSE directory request failed: %s", exc)
            return self._directory or {}

    def debug_raw(self):
        snapshot = self.get_full_market_snapshot(force_refresh=True)
        return {"live_snapshot_symbols": len(snapshot or {}), "directory_symbols": len(self.get_symbol_directory())}


_singleton = None


def get_client(force_demo: bool = False) -> NepseClient:
    global _singleton
    if _singleton is None:
        _singleton = NepseClient(force_demo=force_demo)
    return _singleton
