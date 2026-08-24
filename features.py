"""
Turns a window of recent prices into a feature vector. Kept deliberately
simple (moving averages, momentum, volatility) so it works with limited
history and is easy to reason about / extend.
"""
import numpy as np

FEATURE_NAMES = ["ret_1", "ret_3", "ret_5", "sma_5_ratio", "sma_10_ratio", "sma_20_ratio", "momentum", "volatility", "rsi_14", "range_20"]


def build_feature_vector(prices: list[float]) -> list[float] | None:
    """
    prices: oldest -> newest, at least ~10 points recommended.
    Returns None if there isn't enough history yet.
    """
    if len(prices) < 6:
        return None

    arr = np.array(prices, dtype=float)
    last = arr[-1]

    ret_1 = (arr[-1] / arr[-2]) - 1 if len(arr) >= 2 else 0.0
    ret_3 = (arr[-1] / arr[-4]) - 1 if len(arr) >= 4 else ret_1
    ret_5 = (arr[-1] / arr[-6]) - 1 if len(arr) >= 6 else ret_3

    sma_5 = arr[-5:].mean() if len(arr) >= 5 else arr.mean()
    sma_10 = arr[-10:].mean() if len(arr) >= 10 else arr.mean()
    sma_20 = arr[-20:].mean() if len(arr) >= 20 else arr.mean()

    momentum = (arr[-1] - arr[0]) / arr[0] if arr[0] != 0 else 0.0

    returns = np.diff(arr) / arr[:-1]
    volatility = float(np.std(returns)) if len(returns) > 1 else 0.0
    changes = np.diff(arr[-15:])
    gains, losses = changes[changes > 0].sum(), -changes[changes < 0].sum()
    rsi = 100.0 if losses == 0 and gains > 0 else (50.0 if gains + losses == 0 else 100 - 100 / (1 + gains / losses))
    range_20 = (arr[-20:].max() - arr[-20:].min()) / last if len(arr) >= 20 and last else 0.0

    return [
        float(ret_1),
        float(ret_3),
        float(ret_5),
        float(last / sma_5 - 1) if sma_5 else 0.0,
        float(last / sma_10 - 1) if sma_10 else 0.0,
        float(last / sma_20 - 1) if sma_20 else 0.0,
        float(momentum),
        volatility,
        float(rsi / 100.0),
        float(range_20),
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
        if current_price == 0:
            continue
        target_return = (future_price / current_price) - 1
        X.append(feats)
        y.append(target_return)
    return np.array(X), np.array(y)
