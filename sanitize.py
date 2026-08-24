"""
Guards against the exact bug class that causes wildly wrong predictions:
a price series that silently splices together two different data
regimes (e.g. synthetic seed data + real live data, or demo-mode
fallback + real data, or a one-off bad API parse). Even though the
model's features are ratio-based, a single huge unexplained jump in the
training window teaches it nonsense, and an unfiltered baseline can
extrapolate straight off a single bad point.
"""

DEFAULT_MAX_RELATIVE_JUMP = 0.30  # 30% — generous vs. real intraday moves under
                                    # typical exchange circuit-breaker limits, but
                                    # well below a synthetic/real scale mismatch


def sanitize_price_series(prices: list[float], max_relative_jump: float = DEFAULT_MAX_RELATIVE_JUMP) -> list[float]:
    """
    If the series contains an implausibly large single-step jump anywhere,
    keep only the most recent contiguous run after the LAST such jump.
    This is what prevents old synthetic seed data (or a stretch of bad
    demo-mode fallback data) from contaminating training/inference even
    if it's already sitting in the database or historical CSV.
    """
    if len(prices) < 2:
        return prices
    last_break = 0
    for i in range(1, len(prices)):
        prev = prices[i - 1]
        if prev <= 0:
            continue
        change = abs(prices[i] - prev) / prev
        if change > max_relative_jump:
            last_break = i
    return prices[last_break:]


def is_plausible_next_price(symbol_recent_prices: list[float], new_price: float,
                             max_relative_jump: float = DEFAULT_MAX_RELATIVE_JUMP) -> bool:
    """Used right before writing a freshly-fetched price to storage, so a bad
    API parse (or a stray demo-mode fallback tick) never gets persisted
    alongside good data in the first place."""
    if not symbol_recent_prices:
        return True  # nothing to compare against yet — accept it
    ref = symbol_recent_prices[-1]
    if ref <= 0:
        return True
    return abs(new_price - ref) / ref <= max_relative_jump
