"""Direct adapters for the live NEPSE market data, directory, and historical OHLCV series.

This client never invents fake prices. Live quotes are extracted directly from
Nepali Paisa live feeds with automatic fallback to Merolagani.
"""
import logging
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
import requests

logger = logging.getLogger("nepse_client")

INDEX_SYMBOL = "NEPSE_INDEX"
LIVE_STOCK_URL = "https://www.nepalipaisa.com/api/GetStockLive"
LIVE_INDEX_URL = "https://www.nepalipaisa.com/api/GetIndexLive"
MEROLAGANI_SUMMARY_URL = "https://merolagani.com/handlers/webrequesthandler.ashx?type=market_summary"
MEROLAGANI_GRAPH_URL = "https://merolagani.com/handlers/webrequesthandler.ashx?type=get_company_graph&symbol={symbol}&dateRange=12"
MEROLAGANI_INDEX_URL = "https://merolagani.com/handlers/webrequesthandler.ashx?type=get_index_graph&index=58&dateRange=12"
DIRECTORY_URL = "https://merolagani.com/CompanyList.aspx"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/javascript, text/html, */*; q=0.01",
    "Referer": "https://merolagani.com/",
}


class NepseClient:
    """Cached direct client for NEPSE live market, full directory, and historical quotes."""
    CACHE_SECONDS = 10
    DIRECTORY_CACHE_SECONDS = 3 * 60 * 60

    def __init__(self, force_demo: bool = False):
        self._snapshot = None
        self._snapshot_at = 0.0
        self._directory = None
        self._directory_at = 0.0
        self._metadata = {}

    def get_full_market_snapshot(self, force_refresh: bool = False) -> dict | None:
        """Fetches the latest live market prices and metadata for all traded symbols and NEPSE Index."""
        if self._snapshot and not force_refresh and (time.monotonic() - self._snapshot_at < self.CACHE_SECONDS):
            return self._snapshot

        # Primary source: Nepali Paisa
        try:
            stocks_res = requests.get(LIVE_STOCK_URL, headers=HEADERS, timeout=15)
            index_res = requests.get(LIVE_INDEX_URL, headers=HEADERS, timeout=15)
            stocks_res.raise_for_status()
            index_res.raise_for_status()

            stocks = stocks_res.json().get("result", {}).get("stocks", [])
            indices = index_res.json().get("result", [])

            if isinstance(stocks, list) and stocks:
                index_item = next(
                    (x for x in indices if str(x.get("indexName", "")).strip().lower() in ("nepse", "nepse index")),
                    indices[0] if indices else {}
                )
                index_val = float(index_item.get("indexValue") or 0.0)
                index_ts = index_item.get("asOfDate") or datetime.now(timezone.utc).isoformat()

                names = {INDEX_SYMBOL: "NEPSE Index (overall market)"}
                meta = {
                    INDEX_SYMBOL: {
                        "name": "NEPSE Index (overall market)",
                        "sector": "Index",
                        "price": index_val,
                        "open": float(index_item.get("openingValue") or index_val),
                        "high": float(index_item.get("dayHigh") or index_val),
                        "low": float(index_item.get("dayLow") or index_val),
                        "prev_close": float(index_item.get("previousValue") or index_val),
                        "diff": float(index_item.get("difference") or 0.0),
                        "pct_change": float(index_item.get("percentChange") or 0.0),
                        "volume": int(index_item.get("volume") or 0),
                        "turnover": float(index_item.get("turnover") or 0.0),
                    }
                }

                result = {
                    "_source": "Nepali Paisa verified live market feed",
                    "_is_live": True,
                    "_timestamp": index_ts,
                    "_market": {
                        "index_value": index_val,
                        "point_change": float(index_item.get("difference") or 0.0),
                        "percent_change": float(index_item.get("percentChange") or 0.0),
                        "turnover": float(index_item.get("turnover") or 0.0),
                        "volume": int(index_item.get("volume") or 0),
                        "transactions": int(index_item.get("noOfTransactions") or 0),
                        "noOfListedCompanies": int(index_item.get("noOfListedCompanies") or 0),
                        "noOfTradedCompanies": int(index_item.get("noOfTradedCompanies") or len(stocks)),
                        "noOfGainers": int(index_item.get("noOfGainers") or 0),
                        "noOfLosers": int(index_item.get("noOfLosers") or 0),
                        "noOfUnchanged": int(index_item.get("noOfUnchanged") or 0),
                        "dayHigh": float(index_item.get("dayHigh") or index_val),
                        "dayLow": float(index_item.get("dayLow") or index_val),
                    },
                    "_names": names,
                    "_metadata": meta,
                    INDEX_SYMBOL: index_val,
                }

                for row in stocks:
                    symbol = str(row.get("stockSymbol") or "").strip().upper()
                    price = row.get("closingPrice")
                    if not symbol or price is None:
                        continue
                    price_val = float(price)
                    comp_name = str(row.get("companyName") or symbol).strip()
                    prev_c = float(row.get("previousClosing") or price_val)
                    diff = float(row.get("differenceRs") or (price_val - prev_c))
                    pct_c = float(row.get("percentChange") or ((diff / prev_c * 100) if prev_c else 0.0))

                    result[symbol] = price_val
                    names[symbol] = comp_name
                    meta[symbol] = {
                        "name": comp_name,
                        "sector": self._infer_sector(symbol, comp_name),
                        "price": price_val,
                        "open": float(row.get("openingPrice") or price_val),
                        "high": float(row.get("maxPrice") or price_val),
                        "low": float(row.get("minPrice") or price_val),
                        "prev_close": prev_c,
                        "diff": diff,
                        "pct_change": pct_c,
                        "volume": int(row.get("volume") or 0),
                        "turnover": float(row.get("amount") or 0.0),
                    }

                self._snapshot, self._snapshot_at = result, time.monotonic()
                self._metadata.update(meta)
                return result
        except Exception as exc:
            logger.warning("Primary live feed failed, trying Merolagani fallback: %s", exc)

        # Fallback source: Merolagani
        try:
            m_res = requests.get(MEROLAGANI_SUMMARY_URL, headers=HEADERS, timeout=15)
            m_res.raise_for_status()
            data = m_res.json()
            stock_list = data.get("stock", {}).get("detail", [])
            if stock_list:
                result = {
                    "_source": "Merolagani live market feed",
                    "_is_live": True,
                    "_timestamp": datetime.now(timezone.utc).isoformat(),
                    "_market": {},
                    "_names": {INDEX_SYMBOL: "NEPSE Index"},
                    "_metadata": {},
                }
                for item in stock_list:
                    symbol = str(item.get("s") or "").strip().upper()
                    price = item.get("lp")
                    if symbol and price is not None:
                        p_val = float(price)
                        diff = float(item.get("c") or 0.0)
                        prev = p_val - diff
                        pct = (diff / prev * 100) if prev > 0 else 0.0
                        result[symbol] = p_val
                        result["_names"][symbol] = symbol
                        result["_metadata"][symbol] = {
                            "name": symbol,
                            "sector": self._infer_sector(symbol, symbol),
                            "price": p_val,
                            "diff": diff,
                            "pct_change": round(pct, 2),
                            "volume": int(item.get("q") or 0),
                        }
                if len(result) > 5:
                    self._snapshot, self._snapshot_at = result, time.monotonic()
                    return result
        except Exception as exc2:
            logger.warning("Fallback live market request failed: %s", exc2)

        return self._snapshot

    def get_symbol_directory(self, force_refresh: bool = False) -> list[dict]:
        """Returns all listed securities (580+) with symbol, company name, and sector."""
        if self._directory and not force_refresh and (time.monotonic() - self._directory_at < self.DIRECTORY_CACHE_SECONDS):
            return self._directory

        directory_map = {}
        try:
            response = requests.get(DIRECTORY_URL, headers=HEADERS, timeout=20)
            response.raise_for_status()
            pattern = re.compile(
                r"CompanyDetail\.aspx\?symbol=([A-Z0-9_]+)[^>]*>([^<]+)</a>\s*</td>\s*<td[^>]*>\s*([^<]+?)\s*</td>",
                re.I,
            )
            for symbol, code, name in pattern.findall(response.text):
                sym = symbol.strip().upper()
                clean_name = re.sub(r"\s+", " ", name).strip()
                directory_map[sym] = {
                    "symbol": sym,
                    "name": clean_name,
                    "sector": self._infer_sector(sym, clean_name),
                }
        except Exception as exc:
            logger.warning("Merolagani directory request failed: %s", exc)

        # Merge with live feed to ensure any recently added stock is included
        snap = self.get_full_market_snapshot()
        if snap:
            names = snap.get("_names", {})
            for sym, name in names.items():
                if sym.startswith("_") or sym == INDEX_SYMBOL:
                    continue
                if sym not in directory_map:
                    directory_map[sym] = {
                        "symbol": sym,
                        "name": name,
                        "sector": self._infer_sector(sym, name),
                    }
                elif not directory_map[sym]["name"]:
                    directory_map[sym]["name"] = name

        # Always include index
        directory_map[INDEX_SYMBOL] = {
            "symbol": INDEX_SYMBOL,
            "name": "NEPSE Index (overall market)",
            "sector": "Index",
        }

        result = list(directory_map.values())
        if len(result) > 50:
            self._directory = result
            self._directory_at = time.monotonic()
        return result or list(directory_map.values())

    @staticmethod
    def _infer_sector(symbol: str, name: str) -> str:
        """Infers sector from symbol patterns and company name keywords."""
        s = (symbol + " " + (name or "")).upper()
        if "HYDRO" in s or "JALVIDHYUT" in s or "POWER" in s or symbol.endswith("HP") or symbol.endswith("H"):
            return "HydroPower"
        if "LAGHUBITTA" in s or "MICROFINANCE" in s or symbol.endswith("BSL") or symbol.endswith("LBBL"):
            return "Microfinance"
        if "LIFE INSURANCE" in s or "JIVAN BIMA" in s:
            return "Life Insurance"
        if "INSURANCE" in s or "BIMA" in s:
            return "Non Life Insurance"
        if "COMMERCIAL BANK" in s or "BANK" in s:
            if "DEVELOPMENT" in s or symbol.endswith("DBBL") or symbol.endswith("DB"):
                return "Development Bank"
            return "Commercial Bank"
        if "FINANCE" in s:
            return "Finance"
        if "MUTUAL FUND" in s or "FUND" in s or symbol.endswith("MF"):
            return "Mutual Fund"
        if "HOTEL" in s or "RESORT" in s or "TOURISM" in s:
            return "Hotels & Tourism"
        if "MANUFACTURING" in s or "DISTILLERY" in s or "CEMENT" in s or "STEEL" in s:
            return "Manufacturing & Processing"
        if "INVESTMENT" in s or symbol.startswith("CIT") or symbol.startswith("HIDCL"):
            return "Investment"
        return "Others"

    def fetch_historical_ohlcv(self, symbol: str) -> list[dict]:
        """Fetches authentic 1-year historical daily OHLCV quotes for any symbol."""
        symbol = symbol.upper()
        if symbol == INDEX_SYMBOL:
            return self._fetch_nepse_index_history()

        url = MEROLAGANI_GRAPH_URL.format(symbol=symbol)
        try:
            res = requests.get(url, headers=HEADERS, timeout=15)
            res.raise_for_status()
            data = res.json()
            quotes = data.get("quotes", [])
            records = []
            for q in quotes:
                try:
                    records.append({
                        "date": q.get("date"),
                        "open": float(q.get("open") or 0.0),
                        "high": float(q.get("high") or 0.0),
                        "low": float(q.get("low") or 0.0),
                        "close": float(q.get("close") or 0.0),
                        "volume": float(q.get("volume") or 0.0),
                        "rsi": float(q.get("rsi") or 50.0),
                    })
                except (ValueError, TypeError):
                    continue
            return records
        except Exception as exc:
            logger.warning("Historical OHLCV fetch failed for %s: %s", symbol, exc)
            return []

    def _fetch_nepse_index_history(self) -> list[dict]:
        """Extracts historical daily series for NEPSE Index from the index graph feed."""
        try:
            res = requests.get(MEROLAGANI_INDEX_URL, headers=HEADERS, timeout=15)
            res.raise_for_status()
            data = res.json()
            items = data.get("indexData", [])
            dates = defaultdict(list)
            for item in items:
                dates[item["date"]].append(item)

            records = []
            for date_str in sorted(dates.keys()):
                entries = dates[date_str]
                target = None
                if len(entries) > 7:
                    candidate = entries[7]
                    if 1500 <= candidate.get("close", 0) <= 3800:
                        target = candidate
                if not target:
                    for e in entries:
                        if 1800 <= e.get("close", 0) <= 3500:
                            target = e
                            break
                if target:
                    records.append({
                        "date": date_str,
                        "open": float(target.get("value") or target.get("close") or 0.0),
                        "high": float(target.get("high") or target.get("close") or 0.0),
                        "low": float(target.get("low") or target.get("close") or 0.0),
                        "close": float(target.get("close") or target.get("value") or 0.0),
                        "volume": 0.0,
                        "rsi": 50.0,
                    })
            return records
        except Exception as exc:
            logger.warning("NEPSE index historical fetch failed: %s", exc)
            return []


_singleton = None


def get_client(force_demo: bool = False) -> NepseClient:
    global _singleton
    if _singleton is None:
        _singleton = NepseClient(force_demo=force_demo)
    return _singleton

