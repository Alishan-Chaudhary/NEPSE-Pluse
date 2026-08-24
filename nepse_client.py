"""
Wrapper around the unofficial `nepse-scraper` package, with a synthetic
fallback so the rest of the app always has data to work with.

NEPSE has no official public API. This library reverse-engineers the
website's internal endpoints, which occasionally change shape. If live
calls start failing after a NEPSE site update, inspect the raw response
(see `debug_raw()` below) and adjust `_parse_today_prices` /
`_parse_index_value` accordingly — the rest of the app doesn't care
where the numbers come from.
"""
import logging
import random
from datetime import datetime

logger = logging.getLogger("nepse_client")

try:
    from nepse_scraper import Request_module
    _LIB_AVAILABLE = True
except ImportError:
    _LIB_AVAILABLE = False

INDEX_SYMBOL = "NEPSE_INDEX"

# A broad-ish synthetic universe so "search any stock" is meaningful even
# in demo mode / before you've connected to the real feed. Real mode
# ignores this entirely and pulls NEPSE's actual live symbol list.
DEMO_UNIVERSE = {
    "NABIL": ("Nabil Bank Limited", 1180.0),
    "NICA": ("NIC Asia Bank Limited", 620.0),
    "EBL": ("Everest Bank Limited", 780.0),
    "SBL": ("Siddhartha Bank Limited", 410.0),
    "HBL": ("Himalayan Bank Limited", 520.0),
    "SCB": ("Standard Chartered Bank Nepal", 590.0),
    "NIMB": ("Nepal Investment Mega Bank", 330.0),
    "PCBL": ("Prime Commercial Bank", 280.0),
    "KBL": ("Kumari Bank Limited", 250.0),
    "GBIME": ("Global IME Bank", 270.0),
    "SANIMA": ("Sanima Bank Limited", 400.0),
    "PRVU": ("Prabhu Bank Limited", 260.0),
    "ADBL": ("Agricultural Development Bank", 350.0),
    "HIDCL": ("Hydroelectricity Investment & Dev. Co.", 310.0),
    "NHPC": ("National Hydro Power Company", 45.0),
    "CHCL": ("Chilime Hydropower Company", 480.0),
    "UPPER": ("Upper Tamakoshi Hydropower", 350.0),
    "AKPL": ("Arun Kabeli Power Limited", 300.0),
    "BPCL": ("Butwal Power Company Limited", 240.0),
    "RHPL": ("Radhi Hydropower Limited", 280.0),
    "NLIC": ("Nepal Life Insurance Company", 950.0),
    "LICN": ("Life Insurance Corp. Nepal", 780.0),
    "ALICL": ("Asian Life Insurance Company", 620.0),
    "NLG": ("Neco Insurance", 750.0),
    "SICL": ("Shikhar Insurance Company", 680.0),
    "NTC": ("Nepal Telecom", 950.0),
    "UNL": ("Unilever Nepal Limited", 22000.0),
    "CIT": ("Citizen Investment Trust", 3200.0),
    "CBBL": ("Chhimek Laghubitta Bittiya Sanstha", 1400.0),
    "SKBBL": ("Swabalamban Laghubitta Bikas Bank", 900.0),
}


class NepseClient:
    MAX_CONSECUTIVE_FAILURES = 5  # after this many failed live calls in a row,
                                    # switch to demo mode PERMANENTLY for this run
                                    # rather than alternating real/synthetic data

    def __init__(self, force_demo: bool = False):
        self.demo_mode = force_demo or not _LIB_AVAILABLE
        self._client = None
        self._consecutive_failures = 0
        self._demo_state = {sym: info[1] for sym, info in DEMO_UNIVERSE.items()}
        self._demo_state[INDEX_SYMBOL] = 2650.0

        if not self.demo_mode:
            try:
                self._client = Request_module()
            except Exception as e:  # library init can fail (SSL, network)
                logger.warning("Could not init nepse_scraper client (%s); using demo mode.", e)
                self.demo_mode = True

    # -- public API ----------------------------------------------------

    def get_full_market_snapshot(self):
        """
        Returns {"SYMBOL": price, ..., "_timestamp": iso str, "_source": "live"|"demo",
        "_names": {"SYMBOL": "Company Name", ...}}, or None if a live fetch failed
        and we haven't (yet) permanently fallen back to demo mode.

        IMPORTANT: this never silently substitutes synthetic data into an
        otherwise-real session. A transient failure returns None so the
        caller just skips that tick (keeping previously-stored real data
        intact) instead of writing a differently-scaled synthetic price
        into the same history. Only after MAX_CONSECUTIVE_FAILURES in a
        row does the client permanently switch to demo mode, so from
        that point on the data is at least internally consistent.
        """
        if self.demo_mode:
            return self._get_demo_snapshot()
        try:
            result = self._get_real_snapshot()
            self._consecutive_failures = 0
            return result
        except Exception as e:
            self._consecutive_failures += 1
            logger.warning("Live NEPSE fetch failed (%s) [%d consecutive failure(s)]",
                            e, self._consecutive_failures)
            if self._consecutive_failures >= self.MAX_CONSECUTIVE_FAILURES:
                logger.warning(
                    "Live feed has failed %d times in a row — switching to demo mode "
                    "for the rest of this run so data stays internally consistent. "
                    "Restart the app once the live feed / parser is fixed.",
                    self._consecutive_failures,
                )
                self.demo_mode = True
                return self._get_demo_snapshot()
            return None

    def is_trading_day(self) -> bool:
        if not self.demo_mode:
            try:
                result = self._client.is_trading_day()
                if isinstance(result, dict) and "isTodayTradingDay" in result:
                    return bool(result["isTodayTradingDay"])
                if isinstance(result, bool):
                    return result
            except Exception as e:
                logger.warning("is_trading_day() failed (%s).", e)
        return None  # caller falls back to calendar-based check

    def debug_raw(self) -> dict:
        """Dump raw responses so you can see the current field names NEPSE uses."""
        if self.demo_mode:
            return {"note": "client is in demo mode, nothing to inspect"}
        out = {}
        for name in ("get_today_price", "get_head_indices", "get_market_summary"):
            try:
                out[name] = getattr(self._client, name)()
            except Exception as e:
                out[name] = f"ERROR: {e}"
        return out

    # -- internals -------------------------------------------------------

    def _get_real_snapshot(self) -> dict:
        result = {"_timestamp": datetime.utcnow().isoformat(), "_source": "live", "_names": {}}

        indices = self._client.get_head_indices()
        result[INDEX_SYMBOL] = self._parse_index_value(indices)

        today_prices = self._client.get_today_price()
        price_map, name_map = self._parse_today_prices(today_prices)
        for sym, price in price_map.items():
            result[sym] = price
        result["_names"] = name_map

        if len(price_map) == 0:
            raise ValueError("Parsed 0 symbols from live response — API shape may have changed")
        return result

    @staticmethod
    def _parse_index_value(raw) -> float:
        # Typical nepse_scraper shape: [{"index": "NEPSE Index", "currentValue": 2650.5, ...}, ...]
        items = raw.get("content", raw) if isinstance(raw, dict) else raw
        for item in items:
            name = str(item.get("index", "")).lower()
            if "nepse" in name and "index" in name:
                return float(item.get("currentValue") or item.get("current_value"))
        raise ValueError("NEPSE Index not found in get_head_indices() response")

    @staticmethod
    def _parse_today_prices(raw):
        # Typical shape: {"content": [{"symbol": "NABIL", "securityName": "Nabil Bank Ltd.",
        #                               "lastTradedPrice": 1180.0, ...}, ...]}
        items = raw.get("content", raw) if isinstance(raw, dict) else raw
        prices, names = {}, {}
        for item in items:
            sym = item.get("symbol")
            price = item.get("lastTradedPrice") or item.get("closingPrice")
            name = item.get("securityName") or item.get("companyName") or item.get("security_name")
            if sym and price is not None:
                prices[sym] = float(price)
                if name:
                    names[sym] = name
        return prices, names

    def _get_demo_snapshot(self) -> dict:
        result = {"_timestamp": datetime.utcnow().isoformat(), "_source": "demo",
                  "_names": {sym: info[0] for sym, info in DEMO_UNIVERSE.items()}}
        for sym in [INDEX_SYMBOL] + list(DEMO_UNIVERSE.keys()):
            base = self._demo_state.get(sym, 100.0)
            anchor = DEMO_UNIVERSE.get(sym, (None, 2650.0))[1] if sym != INDEX_SYMBOL else 2650.0
            drift = (anchor - base) * 0.01
            pct_move = random.gauss(0, 0.0018) + drift / max(base, 1e-6)
            new_price = round(base * (1 + pct_move), 2)
            self._demo_state[sym] = new_price
            result[sym] = new_price
        return result


_singleton = None


def get_client(force_demo: bool = False) -> NepseClient:
    """Shared client instance — scheduler.py and quotes.py both use this
    instead of each creating their own, so there's exactly one live/demo
    state (and one consecutive-failure counter) per run, not two that can
    drift apart from each other."""
    global _singleton
    if _singleton is None:
        _singleton = NepseClient(force_demo=force_demo)
    return _singleton
