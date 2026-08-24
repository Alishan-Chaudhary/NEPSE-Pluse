"""
One model per symbol. Predicts the % return N steps ahead from the
current feature vector; the app converts that back to a price.

Uses a GradientBoostingRegressor by default — robust on small/medium
tabular data and doesn't need a GPU. Swap in something heavier (LSTM,
etc.) later by keeping the same save/load/predict interface.

When no trained model exists yet (or too little history), falls back to
a naive baseline (last price, i.e. "no change") so the API always has
something sensible to return, clearly labeled as such.
"""
import os
import joblib
import numpy as np
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.metrics import mean_absolute_error

import config
import features
import sanitize


class SymbolModel:
    def __init__(self, symbol: str):
        self.symbol = symbol
        self.model = None
        self.trained = False
        self._path = os.path.join(config.MODEL_DIR, f"{symbol}.joblib")
        self._try_load()

    def _try_load(self):
        if os.path.exists(self._path):
            try:
                payload = joblib.load(self._path)
                # Older files used six features. Reject them safely so a model
                # is never asked to predict with a mismatched feature vector.
                if isinstance(payload, dict) and payload.get("feature_count") == len(features.FEATURE_NAMES):
                    self.model = payload["model"]
                    self.trained = True
            except Exception:
                self.trained = False

    def train(self, prices: list[float]) -> dict:
        prices = sanitize.sanitize_price_series(prices, config.MAX_RELATIVE_PRICE_JUMP)
        X, y = features.build_training_dataset(
            prices, config.LOOKBACK_WINDOW, config.PREDICTION_HORIZON_STEPS
        )
        if len(X) < 20:
            return {"symbol": self.symbol, "status": "skipped", "reason": f"only {len(X)} training rows"}

        split = int(len(X) * 0.85)
        X_train, X_test = X[:split], X[split:]
        y_train, y_test = y[:split], y[split:]

        # Extra Trees handles non-linear technical features well, is resistant
        # to noisy daily returns, and requires no scaling. Data remains split
        # chronologically, never randomly shuffled into the future.
        model = ExtraTreesRegressor(
            n_estimators=400, min_samples_leaf=2, max_features=0.85,
            random_state=42, n_jobs=-1,
        )
        model.fit(X_train, y_train)

        mae = None
        if len(X_test) > 0:
            preds = model.predict(X_test)
            mae = float(mean_absolute_error(y_test, preds))

        os.makedirs(config.MODEL_DIR, exist_ok=True)
        joblib.dump({"model": model, "feature_count": len(features.FEATURE_NAMES), "rows": len(X)}, self._path)
        self.model = model
        self.trained = True

        return {
            "symbol": self.symbol,
            "status": "trained",
            "rows": len(X),
            "test_mae_return": mae,
        }

    def predict_next_price(self, recent_prices: list[float]) -> dict:
        """
        Returns {"predicted_price": float, "model_type": "trained"|"baseline"}
        """
        recent_prices = sanitize.sanitize_price_series(recent_prices, config.MAX_RELATIVE_PRICE_JUMP)
        last_price = recent_prices[-1]

        if self.trained and len(recent_prices) >= config.LOOKBACK_WINDOW:
            feats = features.build_feature_vector(recent_prices[-config.LOOKBACK_WINDOW :])
            if feats is not None:
                pred_return = float(self.model.predict(np.array([feats]))[0])
                # clip to a sane range so a noisy model can't output a wild spike
                pred_return = max(min(pred_return, 0.05), -0.05)
                return {
                    "predicted_price": round(last_price * (1 + pred_return), 2),
                    "model_type": "trained",
                }

        # Baseline: gentle extrapolation of the recent trend (exponential
        # moving average slope), used until a real model is trained.
        return {
            "predicted_price": self._baseline_predict(recent_prices),
            "model_type": "baseline",
        }

    @staticmethod
    def _baseline_predict(recent_prices: list[float]) -> float:
        if len(recent_prices) < 3:
            return round(recent_prices[-1], 2)
        window = recent_prices[-5:]
        avg_step = (window[-1] - window[0]) / max(len(window) - 1, 1)
        last = recent_prices[-1]
        # damp the extrapolated step, then clip relative to last price so a
        # noisy short window can't extrapolate into an implausible number
        proposed = last + avg_step * 0.5
        max_move = last * 0.05
        proposed = max(min(proposed, last + max_move), last - max_move)
        return round(proposed, 2)
