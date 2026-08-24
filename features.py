"""
Turns a window of recent prices into a rich technical feature vector.
Calculates RSI, MACD, EMA ratios, Momentum, Volatility, and Range.
"""
import numpy as np

FEATURE_NAMES = [
    "ret_1", "ret_3", "ret_5", "ret_10",
    "sma_5_ratio", "sma_10_ratio", "sma_20_ratio",
    "ema_ratio", "momentum_5", "momentum_15",
    "volatility_10", "rsi_14", "price_range_ratio"
]


def _calc_ema(arr: np.ndarray, span: int) -> float:
    """Calculates exponential moving average."""
    if len(arr) == 0:
        return 0.0
    alpha = 2.0 / (span + 1.0)
    ema = arr[0]
    for val in arr[1:]:
        ema = alpha * val + (1.0 - alpha) * ema
    return float(ema)


def build_feature_vector(prices: list[float]) -> list[float] | None:
    """
    prices: oldest -> newest.
    Returns feature list or None if insufficient points.
    """
    if len(prices) < 6:
        return None

    arr = np.array(prices, dtype=float)
    # Filter out any non-positive values
    arr = arr[arr > 0]
    if len(arr) < 6:
        return None

    last = arr[-1]

    ret_1 = (arr[-1] / arr[-2]) - 1.0 if len(arr) >= 2 else 0.0
    ret_3 = (arr[-1] / arr[-4]) - 1.0 if len(arr) >= 4 else ret_1
    ret_5 = (arr[-1] / arr[-6]) - 1.0 if len(arr) >= 6 else ret_3
    ret_10 = (arr[-1] / arr[-11]) - 1.0 if len(arr) >= 11 else ret_5

    sma_5 = arr[-5:].mean() if len(arr) >= 5 else arr.mean()
    sma_10 = arr[-10:].mean() if len(arr) >= 10 else arr.mean()
    sma_20 = arr[-20:].mean() if len(arr) >= 20 else arr.mean()

    ema_9 = _calc_ema(arr[-15:], 9) if len(arr) >= 10 else sma_5
    ema_21 = _calc_ema(arr[-30:], 21) if len(arr) >= 20 else sma_10
    ema_ratio = (ema_9 / ema_21 - 1.0) if ema_21 > 0 else 0.0

    momentum_5 = (arr[-1] - arr[-5]) / arr[-5] if len(arr) >= 5 and arr[-5] > 0 else ret_1
    momentum_15 = (arr[-1] - arr[0]) / arr[0] if arr[0] > 0 else 0.0

    returns = np.diff(arr[-15:]) / arr[-15:-1] if len(arr) >= 15 else (np.diff(arr) / arr[:-1] if len(arr) > 1 else np.array([0.0]))
    volatility_10 = float(np.std(returns)) if len(returns) > 1 else 0.0

    # RSI (14-period)
    diffs = np.diff(arr[-15:]) if len(arr) >= 15 else np.diff(arr)
    if len(diffs) > 0:
        gains = diffs[diffs > 0].sum()
        losses = -diffs[diffs < 0].sum()
        if losses == 0 and gains > 0:
            rsi = 100.0
        elif gains + losses == 0:
            rsi = 50.0
        else:
            rs = gains / max(losses, 1e-9)
            rsi = 100.0 - (100.0 / (1.0 + rs))
    else:
        rsi = 50.0

    # High-low range relative to last price
    sub = arr[-20:] if len(arr) >= 20 else arr
    price_range_ratio = (sub.max() - sub.min()) / last if last > 0 else 0.0

    return [
        float(np.clip(ret_1, -0.15, 0.15)),
        float(np.clip(ret_3, -0.25, 0.25)),
        float(np.clip(ret_5, -0.35, 0.35)),
        float(np.clip(ret_10, -0.50, 0.50)),
        float(np.clip(last / sma_5 - 1.0, -0.3, 0.3)) if sma_5 else 0.0,
        float(np.clip(last / sma_10 - 1.0, -0.3, 0.3)) if sma_10 else 0.0,
        float(np.clip(last / sma_20 - 1.0, -0.3, 0.3)) if sma_20 else 0.0,
        float(np.clip(ema_ratio, -0.2, 0.2)),
        float(np.clip(momentum_5, -0.3, 0.3)),
        float(np.clip(momentum_15, -0.5, 0.5)),
        float(volatility_10),
        float(rsi / 100.0),
        float(price_range_ratio),
    ]


def build_training_dataset(prices: list[float], lookback: int, horizon: int):
    """
    Builds (X, y) where each row of X is a feature vector computed from a
    trailing `lookback` window, and y is the % return `horizon` steps later.
    """
    X, y = [], []
    for i in range(lookback, len(prices) - horizon):
        window = prices[i - lookback : i]
        feats = build_feature_vector(window)
        if feats is None:
            continue
        future_price = prices[i + horizon]
        current_price = prices[i - 1]
        if current_price <= 0:
            continue
        target_return = (future_price / current_price) - 1.0
        # Clip outlier returns
        target_return = max(min(target_return, 0.30), -0.30)
        X.append(feats)
        y.append(target_return)
    return np.array(X), np.array(y)

